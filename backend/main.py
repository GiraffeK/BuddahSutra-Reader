"""
BuddhaSutra-Reader FastAPI 主服務。
提供大藏經階層目錄、經文與古大德註疏讀取、以及 Cache-First AI 翻譯 API。
"""
from __future__ import annotations

import asyncio
import time
from pathlib import Path
from typing import Any

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from backend.cbeta_fetcher import (
    fetch_cbeta_fascicle,
    fetch_commentary_fulltext_juan,
    resolve_commentary_juan,
    search_cbeta_commentaries_for_sentence,
)
from backend.gaiji import normalize_paragraphs
from backend.kb_store import KnowledgeBaseStore
from backend.llm_service import (
    LLMTimeoutError,
    LLMTranslationService,
    make_deadline,
    remaining_secs,
)

ROOT_DIR = Path(__file__).resolve().parent.parent
KB_DIR = ROOT_DIR / "translation_kb"
FRONTEND_DIR = ROOT_DIR / "frontend"

app = FastAPI(title="大正新脩大藏經 AI 白話翻譯與古大德註疏系統", version="1.0.0")
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.middleware("http")
async def disable_static_cache(request, call_next):
    response = await call_next(request)
    if request.url.path == "/" or request.url.path.startswith("/static/"):
        response.headers["Cache-Control"] = "no-store, must-revalidate"
    return response

kb = KnowledgeBaseStore(KB_DIR)
if kb.index is not None:
    try:
        kb.index.ensure_ready(kb)
    except Exception:
        pass
llm = LLMTranslationService()

# 併發去重鎖：避免滑鼠重複劃過同一未翻譯句子時打多次 LLM API
_inflight_locks: dict[str, asyncio.Lock] = {}


def _get_inflight_lock(key: str) -> asyncio.Lock:
    if key not in _inflight_locks:
        _inflight_locks[key] = asyncio.Lock()
    return _inflight_locks[key]


_NETWORK_HINT = (
    "無法連線 CBETA（網路或 DNS 解析失敗）。此卷尚未入庫，需要連網下載；"
    "請確認網路／VPN／防火牆後重試。已入庫的經卷與註疏不受影響。"
)


# ---------- AI 翻譯逾時與重送去重 ----------
# 向 CBETA 補抓註疏的上限；並至少保留此秒數給 AI 翻譯本身
COMMENTARY_LOOKUP_TIMEOUT_SECS = 25.0
LLM_RESERVED_SECS = 60.0
# 同一個 client_request_id（前端逾時重送沿用同一 ID）已存檔之句子，保留 10 分鐘供重送直接取用
_REQUEST_MEMO_TTL_SECS = 600.0
_saved_by_request: dict[str, tuple[float, set[str]]] = {}


def _ids_saved_by_request(request_id: str | None) -> set[str]:
    now = time.monotonic()
    for rid in [k for k, (t, _) in _saved_by_request.items() if now - t > _REQUEST_MEMO_TTL_SECS]:
        _saved_by_request.pop(rid, None)
    if not request_id:
        return set()
    hit = _saved_by_request.get(request_id)
    return set(hit[1]) if hit else set()


def _mark_saved_by_request(request_id: str | None, sentence_ids: list[str]) -> None:
    if not request_id or not sentence_ids:
        return
    _, ids = _saved_by_request.get(request_id, (0.0, set()))
    ids.update(sentence_ids)
    _saved_by_request[request_id] = (time.monotonic(), ids)


async def _within_lookup_budget(coro: Any, deadline: float, default: Any) -> Any:
    """CBETA 補抓註疏不得吃掉 AI 翻譯的時間預算；逾時則不帶註疏繼續翻譯。"""
    timeout = min(COMMENTARY_LOOKUP_TIMEOUT_SECS, remaining_secs(deadline) - LLM_RESERVED_SECS)
    if timeout <= 0:
        # 協程尚未開始：close()；asyncio.gather 已排程的 future：cancel()
        if hasattr(coro, "close"):
            coro.close()
        else:
            coro.cancel()
        return default
    try:
        return await asyncio.wait_for(coro, timeout=timeout)
    except TimeoutError:
        print(f"[translate] CBETA 註疏補抓超過 {timeout:.0f} 秒，本次不帶註疏繼續翻譯")
        return default


