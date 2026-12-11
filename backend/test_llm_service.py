import unittest
from unittest.mock import patch

import asyncio
import time

import httpx

from backend.llm_service import (
    LLMTimeoutError,
    LLMTranslationService,
    _generate_json_with_repair,
    _has_batch_translation_content,
)


class JsonRepairTests(unittest.IsolatedAsyncioTestCase):
    async def test_retries_truncated_json_and_returns_repaired_payload(self) -> None:
        prompts: list[str] = []
        responses = iter(
            [
                '{"items":[{"sentence_id":"s1","literal_translation":"截斷',
                '{"items":[{"sentence_id":"s1","literal_translation":"完整譯文"}]}',
            ]
        )

        async def generate(prompt: str) -> str:
            prompts.append(prompt)
            return next(responses)

        result = await _generate_json_with_repair(
            "translate s1",
            generate,
            _has_batch_translation_content,
        )

        self.assertEqual(result["items"][0]["literal_translation"], "完整譯文")
        self.assertEqual(len(prompts), 2)
        self.assertIn("自動格式修復重試", prompts[1])

    async def test_retries_valid_json_with_invalid_translation_shape(self) -> None:
        prompts: list[str] = []
        responses = iter(
            [
                '{"items":[]}',
                '{"items":[{"sentence_id":"s1","colloquial_translation":"修復完成"}]}',
            ]
        )

        async def generate(prompt: str) -> str:
            prompts.append(prompt)
            return next(responses)

        result = await _generate_json_with_repair(
            "translate s1",
            generate,
            _has_batch_translation_content,
        )

        self.assertEqual(result["items"][0]["colloquial_translation"], "修復完成")
        self.assertEqual(len(prompts), 2)

    async def test_reports_failure_after_one_unsuccessful_repair(self) -> None:
        prompts: list[str] = []

        async def generate(prompt: str) -> str:
            prompts.append(prompt)
            return "invalid model response"

        with self.assertRaisesRegex(RuntimeError, "自動重新生成一次仍無效"):
            await _generate_json_with_repair(
                "translate s1",
                generate,
                _has_batch_translation_content,
            )

        self.assertEqual(len(prompts), 2)


class NvidiaResponseTests(unittest.IsolatedAsyncioTestCase):
    async def test_single_translation_retries_invalid_json(self) -> None:
        service = LLMTranslationService()
        prompts: list[str] = []
        responses = iter(
            [
                "invalid model response",
                '{"literal_translation":"直譯","colloquial_translation":"白話"}',
            ]
        )

        async def fake_call(
            prompt: str,
            model_name: str,
            expect_json: bool,
            api_key_override: str | None = None,
            timeout: float | None = None,
        ) -> str:
            self.assertEqual(model_name, "test-model")
            self.assertTrue(expect_json)
            self.assertIsNone(api_key_override)
            prompts.append(prompt)
            return next(responses)

        with patch.object(service, "_call_nvidia", side_effect=fake_call):
            content, provider, model, _reasoning = await service.translate_sentence(
                sutra_title="測試經",
                edition="測試本",
                target_text="經文",
                prev_sentences=[],
                next_sentences=[],
                commentaries=[],
                provider="nvidia",
                model_override="test-model",
            )

        self.assertEqual(content["colloquial_translation"], "白話")
        self.assertEqual(provider, "nvidia")
        self.assertEqual(model, "test-model")
        self.assertEqual(len(prompts), 2)

    async def test_batch_translation_retries_invalid_json(self) -> None:
        service = LLMTranslationService()
        prompts: list[str] = []
        responses = iter(
            [
                '{"items":[{"sentence_id":"s1","literal_translation":"截斷',
                '{"items":[{"sentence_id":"s1","literal_translation":"完整譯文"}]}',
            ]
        )

        async def fake_call(
            prompt: str,
            model_name: str,
            expect_json: bool,
            api_key_override: str | None = None,
            max_tokens: int = 4096,
            timeout: float | None = None,
        ) -> str:
            self.assertEqual(model_name, "test-model")
            self.assertTrue(expect_json)
            self.assertIsNone(api_key_override)
            self.assertEqual(max_tokens, 6144)
            prompts.append(prompt)
            return next(responses)

        with patch.object(service, "_call_nvidia", side_effect=fake_call):
            results, provider, model, _reasoning = await service.translate_sentences_batch(
                sutra_title="測試經",
                edition="測試本",
                target_items=[{"sentence_id": "s1", "text": "經文"}],
                prev_sentences=[],
                next_sentences=[],
                commentaries=[],
                provider="nvidia",
                model_override="test-model",
            )

        self.assertEqual(results["s1"]["literal_translation"], "完整譯文")
        self.assertEqual(provider, "nvidia")
        self.assertEqual(model, "test-model")
        self.assertEqual(len(prompts), 2)
        self.assertIn("自動格式修復重試", prompts[1])

    async def test_detects_token_limited_nvidia_response(self) -> None:
        class FakeResponse:
            status_code = 200

            def json(self) -> dict[str, object]:
                return {
                    "choices": [
                        {
                            "finish_reason": "length",
                            "message": {"content": '{"items": ['},
                        }
                    ]
                }

        class FakeClient:
            async def __aenter__(self) -> "FakeClient":
                return self

            async def __aexit__(
                self, _exc_type: object, _exc_value: object, _traceback: object
            ) -> None:
                _ = (_exc_type, _exc_value, _traceback)
                return None

            async def post(self, *args: object, **kwargs: object) -> FakeResponse:
                _ = (args, kwargs)
                return FakeResponse()

        service = LLMTranslationService()
        with patch("backend.llm_service.httpx.AsyncClient", return_value=FakeClient()):
            with self.assertRaisesRegex(ValueError, "輸出 token 上限"):
                await service._call_nvidia(
                    "test prompt",
                    "test-model",
                    expect_json=True,
                    api_key_override="unit-test-key",
                )


