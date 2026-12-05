"""
離線批次以本機 g2pW（中研院／聯發科台灣繁中 BERT 破音消歧 ONNX 模型）
為常用佛經產生超輕量靜態上下文破音覆寫表（frontend/data/g2pw/）。

使用方式：
  .venv\\Scripts\\python.exe scripts\\build_g2pw_sutra_overrides.py
"""

import asyncio
import glob
import json
import os
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from g2pw import G2PWConverter
from backend.cbeta_fetcher import fetch_cbeta_fascicle

BOPO_DICT_PATH = os.path.join(ROOT, "frontend", "data", "bopomofo_dict.json")
OUT_DIR = os.path.join(ROOT, "frontend", "data", "g2pw")
G2PW_CACHE_DIR = os.path.join(os.path.expanduser("~"), ".cache", "g2pw")

# 額外從 CBETA 抓取並離線產出破音表的熱門核心經典（sutra_id, [fascicles]）
CORE_CBETA_SUTRAS = [
    ("T08n0235", [1]),        # 金剛般若波羅蜜經
    ("T08n0251", [1]),        # 般若波羅蜜多心經
    ("T12n0360", [1, 2]),     # 佛說無量壽經
    ("T13n0412", [1, 2]),     # 地藏菩薩本願經
    ("T14n0450", [1]),        # 藥師琉璃光如來本願功德經
    ("T14n0475", [1, 2, 3]),  # 維摩詰所說經
    ("T17n0839", [1, 2]),     # 占察善惡業報經
    ("T17n0842", [1]),        # 大方廣圓覺修多羅了義經
    ("T32n1666", [1]),        # 大乘起信論
    ("T10n0293", [40]),       # 四十華嚴・普賢行願品
]


def fnv1a32_b36(text: str) -> str:
    """與前端 JS 完全一致的 32-bit FNV-1a Hash（以 UTF-16 code units 計算，輸出 base36）。"""
    h = 0x811C9DC5
    for ch in text:
        # 與 JS charCodeAt 保持一致（UTF-16）
        raw = ch.encode("utf-16-le")
        for i in range(0, len(raw), 2):
            code = raw[i] | (raw[i + 1] << 8)
            h ^= code
            h = (h * 0x01000193) & 0xFFFFFFFF
    chars = "0123456789abcdefghijklmnopqrstuvwxyz"
    if h == 0:
        return "0"
    out = []
    n = h
    while n:
        n, r = divmod(n, 36)
        out.append(chars[r])
    return "".join(reversed(out))


def g2pw_to_tw_bopomofo(bp: str) -> str:
    """將 g2pW 輸出（如 ㄔㄤ2、ㄧㄥ1、ㄉㄜ5）轉為台灣標準注音符號（ㄔㄤˊ、ㄧㄥ、˙ㄉㄜ）。"""
    if not bp:
        return ""
    s = bp.strip()
    if not s:
        return ""
    last = s[-1]
    body = s[:-1]
    if last == "1":
        return body
    if last == "2":
        return body + "ˊ"
    if last == "3":
        return body + "ˇ"
    if last == "4":
        return body + "ˋ"
    if last == "5":
        return "˙" + body
    return s


async def fetch_missing_core_sutras(existing: dict) -> tuple[dict, int]:
    fetched_fail = 0
    for sutra_id, juan_list in CORE_CBETA_SUTRAS:
        for juan in juan_list:
            key = f"{sutra_id}_{juan}"
            if key in existing:
                continue
            try:
                print(f"  [CBETA] Fetching {key} ...", flush=True)
                sutra = await fetch_cbeta_fascicle(sutra_id, juan)
                if sutra and sutra.get("paragraphs"):
                    existing[key] = sutra
            except Exception as e:
                fetched_fail += 1
                print(f"  [WARN] Failed to fetch {key}: {e}", flush=True)
    return existing, fetched_fail