def _llm_http_error(exc: BaseException) -> HTTPException:
    detail = str(exc).strip() or type(exc).__name__
    if isinstance(exc, LLMTimeoutError):
        return HTTPException(status_code=504, detail=detail)
    return HTTPException(status_code=503, detail=detail)


def _is_network_error(exc: BaseException) -> bool:
    import httpx

    return isinstance(exc, (httpx.ConnectError, httpx.ConnectTimeout, httpx.ReadTimeout, OSError))


class TranslateSentenceRequest(BaseModel):
    sutra_id: str
    fascicle: int
    sentence_id: str
    provider: str | None = Field(default=None, description="gemini、nvidia 或 ollama，預設走設定值 gemini")
    model: str | None = None
    api_key: str | None = None
    selected_masters: list[str] | None = None
    force_refresh: bool = False
    client_request_id: str | None = Field(
        default=None, description="前端逾時重送沿用同一 ID；重譯模式下已由同 ID 譯好的句子直接取用，不重打 API"
    )


class TranslateBatchRequest(BaseModel):
    sutra_id: str
    fascicle: int
    sentence_ids: list[str]
    provider: str | None = Field(default=None, description="gemini、nvidia 或 ollama，預設走設定值 gemini")
    model: str | None = None
    api_key: str | None = None
    selected_masters: list[str] | None = None
    force_refresh: bool = False
    client_request_id: str | None = None


class TranslateCommentaryRequest(BaseModel):
    sutra_id: str
    master_id: str
    fascicle: int
    commentary_id: str
    original_text: str | None = None
    provider: str | None = None
    model: str | None = None
    api_key: str | None = None
    force_refresh: bool = False


class LookupCommentariesRequest(BaseModel):
    sutra_id: str
    fascicle: int
    sentence_id: str
    selected_masters: list[str] | None = None


class ProbeModelRequest(BaseModel):
    model: str
    provider: str = "gemini"
    api_key: str | None = None


@app.get("/api/health")
async def health() -> dict[str, str]:
    return {"status": "ok", "project": "BuddhaSutra-Reader"}


@app.get("/api/llm/status")
async def llm_status() -> dict[str, Any]:
    return await llm.get_status()


@app.post("/api/llm/probe-model")
async def probe_llm_model(req: ProbeModelRequest) -> dict[str, Any]:
    model_name = req.model.strip()
    if not model_name:
        raise HTTPException(status_code=400, detail="model 不可為空")
    prov = (req.provider or "gemini").strip().lower()
    if prov == "nvidia":
        return await llm.probe_nvidia_model(model_name, api_key_override=req.api_key)
    return await llm.probe_gemini_model(model_name, api_key_override=req.api_key)


@app.get("/api/catalog")
async def get_catalog() -> dict[str, Any]:
    try:
        cat = kb.get_catalog()
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc

    # 動態附加每部經在本地 translation_kb/ 已入庫的卷次清單
    for div in cat.get("divisions", []):
        for s in div.get("sutras", []):
            local_f = kb.list_local_fascicles(s["sutra_id"])
            s["local_fascicles"] = local_f
            if local_f:
                s["status"] = "available"
                s["available_fascicles"] = local_f
            else:
                s["status"] = "planned"
                s["available_fascicles"] = []
    return cat


@app.delete("/api/sutras/{sutra_id}/local")
async def delete_local_sutra(sutra_id: str) -> dict[str, Any]:
    import re as _re
    import shutil as _shutil

    if not _re.fullmatch(r"[A-Z]+\d+n\d+[A-Za-z]?", sutra_id):
        raise HTTPException(status_code=400, detail=f"無效的經號格式：{sutra_id}")

    removed_paths: list[str] = []
    canons_root = (KB_DIR / "canons").resolve()
    if canons_root.exists():
        for div_dir in canons_root.iterdir():
            if not div_dir.is_dir():
                continue
            for cand in div_dir.iterdir():
                if cand.is_dir() and (cand.name == sutra_id or cand.name.startswith(f"{sutra_id}_")):
                    resolved = cand.resolve()
                    if canons_root in resolved.parents:
                        _shutil.rmtree(resolved, ignore_errors=True)
                        removed_paths.append(str(resolved))

    for legacy_sub in ("sutras", "translations"):
        legacy_dir = (KB_DIR / legacy_sub / sutra_id).resolve()
        legacy_root = (KB_DIR / legacy_sub).resolve()
        if legacy_dir.exists() and legacy_dir.is_dir() and legacy_root in legacy_dir.parents:
            _shutil.rmtree(legacy_dir, ignore_errors=True)
            removed_paths.append(str(legacy_dir))

    kb.clear_dir_cache()
    if kb.index is not None:
        try:
            kb.index.rebuild_from_json(kb)
        except Exception:
            pass

    return {"deleted": True, "sutra_id": sutra_id, "removed_dirs": len(removed_paths)}


