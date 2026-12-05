"""
BuddhaSutra Reader — Free Edge Neural TTS Microservice (Hugging Face Spaces / Gradio)
透過 Gradio 原生 API（/gradio_api/call/tts）即時回傳台灣曉臻女聲／雲哲男聲 MP3，
100% 相容 Hugging Face ZeroGPU 免費方案，讓 iPhone / Android 鎖屏待機也能像 Podcast 一樣持續朗讀佛經。
"""

from __future__ import annotations

import asyncio
import base64
from collections import OrderedDict
import io
import re
import edge_tts
import gradio as gr

try:
    import spaces
except ImportError:
    spaces = None

if spaces is not None:
    @spaces.GPU
    def _zerogpu_ready():
        return "ready"


ALLOWED_VOICES = {
    "zh-TW-HsiaoChenNeural",
}

CACHE_MAX_ITEMS = 2000
MP3_CACHE: OrderedDict[tuple[str, str, str], str] = OrderedDict()


def normalize_rate(rate: float) -> str:
    clamped = max(0.5, min(2.0, float(rate)))
    pct = round((clamped - 1.0) * 100)
    return f"+{pct}%" if pct >= 0 else f"{pct}%"


async def synthesize_mp3_b64(text: str, voice: str = "zh-TW-HsiaoChenNeural", rate: float = 1.0) -> str:
    cleaned = re.sub(r"\s+", " ", (text or "")).strip()
    if not cleaned:
        raise gr.Error("text is empty")
    if len(cleaned) > 2000:
        raise gr.Error("text exceeds 2000 characters")
    if voice not in ALLOWED_VOICES:
        voice = "zh-TW-HsiaoChenNeural"

    rate_str = normalize_rate(rate)
    cache_key = (voice, rate_str, cleaned)
    cached = MP3_CACHE.get(cache_key)
    if cached is not None:
        MP3_CACHE.move_to_end(cache_key)
        return cached

    last_err: Exception | None = None
    for attempt in range(2):
        try:
            comm = edge_tts.Communicate(cleaned, voice=voice, rate=rate_str)
            buf = io.BytesIO()
            async for chunk in comm.stream():
                if chunk.get("type") == "audio":
                    buf.write(chunk["data"])
            audio_bytes = buf.getvalue()
            if audio_bytes:
                b64 = base64.b64encode(audio_bytes).decode("ascii")
                MP3_CACHE[cache_key] = b64
                if len(MP3_CACHE) > CACHE_MAX_ITEMS:
                    MP3_CACHE.popitem(last=False)
                return b64
            last_err = RuntimeError("Edge TTS returned empty audio")
        except Exception as exc:
            last_err = exc
        if attempt == 0:
            await asyncio.sleep(0.35)
    raise gr.Error(f"Edge TTS failed: {last_err}")


with gr.Blocks(title="BuddhaSutra Edge Neural TTS") as demo:
    gr.Markdown(
        "## 🪷 BuddhaSutra Edge Neural TTS\n"
        "服務運行中！提供佛經閱讀器 iPhone／Android 鎖屏不斷音即時 MP3 語音串流。"
    )
    with gr.Row():
        txt_in = gr.Textbox(label="文字", value="南無阿彌陀佛")
        voice_in = gr.Dropdown(
            label="語音",
            choices=sorted(ALLOWED_VOICES),
            value="zh-TW-HsiaoChenNeural",
        )
        rate_in = gr.Number(label="語速", value=1.0)
    run_btn = gr.Button("合成測試")
    out_b64 = gr.Textbox(label="MP3 Base64", lines=2)
    run_btn.click(
        fn=synthesize_mp3_b64,
        inputs=[txt_in, voice_in, rate_in],
        outputs=out_b64,
        api_name="tts",
        concurrency_limit=8,
    )

if __name__ == "__main__":
    demo.launch()