def load_all_target_fascicles() -> tuple[dict, int]:
    """彙整本地預載 bundles、translation_kb 已入庫經典與核心 CBETA 經典。"""
    fascicles = {}  # key: f"{sutra_id}_{fascicle}" -> sutra dict

    # 1. frontend/data/bundles/*.json
    for path in sorted(glob.glob(os.path.join(ROOT, "frontend", "data", "bundles", "*.json"))):
        with open(path, "r", encoding="utf-8") as f:
            data = json.load(f)
        sutra = data.get("sutra")
        if sutra and sutra.get("sutra_id") and sutra.get("fascicle"):
            key = f"{sutra['sutra_id']}_{int(sutra['fascicle'])}"
            fascicles[key] = sutra

    # 2. translation_kb/canons/**/fascicles/*.json
    for path in sorted(glob.glob(os.path.join(ROOT, "translation_kb", "canons", "**", "fascicles", "*.json"), recursive=True)):
        with open(path, "r", encoding="utf-8") as f:
            sutra = json.load(f)
        if sutra and sutra.get("sutra_id") and sutra.get("fascicle"):
            key = f"{sutra['sutra_id']}_{int(sutra['fascicle'])}"
            fascicles.setdefault(key, sutra)

    # 3. 核心熱門經典
    return asyncio.run(fetch_missing_core_sutras(fascicles))