def _dir_usage(path: Path) -> dict[str, int]:
    if not path.exists():
        return {"files": 0, "bytes": 0}
    files = 0
    total_bytes = 0
    for p in path.rglob("*"):
        if p.is_file():
            files += 1
            try:
                total_bytes += p.stat().st_size
            except OSError:
                pass
    return {"files": files, "bytes": total_bytes}


@app.get("/api/kb/stats")
async def get_kb_stats() -> dict[str, Any]:
    index_stats = kb.index.get_stats() if kb.index is not None else None
    canons_u = _dir_usage(KB_DIR / "canons")
    comm_ft_u = _dir_usage(KB_DIR / "commentary_fulltext")
    idx_u = _dir_usage(KB_DIR / ".index")
    total_u = _dir_usage(KB_DIR)
    other_bytes = max(0, total_u["bytes"] - canons_u["bytes"] - comm_ft_u["bytes"] - idx_u["bytes"])
    other_files = max(0, total_u["files"] - canons_u["files"] - comm_ft_u["files"] - idx_u["files"])
    disk_usage = {
        "canons": canons_u,
        "commentary_fulltext": comm_ft_u,
        "index": idx_u,
        "other": {"files": other_files, "bytes": other_bytes},
        "total": total_u,
    }
    return {"storage": kb.get_storage_summary(), "index": index_stats, "disk_usage": disk_usage}


@app.get("/api/kb/search")
async def search_kb(
    q: str = "",
    scope: str = "all",
    sutra_id: str | None = None,
    limit: int = 30,
) -> dict[str, Any]:
    if kb.index is None:
        raise HTTPException(status_code=503, detail="SQLite 索引未啟用")
    return kb.index.search(q, scope=scope, sutra_id=sutra_id, limit=limit)


@app.post("/api/kb/reindex")
async def reindex_kb() -> dict[str, Any]:
    if kb.index is None:
        raise HTTPException(status_code=503, detail="SQLite 索引未啟用")
    stats = kb.index.rebuild_from_json(kb)
    return {"status": "ok", "index": stats}


@app.get("/api/glossary/{sutra_id}")
async def get_sutra_glossary(sutra_id: str) -> dict[str, Any]:
    return kb.get_glossary(sutra_id)


@app.get("/api/sutras/{sutra_id}/fascicles/{fascicle}")
async def get_fascicle_bundle(sutra_id: str, fascicle: int) -> dict[str, Any]:
    """一次回傳該卷原文、歷代大德清單、註疏對照、以及本地知識庫所有已翻譯句子。
    若本地尚未匯入該卷，則自動從 CBETA Online Data API 下載、斷句並永久存入 translation_kb/sutras/。"""
    fetched_from_cbeta = False
    try:
        sutra_data = kb.get_sutra_fascicle(sutra_id, fascicle)
    except FileNotFoundError:
        fetch_lock = _get_inflight_lock(f"cbeta:{sutra_id}:{fascicle}")
        async with fetch_lock:
            try:
                sutra_data = kb.get_sutra_fascicle(sutra_id, fascicle)
            except FileNotFoundError:
                try:
                    sutra_data = await fetch_cbeta_fascicle(sutra_id, fascicle)
                    kb.save_sutra_fascicle(sutra_id, fascicle, sutra_data)
                    fetched_from_cbeta = True
                except FileNotFoundError as exc:
                    raise HTTPException(status_code=404, detail=str(exc)) from exc
                except Exception as exc:
                    if _is_network_error(exc):
                        raise HTTPException(status_code=503, detail=_NETWORK_HINT) from exc
                    raise HTTPException(status_code=502, detail=f"從 CBETA 下載經文失敗：{exc}") from exc

    masters = kb.get_masters_for_sutra(sutra_id)
    commentaries = kb.get_commentaries_for_fascicle(sutra_id, fascicle)
    cached_translations = kb.get_all_translations_for_fascicle(sutra_id, fascicle)
    fascicle_count = int(sutra_data.get("fascicle_count") or kb.get_sutra_fascicle_count(sutra_id))
    local_fascicles = kb.list_local_fascicles(sutra_id)

    return {
        "sutra": sutra_data,
        "masters": masters,
        "commentaries": commentaries,
        "translations": cached_translations,
        "fascicle_count": fascicle_count,
        "local_fascicles": local_fascicles,
        "fetched_from_cbeta": fetched_from_cbeta,
        "storage_paths": kb.get_storage_paths(sutra_id, fascicle),
    }