class TimeoutBudgetTests(unittest.IsolatedAsyncioTestCase):
    async def test_hung_call_is_cut_off_by_deadline(self) -> None:
        calls = 0

        async def generate(prompt: str) -> str:
            nonlocal calls
            calls += 1
            await asyncio.sleep(30)
            return "{}"

        started = time.monotonic()
        with self.assertRaises(LLMTimeoutError):
            await _generate_json_with_repair(
                "p", generate, _has_batch_translation_content, deadline=time.monotonic() + 1.5
            )
        # 預算 1.5 秒 + asyncio 防線 2 秒，不得卡住；逾時不做格式修復重試
        self.assertLess(time.monotonic() - started, 5.0)
        self.assertEqual(calls, 1)

    async def test_skips_repair_when_budget_is_too_small(self) -> None:
        calls = 0

        async def generate(prompt: str) -> str:
            nonlocal calls
            calls += 1
            return "invalid"

        with self.assertRaisesRegex(RuntimeError, "剩餘時間不足"):
            await _generate_json_with_repair(
                "p", generate, _has_batch_translation_content, deadline=time.monotonic() + 5
            )
        self.assertEqual(calls, 1)

    async def test_nvidia_read_timeout_becomes_clear_error(self) -> None:
        class FakeClient:
            async def __aenter__(self) -> "FakeClient":
                return self

            async def __aexit__(self, *_args: object) -> None:
                return None

            async def post(self, *args: object, **kwargs: object) -> object:
                raise httpx.ReadTimeout("")

        service = LLMTranslationService()
        with patch("backend.llm_service.httpx.AsyncClient", return_value=FakeClient()):
            with self.assertRaisesRegex(LLMTimeoutError, "AI 回應逾時"):
                await service._call_nvidia("p", "m", expect_json=True, api_key_override="k", timeout=7)


class ThinkExtractionTests(unittest.IsolatedAsyncioTestCase):
    def test_extracts_think_and_keeps_json_parseable(self) -> None:
        from backend.llm_service import _extract_json_block, _extract_think_text

        raw = '<think>先看註疏 {不是JSON}</think>{"literal_translation":"直譯"}'
        self.assertEqual(_extract_think_text(raw), "先看註疏 {不是JSON}")
        self.assertEqual(_extract_json_block(raw)["literal_translation"], "直譯")

    def test_handles_missing_opening_think_tag(self) -> None:
        from backend.llm_service import _extract_json_block, _extract_think_text

        raw = '思考內容 {草稿}\n</think>\n{"literal_translation":"直譯"}'
        self.assertEqual(_extract_think_text(raw), "思考內容 {草稿}")
        self.assertEqual(_extract_json_block(raw)["literal_translation"], "直譯")

    async def test_translate_returns_reasoning_of_accepted_attempt(self) -> None:
        service = LLMTranslationService()
        responses = iter(
            [
                "<think>第一次</think>invalid",
                '<think>第二次</think>{"literal_translation":"直譯","colloquial_translation":"白話"}',
            ]
        )

        async def fake_call(*args: object, **kwargs: object) -> str:
            return next(responses)

        with patch.object(service, "_call_nvidia", side_effect=fake_call):
            content, _p, _m, reasoning = await service.translate_sentence(
                sutra_title="測試經",
                edition="測試本",
                target_text="經文",
                prev_sentences=[],
                next_sentences=[],
                commentaries=[],
                provider="nvidia",
                model_override="test-model",
            )
        self.assertEqual(reasoning, "第二次")
        self.assertNotIn("reasoning", content)

    async def test_nvidia_reasoning_content_field_is_captured(self) -> None:
        from backend.llm_service import _extract_think_text

        class FakeResponse:
            status_code = 200

            def json(self) -> dict[str, object]:
                return {
                    "choices": [
                        {
                            "finish_reason": "stop",
                            "message": {"reasoning_content": "推理中", "content": "{}"},
                        }
                    ]
                }

        class FakeClient:
            async def __aenter__(self) -> "FakeClient":
                return self

            async def __aexit__(self, *_args: object) -> None:
                return None

            async def post(self, *args: object, **kwargs: object) -> FakeResponse:
                return FakeResponse()

        service = LLMTranslationService()
        with patch("backend.llm_service.httpx.AsyncClient", return_value=FakeClient()):
            raw = await service._call_nvidia("p", "m", expect_json=True, api_key_override="k")
        self.assertEqual(_extract_think_text(raw), "推理中")


if __name__ == "__main__":
    unittest.main()
