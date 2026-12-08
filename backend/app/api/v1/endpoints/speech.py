"""app/api/v1/endpoints/speech.py —— 语音接口：TTS / ASR。"""
from __future__ import annotations

from fastapi import APIRouter, Depends, File, HTTPException, UploadFile
from fastapi.responses import Response
from pydantic import BaseModel

from app.api.deps import get_current_user
from app.services import speech

router = APIRouter()


class TtsIn(BaseModel):
    text: str


@router.post("/tts")
async def tts(
    payload: TtsIn,
    current_user=Depends(get_current_user),
) -> Response:
    """文本转语音，返回音频（audio/mpeg）。语音服务不可用时 503，前端降级纯文本。"""
    audio = await speech.tts(payload.text)
    if audio is None:
        raise HTTPException(503, "语音服务不可用，请稍后重试")
    return Response(content=audio, media_type="audio/mpeg")


@router.post("/asr")
async def asr(
    file: UploadFile = File(...),
    current_user=Depends(get_current_user),
) -> dict:
    """语音转文本。语音服务不可用时 503。"""
    data = await file.read()
    text = await speech.asr(data, filename=file.filename or "audio.mp3")
    if text is None:
        raise HTTPException(503, "语音服务不可用，请稍后重试")
    return {"text": text}
