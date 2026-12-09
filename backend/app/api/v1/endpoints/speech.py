"""app/api/v1/endpoints/speech.py —— 语音接口：TTS / ASR / 语音对话（ASR→LLM→TTS 一条龙）。"""
from __future__ import annotations

import base64

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile
from fastapi.responses import Response
from pydantic import BaseModel

from app.api.deps import get_current_active_user
from app.models.user import User
from app.services import llm, speech

router = APIRouter()


class TtsIn(BaseModel):
    text: str


@router.post("/tts")
async def tts(
    payload: TtsIn,
    current_user=Depends(get_current_active_user),
) -> Response:
    """文本转语音，返回音频（audio/mpeg）。语音服务不可用时 503，前端降级纯文本。"""
    audio = await speech.tts(payload.text)
    if audio is None:
        raise HTTPException(503, "语音服务不可用，请稍后重试")
    return Response(content=audio, media_type="audio/mpeg")


@router.post("/asr")
async def asr(
    file: UploadFile = File(...),
    current_user=Depends(get_current_active_user),
) -> dict:
    """语音转文本。语音服务不可用时 503。"""
    data = await file.read()
    text = await speech.asr(data, filename=file.filename or "audio.mp3")
    if text is None:
        raise HTTPException(503, "语音服务不可用，请稍后重试")
    return {"text": text}


@router.post("/voice")
async def voice(
    file: UploadFile = File(...),
    model: str | None = Form(default=None),
    current_user: User = Depends(get_current_active_user),
) -> dict:
    """语音对话：上传语音 → ASR 转文本 → LLM 生成回复 → TTS 合成回复语音。

    返回 JSON：{transcript, reply, audio_base64}。任何一环不可用时：
    - ASR 不可用：503（无法识别语音）；
    - LLM 失败：reply 置空、audio_base64 置空（fail-open，前端提示重试）；
    - TTS 不可用：仍返回 transcript + reply，仅 audio_base64 为空。
    """
    data = await file.read()
    transcript = await speech.asr(data, filename=file.filename or "audio.mp3")
    if transcript is None:
        raise HTTPException(503, "语音识别服务不可用，请稍后重试")

    effective_model = model or "deepseek-chat"
    try:
        reply = await llm.chat(
            current_user.username,
            effective_model,
            [{"role": "user", "content": transcript}],
        )
    except Exception:  # noqa: BLE001 —— LLM 失败 fail-open，返回空回复
        reply = ""

    audio_base64: str | None = None
    if reply:
        audio = await speech.tts(reply)
        if audio is not None:
            audio_base64 = base64.b64encode(audio).decode("ascii")

    return {"transcript": transcript, "reply": reply, "audio_base64": audio_base64}
