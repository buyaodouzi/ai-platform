"""DeepSeek 大模型调用服务。"""

import json

import httpx

from app.core.config import settings

# reasoning_level（会话上的思考深度）-> DeepSeek 官方 reasoning_effort
REASONING_EFFORT_MAP = {
    "low": "low",      # 快速
    "medium": "high",  # 均衡（官方 medium 实际映射到 high）
    "high": "max",     # 深度
}

_TIMEOUT = httpx.Timeout(300.0, connect=30.0)


def _effort(reasoning_level: str) -> str:
    return REASONING_EFFORT_MAP.get(reasoning_level, "high")


async def chat(
    model: str,
    messages: list[dict],
    reasoning_level: str = "medium",
) -> str:
    """非流式调用，返回完整回复文本。"""
    url = f"{settings.deepseek_base_url}/chat/completions"
    async with httpx.AsyncClient(timeout=_TIMEOUT) as client:
        resp = await client.post(
            url,
            headers={"Authorization": f"Bearer {settings.deepseek_api_key}"},
            json={
                "model": model,
                "messages": messages,
                "reasoning_effort": _effort(reasoning_level),
                "stream": False,
            },
        )
        if resp.status_code != 200:
            raise RuntimeError(f"DeepSeek API {resp.status_code}: {resp.text}")
        data = resp.json()
        return data["choices"][0]["message"]["content"]


async def chat_stream(
    model: str,
    messages: list[dict],
    reasoning_level: str = "medium",
):
    """流式调用，逐段 yield (kind, text)，kind 为 reasoning / content。"""
    url = f"{settings.deepseek_base_url}/chat/completions"
    async with httpx.AsyncClient(timeout=_TIMEOUT) as client:
        async with client.stream(
            "POST",
            url,
            headers={"Authorization": f"Bearer {settings.deepseek_api_key}"},
            json={
                "model": model,
                "messages": messages,
                "reasoning_effort": _effort(reasoning_level),
                "stream": True,
            },
        ) as resp:
            if resp.status_code != 200:
                body = (await resp.aread()).decode("utf-8", "ignore")
                raise RuntimeError(f"DeepSeek API {resp.status_code}: {body}")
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
                delta = obj.get("choices", [{}])[0].get("delta", {})
                reasoning = delta.get("reasoning_content")
                content = delta.get("content")
                if reasoning:
                    yield "reasoning", reasoning
                if content:
                    yield "content", content
