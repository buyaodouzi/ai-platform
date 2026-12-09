"""vision.py / speech.py 单测：fail-open 分支（无 key / 空输入 / 无图片）。"""
import asyncio

from app.services import speech, vision


# ---------- vision ----------

def test_build_user_content_no_image():
    assert asyncio.run(vision.build_user_content("你好", None)) == "你好"
    assert asyncio.run(vision.build_user_content("你好", "")) == "你好"


def test_describe_image_no_key(monkeypatch):
    monkeypatch.setattr(vision.settings, "dashscope_api_key", "")
    assert asyncio.run(vision.describe_image("aGVsbG8=")) is None


def test_describe_image_empty_image(monkeypatch):
    monkeypatch.setattr(vision.settings, "dashscope_api_key", "some-key")
    assert asyncio.run(vision.describe_image("")) is None


# ---------- speech ----------

def test_tts_no_key(monkeypatch):
    monkeypatch.setattr(speech.settings, "dashscope_api_key", "")
    assert asyncio.run(speech.tts("你好")) is None


def test_tts_empty_text(monkeypatch):
    monkeypatch.setattr(speech.settings, "dashscope_api_key", "some-key")
    assert asyncio.run(speech.tts("   ")) is None


def test_asr_no_key(monkeypatch):
    monkeypatch.setattr(speech.settings, "dashscope_api_key", "")
    assert asyncio.run(speech.asr(b"fake-audio")) is None


def test_asr_empty_audio(monkeypatch):
    monkeypatch.setattr(speech.settings, "dashscope_api_key", "some-key")
    assert asyncio.run(speech.asr(b"")) is None
