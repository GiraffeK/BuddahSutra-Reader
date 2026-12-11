"""翻譯 API 之逾時回報與重譯模式重送去重測試（以假知識庫／假 LLM 執行，不打外部 API）。"""
import asyncio
import unittest
from typing import Any
from unittest.mock import patch

from fastapi import HTTPException

import backend.main as main
from backend.llm_service import LLMTimeoutError


class FakeKb:
    def __init__(self) -> None:
        self.saved: dict[str, dict[str, Any]] = {}

    def get_storage_paths(self, sutra_id: str, fascicle: int) -> dict[str, str]:
        return {"translation_file": "fake.json"}

    def get_sentence_translation(self, sutra_id: str, fascicle: int, sid: str) -> Any:
        return self.saved.get(sid)

    def get_sentences_batch_with_context(self, sutra_id: str, fascicle: int, ids: list[str]) -> dict:
        return {
            "sutra_title": "測試經",
            "edition": "測試本",
            "sentences": [{"sentence_id": sid, "text": f"經文{sid}"} for sid in ids],
            "prev_sentences": [],
            "next_sentences": [],
        }

    def get_sentence_with_context(self, sutra_id: str, fascicle: int, sid: str) -> dict:
        return {
            "sutra_title": "測試經",
            "edition": "測試本",
            "sentence": {"sentence_id": sid, "text": f"經文{sid}"},
            "prev_sentences": [],
            "next_sentences": [],
        }

    def get_commentaries_for_sentence(self, *args: Any) -> list[dict[str, Any]]:
        return [{"master_id": "m1", "original_commentary": "疏"}]

    def save_sentence_translation(self, **kwargs: Any) -> dict[str, Any]:
        entry = {"sentence_id": kwargs["sentence_id"], "content": kwargs["content"]}
        self.saved[kwargs["sentence_id"]] = entry
        return entry


class FakeLlm:
    def __init__(self, delay: float = 0.0, error: Exception | None = None) -> None:
        self.calls = 0
        self.delay = delay
        self.error = error

    async def translate_sentences_batch(self, **kwargs: Any) -> tuple[dict, str, str]:
        self.calls += 1
        await asyncio.sleep(self.delay)
        if self.error:
            raise self.error
        ids = [it["sentence_id"] for it in kwargs["target_items"]]
        return {sid: {"literal_translation": f"譯{sid}"} for sid in ids}, "fake", "fake-model", "批次思考"

    async def translate_sentence(self, **kwargs: Any) -> tuple[dict, str, str]:
        self.calls += 1
        await asyncio.sleep(self.delay)
        if self.error:
            raise self.error
        return {"literal_translation": "譯"}, "fake", "fake-model", "單句思考"


def batch_req(**overrides: Any) -> main.TranslateBatchRequest:
    data = {
        "sutra_id": "T1",
        "fascicle": 1,
        "sentence_ids": ["s1", "s2"],
        "force_refresh": True,
        "client_request_id": "run1-batch0",
    }
    data.update(overrides)
    return main.TranslateBatchRequest(**data)


class TranslateTimeoutTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self) -> None:
        main._saved_by_request.clear()
        main._inflight_locks.clear()

    async def test_retranslate_resend_reuses_result_instead_of_calling_ai_again(self) -> None:
        kb, llm = FakeKb(), FakeLlm(delay=0.3)
        with patch.object(main, "kb", kb), patch.object(main, "llm", llm):
            # 模擬：前端第一個請求仍在跑時逾時重送（同一 client_request_id）
            first = asyncio.create_task(main.translate_sentences_batch_api(batch_req()))
            await asyncio.sleep(0.05)
            second = await main.translate_sentences_batch_api(batch_req())
            await first
        self.assertEqual(llm.calls, 1)
        self.assertEqual(sorted(second["translated_ids"]), ["s1", "s2"])
        self.assertEqual(second["from_kb_ids"], [])

    async def test_reasoning_is_returned_but_not_saved(self) -> None:
        kb, llm = FakeKb(), FakeLlm()
        with patch.object(main, "kb", kb), patch.object(main, "llm", llm):
            res = await main.translate_sentences_batch_api(batch_req())
        self.assertEqual(res["reasoning"], "批次思考")
        self.assertNotIn("批次思考", repr(kb.saved))

    async def test_new_retranslate_request_still_calls_ai(self) -> None:
        kb, llm = FakeKb(), FakeLlm()
        with patch.object(main, "kb", kb), patch.object(main, "llm", llm):
            await main.translate_sentences_batch_api(batch_req(client_request_id="a"))
            await main.translate_sentences_batch_api(batch_req(client_request_id="b"))
        self.assertEqual(llm.calls, 2)

    async def test_single_sentence_resend_is_deduped(self) -> None:
        kb, llm = FakeKb(), FakeLlm()
        req = main.TranslateSentenceRequest(
            sutra_id="T1", fascicle=1, sentence_id="s1", force_refresh=True, client_request_id="x"
        )
        with patch.object(main, "kb", kb), patch.object(main, "llm", llm):
            await main.translate_sentence(req)
            res = await main.translate_sentence(req)
        self.assertEqual(llm.calls, 1)
        self.assertFalse(res["from_kb"])

    async def test_llm_timeout_maps_to_504_with_message(self) -> None:
        kb, llm = FakeKb(), FakeLlm(error=LLMTimeoutError("AI 回應逾時（超過 100 秒仍未回覆）"))
        with patch.object(main, "kb", kb), patch.object(main, "llm", llm):
            with self.assertRaises(HTTPException) as ctx:
                await main.translate_sentences_batch_api(batch_req())
        self.assertEqual(ctx.exception.status_code, 504)
        self.assertIn("逾時", ctx.exception.detail)

    async def test_empty_error_message_is_not_blank(self) -> None:
        err = main._llm_http_error(RuntimeError(""))
        self.assertEqual(err.status_code, 503)
        self.assertEqual(err.detail, "RuntimeError")

    async def test_commentary_lookup_is_capped(self) -> None:
        async def slow() -> dict:
            await asyncio.sleep(30)
            return {"m1": []}

        with patch.object(main, "COMMENTARY_LOOKUP_TIMEOUT_SECS", 0.2):
            res = await main._within_lookup_budget(slow(), main.make_deadline(), {})
        self.assertEqual(res, {})


if __name__ == "__main__":
    unittest.main()
