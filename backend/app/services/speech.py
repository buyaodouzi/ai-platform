"""app/services/speech.py —— 语音服务：TTS（文本转语音）+ ASR（语音转文本）。

用阿里云 DashScope 的语音模型（OpenAI 兼容协议）：

- tts(text)：qwen-tts / cosyvoice-v1 把文本合成语音，返回音频字节（wav/mp3）；
- asr(audio_bytes)：qwen-audio-asr / paraformer 把语音转成文本。

设计原则：语音是「锦上添花」能力，任何异常都应 fail-open（返回 None），
由调用方降级为纯文本交互，绝不因为语音服务不可用而打断对话主流程。
"""
from __future__ import annotations

import io

import httpx

from app.core.config import settings

_DASHSCOPE_COMPAT = "https://dashscope.aliyuncs.com/compatible-mode/v1"


def _api_key() -> str:
    return settings.dashscope_api_key or ""


async def tts(
    text: str,
    *,
    model: str | None = None,
    voice: str | None = None,
    timeout: float = 60.0,
) -> bytes | None:
    """文本合成语音，返回音频字节；失败返回 None。"""
    key = _api_key()
    if not key or not text.strip():
        return None
    try:
        async with httpx.AsyncClient(timeout=timeout) as client:
            resp = await client.post(
                f"{_DASHSCOPE_COMPAT}/audio/speech",
                headers={"Authorization": f"Bearer {key}"},
                json={
                    "model": model or getattr(settings, "speech_tts_model", "qwen-tts"),
                    "input": text.strip(),
                    "voice": voice or getattr(settings, "speech_tts_voice", "Cherry"),
                    "response_format": "mp3",
                },
            )
            resp.raise_for_status()
    except (httpx.HTTPError, ValueError):
        return None
    if resp.status_code != 200:
        return None
    return resp.content


async def asr(
    audio_bytes: bytes,
    *,
    model: str | None = None,
    filename: str = "audio.mp3",
    timeout: float = 60.0,
) -> str | None:
    """语音转文本；失败返回 None。"""
    key = _api_key()
    if not key or not audio_bytes:
        return None
    try:
        async with httpx.AsyncClient(timeout=timeout) as client:
            resp = await client.post(
                f"{_DASHSCOPE_COMPAT}/audio/transcriptions",
                headers={"Authorization": f"Bearer {key}"},
                files={"file": (filename, io.BytesIO(audio_bytes), "audio/mpeg")},
                data={
                    "model": model or getattr(settings, "speech_asr_model", "qwen-audio-asr"),
                },
            )
            resp.raise_for_status()
    except (httpx.HTTPError, ValueError):
        return None
    if resp.status_code != 200:
        return None
    data = resp.json()
    return (data.get("text") or "").strip() or None


__all__ = ["tts", "asr"]
