"""llm._resolve 单测：本地模型（Ollama）无 api_key 不应回退 DeepSeek。"""
import asyncio

from app.services import llm, quota


def _patch_resolve(monkeypatch, result):
    async def fake(username, model):
        return result

    monkeypatch.setattr(quota, "resolve_model", fake)


def test_resolve_ollama_no_api_key(monkeypatch):
    """Ollama 配置有 api_base 但无 api_key → 应直接用该配置，不回退 DeepSeek。"""
    _patch_resolve(
        monkeypatch,
        {"provider": "Ollama", "model": "qwen3:32b", "api_base": "http://host.docker.internal:11434/v1", "api_key": ""},
    )
    cfg = asyncio.run(llm._resolve("zhangsan", "qwen3:32b"))
    assert cfg["api_base"] == "http://host.docker.internal:11434/v1"
    assert cfg["api_key"] == ""


def test_resolve_deepseek_with_key(monkeypatch):
    _patch_resolve(
        monkeypatch,
        {"provider": "DeepSeek", "model": "deepseek-chat", "api_base": "https://api.deepseek.com/v1", "api_key": "sk-ok"},
    )
    cfg = asyncio.run(llm._resolve("zhangsan", "deepseek-chat"))
    assert cfg["api_base"] == "https://api.deepseek.com/v1"
    assert cfg["api_key"] == "sk-ok"


def test_resolve_none_falls_back_to_deepseek(monkeypatch):
    _patch_resolve(monkeypatch, None)
    cfg = asyncio.run(llm._resolve("zhangsan", "qwen3:32b"))
    assert cfg["provider"] == "deepseek"
    assert cfg["model"] == "qwen3:32b"
    assert cfg["api_key"] == llm.settings.deepseek_api_key


def test_auth_headers_empty_key():
    """无 api_key（Ollama）→ 空 headers，不生成非法 'Bearer '。"""
    assert llm._auth_headers({"api_key": ""}) == {}
    assert llm._auth_headers({"api_key": None}) == {}


def test_auth_headers_with_key():
    assert llm._auth_headers({"api_key": "sk-ok"}) == {"Authorization": "Bearer sk-ok"}