@app.post("/api/translate/sentence")
async def translate_sentence(req: TranslateSentenceRequest) -> dict[str, Any]:
    return await _translate_sentence_impl(req, make_deadline())


async def _translate_sentence_impl(req: TranslateSentenceRequest, deadline: float) -> dict[str, Any]:
    lock_key = f"{req.sutra_id}:{req.fascicle}:{req.sentence_id}"
    storage_path = kb.get_storage_paths(req.sutra_id, req.fascicle)["translation_file"]
    async with _get_inflight_lock(lock_key):
        # Step 1: Cache-First 查詢本地翻譯知識庫
        # 重譯模式下，若同一 client_request_id（前端逾時重送）已譯好此句，直接取用，避免重複扣配額
        reused = req.sentence_id in _ids_saved_by_request(req.client_request_id)
        if not req.force_refresh or reused:
            cached = kb.get_sentence_translation(req.sutra_id, req.fascicle, req.sentence_id)
            if cached:
                return {"from_kb": not reused, "entry": cached, "storage_path": storage_path}

        # Step 2: 讀取原文上下文與已勾選古大德註疏
        try:
            ctx = kb.get_sentence_with_context(req.sutra_id, req.fascicle, req.sentence_id)
        except (FileNotFoundError, KeyError) as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc

        commentaries = kb.get_commentaries_for_sentence(
            req.sutra_id, req.fascicle, req.sentence_id, req.selected_masters
        )
        # 若本地尚未收錄該句之古大德註疏（例如卷二以後），自動向 CBETA 檢索並永久快取入庫
        if not commentaries:
            all_masters = kb.get_masters_for_sutra(req.sutra_id)
            target_masters = (
                [m for m in all_masters if m["master_id"] in req.selected_masters]
                if req.selected_masters
                else all_masters
            )
            fetched_map = await _within_lookup_budget(
                search_cbeta_commentaries_for_sentence(
                    req.sutra_id, req.fascicle, req.sentence_id, ctx["sentence"]["text"], target_masters
                ),
                deadline,
                {},
            )
            for mid, new_entries in fetched_map.items():
                kb.save_commentary_entries(req.sutra_id, mid, req.fascicle, new_entries)
            if fetched_map:
                commentaries = kb.get_commentaries_for_sentence(
                    req.sutra_id, req.fascicle, req.sentence_id, req.selected_masters
                )

        # Step 3: 呼叫 LLM（支援 Gemini、NVIDIA NIM、Ollama）
        try:
            content, used_provider, used_model, reasoning = await llm.translate_sentence(
                sutra_title=ctx["sutra_title"],
                edition=ctx["edition"],
                target_text=ctx["sentence"]["text"],
                prev_sentences=ctx["prev_sentences"],
                next_sentences=ctx["next_sentences"],
                commentaries=commentaries,
                provider=req.provider,
                model_override=req.model,
                api_key_override=req.api_key,
                deadline=deadline,
            )
        except Exception as exc:
            raise _llm_http_error(exc) from exc

        # Step 4: 原子寫入本地翻譯知識庫
        referenced_masters = sorted({c["master_id"] for c in commentaries})
        saved = kb.save_sentence_translation(
            sutra_id=req.sutra_id,
            fascicle=req.fascicle,
            sentence_id=req.sentence_id,
            source_text=ctx["sentence"]["text"],
            provider=used_provider,
            model=used_model,
            content=content,
            referenced_masters=referenced_masters,
        )
        _mark_saved_by_request(req.client_request_id, [req.sentence_id])
        # reasoning（推理模型思考內容）只隨回應回傳供畫面顯示，不寫入知識庫
        return {"from_kb": False, "entry": saved, "storage_path": storage_path, "reasoning": reasoning}


