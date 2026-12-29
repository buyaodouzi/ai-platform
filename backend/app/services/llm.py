"""大模型调用服务：按模型名从管理后台解析配置后调用（OpenAI 兼容协议）。"""

import json

import httpx

from app.core.config import settings
from app.services.harness.context import trim_dict_messages

# reasoning_level（会话上的思考深度）-> DeepSeek 官方 reasoning_effort
REASONING_EFFORT_MAP = {
    "low": "low",      # 快速
    "medium": "high",  # 均衡（官方 medium 实际映射到 high）
    "high": "max",     # 深度
}

_TIMEOUT = httpx.Timeout(300.0, connect=30.0)


def _effort(reasoning_level: str) -> str:
    return REASONING_EFFORT_MAP.get(reasoning_level, "high")


async def _resolve(username: str, model: str) -> dict:
    """解析模型配置：优先管理后台配置，失败回退到 DeepSeek。

    注意：本地模型（Ollama 等）无 api_key，不能因为缺 key 就回退；
    只要 api_base 存在即认为配置可用（api_key 缺省为空串）。
    """
    from app.services import quota

    cfg = await quota.resolve_model(username, model)
    if cfg and cfg.get("api_base"):
        cfg.setdefault("api_key", "")
        return cfg
    return {
        "provider": "deepseek",
        "model": model,
        "api_base": f"{settings.deepseek_base_url.rstrip('/')}/v1",
        "api_key": settings.deepseek_api_key,
    }


def _auth_headers(cfg: dict) -> dict:
    """本地模型（Ollama）无 api_key 时不带 Authorization 头，避免非法空 Bearer。"""
    key = cfg.get("api_key") or ""
    return {"Authorization": f"Bearer {key}"} if key else {}


async def chat(
    username: str,
    model: str,
    messages: list[dict],
    reasoning_level: str = "medium",
) -> str:
    """非流式调用，返回完整回复文本。"""
    messages = trim_dict_messages(messages)
    cfg = await _resolve(username, model)
    url = f"{cfg['api_base'].rstrip('/')}/chat/completions"
    async with httpx.AsyncClient(timeout=_TIMEOUT) as client:
        resp = await client.post(
            url,
            headers=_auth_headers(cfg),
            json={
                "model": model,
                "messages": messages,
                "reasoning_effort": _effort(reasoning_level),
                "stream": False,
            },
        )
        if resp.status_code != 200:
            raise RuntimeError(f"模型 API {resp.status_code}: {resp.text}")
        data = resp.json()
        return data["choices"][0]["message"]["content"]


async def chat_with_usage(
    username: str,
    model: str,
    messages: list[dict],
    reasoning_level: str = "medium",
) -> tuple[str, int, int]:
    """非流式调用，返回 (回复文本, prompt_tokens, completion_tokens)。"""
    messages = trim_dict_messages(messages)
    cfg = await _resolve(username, model)
    url = f"{cfg['api_base'].rstrip('/')}/chat/completions"
    async with httpx.AsyncClient(timeout=_TIMEOUT) as client:
        resp = await client.post(
            url,
            headers=_auth_headers(cfg),
            json={
                "model": model,
                "messages": messages,
                "reasoning_effort": _effort(reasoning_level),
                "stream": False,
            },
        )
        if resp.status_code != 200:
            raise RuntimeError(f"模型 API {resp.status_code}: {resp.text}")
        data = resp.json()
        usage = data.get("usage") or {}
        content = data["choices"][0]["message"]["content"]
        return (
            content,
            usage.get("prompt_tokens", 0) or 0,
            usage.get("completion_tokens", 0) or 0,
        )


async def chat_stream(
    username: str,
    model: str,
    messages: list[dict],
    reasoning_level: str = "medium",
):
    """流式调用，逐段 yield (kind, text)，kind 为 reasoning / content / usage。"""
    messages = trim_dict_messages(messages)
    cfg = await _resolve(username, model)
    url = f"{cfg['api_base'].rstrip('/')}/chat/completions"
    async with httpx.AsyncClient(timeout=_TIMEOUT) as client:
        async with client.stream(
            "POST",
            url,
            headers=_auth_headers(cfg),
            json={
                "model": model,
                "messages": messages,
                "reasoning_effort": _effort(reasoning_level),
                "stream": True,
                "stream_options": {"include_usage": True},
            },
        ) as resp:
            if resp.status_code != 200:
                body = (await resp.aread()).decode("utf-8", "ignore")
                raise RuntimeError(f"模型 API {resp.status_code}: {body}")
            async for line in resp.aiter_lines():
                if not line or not line.startswith("data:"):
                    continue
                data = line[5:].strip()
                if data == "[DONE]":
                    break
                try:
                    obj = json.loads(data)
                except json.JSONDecodeError:
                    continue
                usage = obj.get("usage")
                if usage:
                    yield "usage", usage
                    continue
                delta = obj.get("choices", [{}])[0].get("delta", {})
                reasoning = delta.get("reasoning_content")
                content = delta.get("content")
                if reasoning:
                    yield "reasoning", reasoning
                if content:
                    yield "content", content