def main():
    t0 = time.time()
    os.makedirs(OUT_DIR, exist_ok=True)

    with open(BOPO_DICT_PATH, "r", encoding="utf-8") as f:
        bopo_dict = json.load(f)
    default_chars = bopo_dict.get("chars", {})
    bopo_to_common = bopo_dict.get("bopo_to_common", {})

    print("1. Loading target sutras...", flush=True)
    fascicles, fail_count = load_all_target_fascicles()
    print(f"   Loaded {len(fascicles)} fascicles (CBETA fetch failures: {fail_count}).", flush=True)
    if fail_count >= len(CORE_CBETA_SUTRAS):
        print("ERROR: All CBETA fetches failed (likely no network). Aborting.", file=sys.stderr)
        sys.exit(2)

    print("2. Loading g2pW ONNX model from:", G2PW_CACHE_DIR, flush=True)
    import onnxruntime
    conv = G2PWConverter(style="bopomofo", model_dir=G2PW_CACHE_DIR, batch_size=128)
    conv.num_workers = 0
    # 釋放多核心 CPU 加速 ONNX 推論（原預設僅用 2 threads）
    sess_opts = onnxruntime.SessionOptions()
    sess_opts.graph_optimization_level = onnxruntime.GraphOptimizationLevel.ORT_ENABLE_ALL
    sess_opts.intra_op_num_threads = os.cpu_count() or 8
    conv.session_g2pw = onnxruntime.InferenceSession(
        os.path.join(G2PW_CACHE_DIR, "g2pw.onnx"),
        sess_options=sess_opts,
        providers=["CPUExecutionProvider"],
    )
    g2pw_poly_chars = set(conv.char2phonemes.keys())
    print(f"   g2pW polyphonic char vocabulary: {len(g2pw_poly_chars)} chars (CPU threads={sess_opts.intra_op_num_threads}).", flush=True)

    # 依常用度排序，優先處理單卷／短篇常用經典與楞嚴經、占察經、地藏經
    priority_prefixes = (
        "T08n0235_", "T08n0251_", "T12n0366_", "T17n0839_", "T13n0412_",
        "T14n0450_", "T17n0842_", "T32n1666_", "T48n2008_", "T10n0293_",
        "T12n0360_", "T14n0475_", "T19n0945_", "T09n0262_", "T10n0279_",
    )
    def sort_key(k):
        for idx, pref in enumerate(priority_prefixes):
            if k.startswith(pref):
                return (idx, k)
        return (999, k)

    index_meta = {}
    total_sentences = 0
    total_overrides = 0
    total_bytes = 0
    force_rebuild = "--force" in sys.argv
    max_fascicles = None
    for arg in sys.argv[1:]:
        if arg.startswith("--limit="):
            max_fascicles = int(arg.split("=", 1)[1])

    processed_new = 0
    for key in sorted(fascicles.keys(), key=sort_key):
        out_path = os.path.join(OUT_DIR, f"{key}.json")
        if os.path.isfile(out_path) and not force_rebuild:
            with open(out_path, "r", encoding="utf-8") as f:
                existing_payload = json.load(f)
            fsize = os.path.getsize(out_path)
            ov_map = existing_payload.get("o", {})
            ov_count = sum(len(v) for v in ov_map.values())
            total_bytes += fsize
            total_overrides += ov_count
            index_meta[key] = {"s": len(ov_map), "c": ov_count, "b": fsize}
            print(f"   {key:14s}: [CACHED] {ov_count:4d} overrides ({fsize / 1024:.1f} KB)", flush=True)
            continue

        if max_fascicles is not None and processed_new >= max_fascicles:
            continue

        sutra = fascicles[key]
        sent_texts = []
        seen_txt = set()
        for p in sutra.get("paragraphs", []):
            if p.get("type") != "prose":
                continue
            for s in p.get("sentences", []):
                txt = (s.get("text") or "").strip()
                if txt and txt not in seen_txt:
                    seen_txt.add(txt)
                    sent_texts.append(txt)

        if not sent_texts:
            continue

        t_f = time.time()
        preds = conv(sent_texts)
        overrides = {}
        ov_count = 0

        for txt, bps in zip(sent_texts, preds):
            sent_ov = {}
            for idx, (ch, raw_bp) in enumerate(zip(txt, bps)):
                if not raw_bp or ch not in g2pw_poly_chars:
                    continue
                tw_bp = g2pw_to_tw_bopomofo(raw_bp)
                # 佛經文言不使用現代白話輕聲（˙），且必須與預設讀音不同、且可轉同音字
                if not tw_bp or tw_bp.startswith("˙"):
                    continue
                if tw_bp == default_chars.get(ch, ""):
                    continue
                if tw_bp not in bopo_to_common:
                    continue
                sent_ov[str(idx)] = tw_bp
                ov_count += 1
            if sent_ov:
                overrides[fnv1a32_b36(txt)] = sent_ov

        payload = {
            "v": 1,
            "sutra_id": sutra.get("sutra_id"),
            "fascicle": int(sutra.get("fascicle")),
            "o": overrides,
        }
        raw_json = json.dumps(payload, ensure_ascii=False, separators=(",", ":"))
        with open(out_path, "w", encoding="utf-8") as f:
            f.write(raw_json)

        fsize = len(raw_json.encode("utf-8"))
        total_bytes += fsize
        total_sentences += len(sent_texts)
        total_overrides += ov_count
        processed_new += 1
        index_meta[key] = {"s": len(overrides), "c": ov_count, "b": fsize}
        print(f"   {key:14s}: {len(sent_texts):4d} sents -> {ov_count:4d} overrides ({fsize / 1024:.1f} KB) [{time.time() - t_f:.1f}s]", flush=True)

    index_path = os.path.join(OUT_DIR, "index.json")
    index_payload = {
        "schema_version": 1,
        "model": "g2pW-v2-onnx",
        "fascicle_count": len(index_meta),
        "total_sentences": total_sentences,
        "total_overrides": total_overrides,
        "fascicles": sorted(index_meta.keys()),
    }
    with open(index_path, "w", encoding="utf-8") as f:
        json.dump(index_payload, f, ensure_ascii=False, separators=(",", ":"))

    elapsed = time.time() - t0
    print(f"\nDONE in {elapsed:.1f}s: {len(index_meta)} fascicles, {total_sentences} sentences, {total_overrides} contextual overrides, total {total_bytes / 1024:.1f} KB.", flush=True)


if __name__ == "__main__":
    main()