@app.post("/api/translate/batch")
async def translate_sentences_batch_api(req: TranslateBatchRequest) -> dict[str, Any]:
    """批次打包翻譯多句連續經文，回傳後各自獨立存回原 sentence_id 知識庫。"""
    deadline = make_deadline()
    unique_ids: list[str] = []
    seen_ids: set[str] = set()
    for raw_sid in req.sentence_ids:
        sid = str(raw_sid or "").strip()
        if sid and sid not in seen_ids:
            seen_ids.add(sid)
            unique_ids.append(sid)

    if not unique_ids:
        raise HTTPException(status_code=400, detail="sentence_ids 不可為空")
    if len(unique_ids) > 10:
        raise HTTPException(status_code=400, detail="單批最多 10 句")

    storage_path = kb.get_storage_paths(req.sutra_id, req.fascicle)["translation_file"]
    entries_map: dict[str, Any] = {}
    from_kb_ids: list[str] = []
    translated_ids: list[str] = []

    def take_cached(ids: list[str]) -> list[str]:
        """取用快取；重譯模式只取用同一 client_request_id 先前已譯好的句子。回傳仍需翻譯者。"""
        reused_ids = _ids_saved_by_request(req.client_request_id)
        still: list[str] = []
        for sid in ids:
            reused = sid in reused_ids
            if not req.force_refresh or reused:
                cached = kb.get_sentence_translation(req.sutra_id, req.fascicle, sid)
                if cached:
                    entries_map[sid] = cached
                    (translated_ids if reused else from_kb_ids).append(sid)
                    continue
            still.append(sid)
        return still

    pending_ids = take_cached(unique_ids)

    if not pending_ids:
        return {
            "entries": entries_map,
            "from_kb_ids": from_kb_ids,
            "translated_ids": translated_ids,
            "storage_path": storage_path,
        }

    # 若待譯僅剩 1 句，直接沿用單句流程（附擴展前後文）
    if len(pending_ids) == 1:
        single_res = await _translate_sentence_impl(
            TranslateSentenceRequest(
                sutra_id=req.sutra_id,
                fascicle=req.fascicle,
                sentence_id=pending_ids[0],
                provider=req.provider,
                model=req.model,
                api_key=req.api_key,
                selected_masters=req.selected_masters,
                force_refresh=req.force_refresh,
                client_request_id=req.client_request_id,
            ),
            deadline,
        )
        entries_map[pending_ids[0]] = single_res["entry"]
        if single_res.get("from_kb"):
            from_kb_ids.append(pending_ids[0])
        else:
            translated_ids.append(pending_ids[0])
        return {
            "entries": entries_map,
            "from_kb_ids": from_kb_ids,
            "translated_ids": translated_ids,
            "storage_path": storage_path,
            "reasoning": single_res.get("reasoning", ""),
        }

    lock_key = f"batch:{req.sutra_id}:{req.fascicle}:{':'.join(pending_ids)}"
    async with _get_inflight_lock(lock_key):
        # 進 lock 後再查一次快取：前一個相同請求（例如前端逾時後重送）可能已翻完存檔
        # （重譯模式則以 client_request_id 辨認是否為同一批的重送）
        pending_ids = take_cached(pending_ids)
        if not pending_ids:
            return {
                "entries": entries_map,
                "from_kb_ids": from_kb_ids,
                "translated_ids": translated_ids,
                "missing_ids": [],
                "storage_path": storage_path,
            }

        try:
            ctx = kb.get_sentences_batch_with_context(req.sutra_id, req.fascicle, pending_ids)
        except (FileNotFoundError, KeyError) as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc

        commentaries_by_sentence = {
            sid: kb.get_commentaries_for_sentence(
                req.sutra_id, req.fascicle, sid, req.selected_masters
            )
            for sid in pending_ids
        }
        missing_commentary_ids = [
            sid for sid, entries in commentaries_by_sentence.items() if not entries
        ]
        if missing_commentary_ids:
            all_masters = kb.get_masters_for_sutra(req.sutra_id)
            target_masters = (
                [m for m in all_masters if m["master_id"] in req.selected_masters]
                if req.selected_masters
                else all_masters
            )
            if target_masters:
                fetched_by_sentence = await _within_lookup_budget(
                    asyncio.gather(
                        *(
                            search_cbeta_commentaries_for_sentence(
                                req.sutra_id,
                                req.fascicle,
                                sid,
                                next(
                                    s["text"] for s in ctx["sentences"] if s["sentence_id"] == sid
                                ),
                                target_masters,
                            )
                            for sid in missing_commentary_ids
                        )
                    ),
                    deadline,
                    [],
                )
                for sid, fetched_map in zip(missing_commentary_ids, fetched_by_sentence):
                    for mid, new_entries in fetched_map.items():
                        kb.save_commentary_entries(req.sutra_id, mid, req.fascicle, new_entries)
                    commentaries_by_sentence[sid] = kb.get_commentaries_for_sentence(
                        req.sutra_id, req.fascicle, sid, req.selected_masters
                    )

        batch_results: dict[str, dict[str, Any]] = {}
        batch_reasoning = ""
        used_provider = ""
        used_model = ""
        batch_error: Exception | None = None
        try:
            batch_results, used_provider, used_model, batch_reasoning = await llm.translate_sentences_batch(
                sutra_title=ctx["sutra_title"],
                edition=ctx["edition"],
                target_items=[
                    {"sentence_id": s["sentence_id"], "text": s["text"]} for s in ctx["sentences"]
                ],
                prev_sentences=ctx["prev_sentences"],
                next_sentences=ctx["next_sentences"],
                commentaries=[],
                provider=req.provider,
                model_override=req.model,
                api_key_override=req.api_key,
                commentaries_by_sentence=commentaries_by_sentence,
                deadline=deadline,
            )
        except Exception as exc:
            batch_error = exc

        sent_text_map = {s["sentence_id"]: s["text"] for s in ctx["sentences"]}

        # 儲存批次成功解析之句子
        missing_ids: list[str] = []
        for sid in pending_ids:
            content = batch_results.get(sid)
            if content:
                saved = kb.save_sentence_translation(
                    sutra_id=req.sutra_id,
                    fascicle=req.fascicle,
                    sentence_id=sid,
                    source_text=sent_text_map.get(sid, ""),
                    provider=used_provider,
                    model=used_model,
                    content=content,
                    referenced_masters=sorted(
                        {c["master_id"] for c in commentaries_by_sentence.get(sid, [])}
                    ),
                )
                entries_map[sid] = saved
                translated_ids.append(sid)
                _mark_saved_by_request(req.client_request_id, [sid])
            else:
                missing_ids.append(sid)

        # 若整批失敗且完全無任何解析結果，直接向上回報錯誤（避免在限速時又連打單句）
        if batch_error is not None and not batch_results:
            raise _llm_http_error(batch_error) from batch_error

    # 漏回的句子不在此請求內逐句補翻（避免拖過前端逾時），交回前端當作下一批處理
    return {
        "entries": entries_map,
        "from_kb_ids": from_kb_ids,
        "translated_ids": translated_ids,
        "missing_ids": missing_ids,
        "storage_path": storage_path,
        "reasoning": batch_reasoning,
    }


