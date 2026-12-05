"""
BuddhaSutra Reader — Free Edge Neural TTS Microservice (Hugging Face Spaces / Docker)
提供即時 MP3 語音串流給手機瀏覽器 <audio> 播放，讓 iPhone / Android 鎖屏待機時也能像 Podcast 一樣持續朗讀佛經。
"""

from __future__ import annotations

import io
import re
from fastapi import FastAPI, HTTPException, Query, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import Response
from pydantic import BaseModel
import edge_tts

ALLOWED_VOICES = {
    "zh-TW-HsiaoChenNeural",
    "zh-TW-YunJheNeural",
    "zh-CN-XiaoxiaoNeural",
    "zh-CN-YunjianNeural",
}

ALLOWED_ORIGINS = [
    "https://buddahsutra-reader.web.app",
    "https://buddahsutra-reader.firebaseapp.com",
    "https://giraffek.github.io",
    "http://localhost:8000",
    "http://127.0.0.1:8000",
]

app = FastAPI(title="BuddhaSutra Edge Neural TTS", version="1.0.0")

app.add_middleware(
    CORSMiddleware,
    allow_origins=ALLOWED_ORIGINS,
    allow_credentials=False,
    allow_methods=["GET", "POST", "OPTIONS"],
    allow_headers=["Content-Type", "Accept"],
    max_age=86400,
)


class TtsRequest(BaseModel):
    text: str
    voice: str = "zh-TW-HsiaoChenNeural"
    rate: float = 1.0


def normalize_rate(rate: float) -> str:
    clamped = max(0.5, min(2.0, float(rate)))
    pct = round((clamped - 1.0) * 100)
    return f"+{pct}%" if pct >= 0 else f"{pct}%"


async def synthesize_mp3(text: str, voice: str, rate: float) -> bytes:
    cleaned = re.sub(r"\s+", " ", (text or "")).strip()
    if not cleaned:
        raise HTTPException(status_code=400, detail="text is empty")
    if len(cleaned) > 2000:
        raise HTTPException(status_code=400, detail="text exceeds 2000 characters")
    if voice not in ALLOWED_VOICES:
        voice = "zh-TW-HsiaoChenNeural"

    comm = edge_tts.Communicate(cleaned, voice=voice, rate=normalize_rate(rate))
    buf = io.BytesIO()
    async for chunk in comm.stream():
        if chunk.get("type") == "audio":
            buf.write(chunk["data"])
    audio_bytes = buf.getvalue()
    if not audio_bytes:
        raise HTTPException(status_code=502, detail="Edge TTS returned empty audio")
    return audio_bytes


@app.get("/")
async def health():
    return {
        "ok": True,
        "service": "BuddhaSutra Edge Neural TTS",
        "voices": sorted(ALLOWED_VOICES),
        "endpoints": ["POST /v1/tts", "GET /v1/tts"],
    }


@app.post("/v1/tts")
async def tts_post(req: TtsRequest):
    mp3 = await synthesize_mp3(req.text, req.voice, req.rate)
    return Response(
        content=mp3,
        media_type="audio/mpeg",
        headers={"Cache-Control": "public, max-age=86400"},
    )


@app.get("/v1/tts")
async def tts_get(
    text: str = Query(..., min_length=1, max_length=2000),
    voice: str = Query("zh-TW-HsiaoChenNeural"),
    rate: float = Query(1.0),
):
    mp3 = await synthesize_mp3(text, voice, rate)
    return Response(
        content=mp3,
        media_type="audio/mpeg",
        headers={"Cache-Control": "public, max-age=86400"},
    )