@app.get("/api/commentaries/fulltext")
async def get_commentary_fulltext_api(
    sutra_id: str,
    fascicle: int,
    master_id: str,
    juan: int | None = None,
) -> dict[str, Any]:
    """載入指定古大德的整卷註疏全文（優先讀本地快取，否則自動定位對應卷次並從 CBETA 下載永久入庫）。"""
    masters = {m["master_id"]: m for m in kb.get_masters_for_sutra(sutra_id)}
    master = masters.get(master_id)
    if not master:
        raise HTTPException(status_code=404, detail=f"找不到古大德：{master_id}")

    # 若無 CBETA 線上典籍（例如圓瑛大師講義），回傳本地精選註疏組成全文段落
    if not master.get("primary_work"):
        local_entries = kb.get_commentaries_for_fascicle(sutra_id, fascicle).get(master_id, [])
        paras = [
            {
                "index": i + 1,
                "para_id": e["commentary_id"],
                "type": "prose",
                "text": f"【{e.get('section_heading', '')}】{e.get('original_commentary', '')}",
            }
            for i, e in enumerate(local_entries)
        ]
        return {
            "master": master,
            "juan": fascicle,
            "total_juans": master.get("total_juans", 1),
            "fetched_from_cbeta": False,
            "local_juans": [fascicle],
            "paragraphs": paras,
        }

    target_juan = juan
    if target_juan is None:
        # 依目前經卷開頭正文書句自動定位該大德對應卷號
        sutra_data = kb.get_sutra_fascicle(sutra_id, fascicle)
        prose_sents = [
            s["text"]
            for p in sutra_data.get("paragraphs", [])
            if p.get("type") == "prose"
            for s in p.get("sentences", [])
        ]
        sutra_total = int(sutra_data.get("fascicle_count") or kb.get_sutra_fascicle_count(sutra_id))
        target_juan = await resolve_commentary_juan(
            work_code=master["primary_work"],
            total_commentary_juans=int(master.get("total_juans") or 1),
            sutra_fascicle=fascicle,
            sutra_fascicle_count=sutra_total,
            sample_sentences=prose_sents,
        )

    fetched_from_cbeta = False
    data = kb.get_commentary_fulltext(master_id, target_juan)
    if data is None:
        lock = _get_inflight_lock(f"comm_full:{master_id}:{target_juan}")
        async with lock:
            data = kb.get_commentary_fulltext(master_id, target_juan)
            if data is None:
                try:
                    data = await fetch_commentary_fulltext_juan(master, target_juan)
                    kb.save_commentary_fulltext(master_id, target_juan, data)
                    fetched_from_cbeta = True
                except FileNotFoundError as exc:
                    raise HTTPException(status_code=404, detail=str(exc)) from exc
                except Exception as exc:
                    if _is_network_error(exc):
                        raise HTTPException(status_code=503, detail=_NETWORK_HINT) from exc
                    raise HTTPException(
                        status_code=502,
                        detail=f"載入古大德註疏全文失敗：{type(exc).__name__}: {exc}",
                    ) from exc

    return {
        "master": master,
        "juan": data["juan"],
        "total_juans": data.get("total_juans") or master.get("total_juans", 1),
        "fetched_from_cbeta": fetched_from_cbeta,
        "local_juans": kb.list_local_commentary_juans(master_id),
        "paragraphs": normalize_paragraphs(data.get("paragraphs", [])),
    }


@app.post("/api/commentaries/lookup")
async def lookup_commentaries(req: LookupCommentariesRequest) -> dict[str, Any]:
    """針對指定經句：優先查本地知識庫，若尚未收錄則即時向 CBETA 檢索各古大德註疏並寫入本地快取。"""
    lock_key = f"comm:{req.sutra_id}:{req.fascicle}:{req.sentence_id}"
    async with _get_inflight_lock(lock_key):
        try:
            ctx = kb.get_sentence_with_context(req.sutra_id, req.fascicle, req.sentence_id)
        except (FileNotFoundError, KeyError) as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc

        all_masters = kb.get_masters_for_sutra(req.sutra_id)
        target_masters = (
            [m for m in all_masters if m["master_id"] in req.selected_masters]
            if req.selected_masters
            else all_masters
        )

        # 檢查哪些大德在此句還沒有本地條目
        existing_all = kb.get_commentaries_for_fascicle(req.sutra_id, req.fascicle)
        missing_masters = []
        for m in target_masters:
            mid = m["master_id"]
            has_sent = any(
                req.sentence_id in (e.get("target_sentence_ids") or [])
                for e in existing_all.get(mid, [])
            )
            if not has_sent:
                missing_masters.append(m)

        fetched_count = 0
        if missing_masters:
            fetched_map = await search_cbeta_commentaries_for_sentence(
                req.sutra_id,
                req.fascicle,
                req.sentence_id,
                ctx["sentence"]["text"],
                missing_masters,
            )
            for mid, new_entries in fetched_map.items():
                kb.save_commentary_entries(req.sutra_id, mid, req.fascicle, new_entries)
                fetched_count += len(new_entries)

        updated_all = kb.get_commentaries_for_fascicle(req.sutra_id, req.fascicle)
        return {
            "fetched_count": fetched_count,
            "commentaries": updated_all,
        }


@app.post("/api/translate/commentary")
async def translate_commentary(req: TranslateCommentaryRequest) -> dict[str, Any]:
    deadline = make_deadline()
    if not req.force_refresh:
        cached = kb.get_commentary_translation(
            req.sutra_id, req.master_id, req.fascicle, req.commentary_id
        )
        if cached:
            return {"from_kb": True, "record": cached}

    masters = {m["master_id"]: m for m in kb.get_masters_for_sutra(req.sutra_id)}
    master = masters.get(req.master_id)
    if not master:
        raise HTTPException(status_code=404, detail="找不到指定的古大德")

    orig_text = (req.original_text or "").strip()
    if not orig_text:
        all_comm = kb.get_commentaries_for_fascicle(req.sutra_id, req.fascicle).get(req.master_id, [])
        target = next((c for c in all_comm if c["commentary_id"] == req.commentary_id), None)
        if not target:
            raise HTTPException(status_code=404, detail="找不到指定的古大德註疏條目")
        orig_text = target["original_commentary"]

    try:
        plain_guide, used_provider, used_model = await llm.translate_commentary(
            master_name=master["name"],
            work_title=master["work_title"],
            original_commentary=orig_text,
            provider=req.provider,
            model_override=req.model,
            api_key_override=req.api_key,
            deadline=deadline,
        )
    except Exception as exc:
        raise _llm_http_error(exc) from exc

    saved = kb.save_commentary_translation(
        sutra_id=req.sutra_id,
        master_id=req.master_id,
        fascicle=req.fascicle,
        commentary_id=req.commentary_id,
        plain_guide=plain_guide,
        provider=used_provider,
        model=used_model,
    )
    return {"from_kb": False, "record": saved}


class LocalTtsRequest(BaseModel):
    text: str
    voice: str = "zh-TW-HsiaoChenNeural"
    rate: float = 1.0


@app.post("/api/tts")
async def synthesize_local_tts(req: LocalTtsRequest) -> Response:
    """使用 edge-tts 即時合成高品質台灣神經語音 MP3，供瀏覽器 <audio> 播放與手機待機不斷音。"""
    import io
    import re

    try:
        import edge_tts
    except ImportError as exc:
        raise HTTPException(status_code=501, detail="本機尚未安裝 edge-tts，請執行 pip install edge-tts") from exc

    cleaned = re.sub(r"\s+", " ", (req.text or "")).strip()
    if not cleaned:
        raise HTTPException(status_code=400, detail="朗讀文字不得為空")
    if len(cleaned) > 2000:
        raise HTTPException(status_code=400, detail="單次合成文字超過 2000 字上限")

    allowed = {
        "zh-TW-HsiaoChenNeural",
        "zh-TW-YunJheNeural",
        "zh-CN-XiaoxiaoNeural",
        "zh-CN-YunjianNeural",
    }
    voice = req.voice if req.voice in allowed else "zh-TW-HsiaoChenNeural"
    clamped = max(0.5, min(2.0, float(req.rate)))
    pct = round((clamped - 1.0) * 100)
    rate_str = f"+{pct}%" if pct >= 0 else f"{pct}%"

    comm = edge_tts.Communicate(cleaned, voice=voice, rate=rate_str)
    buf = io.BytesIO()
    async for chunk in comm.stream():
        if chunk.get("type") == "audio":
            buf.write(chunk["data"])
    audio_bytes = buf.getvalue()
    if not audio_bytes:
        raise HTTPException(status_code=502, detail="Edge TTS 未回傳有效音訊")
    return Response(content=audio_bytes, media_type="audio/mpeg")


if FRONTEND_DIR.exists():
    app.mount("/static", StaticFiles(directory=str(FRONTEND_DIR)), name="static")
    if (FRONTEND_DIR / "data").exists():
        app.mount("/data", StaticFiles(directory=str(FRONTEND_DIR / "data")), name="data")

    @app.get("/manifest.json")
    async def serve_manifest() -> FileResponse:
        return FileResponse(FRONTEND_DIR / "manifest.json")

    @app.get("/styles.css")
    async def serve_styles() -> FileResponse:
        return FileResponse(FRONTEND_DIR / "styles.css")

    @app.get("/app.js")
    async def serve_app_js() -> FileResponse:
        return FileResponse(FRONTEND_DIR / "app.js")

    @app.get("/")
    async def serve_index() -> FileResponse:
        return FileResponse(FRONTEND_DIR / "index.html")
