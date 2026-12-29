"""额度服务：调用管理后台（agent-knowledge-base）的 check / consume 接口。"""
import os

import httpx

_AGENT_KB_BASE_URL = os.getenv("AGENT_KB_BASE_URL", "http://host.docker.internal:8001/api/v1")
_KB_SERVICE_API_KEY = os.getenv("KB_SERVICE_API_KEY", "kb-internal-9f8e7d6c5b4a")
_TIMEOUT = httpx.Timeout(10.0, connect=5.0)


def _headers() -> dict:
    return {"Authorization": f"Bearer {_KB_SERVICE_API_KEY}"}


async def check(username: str) -> dict:
    """校验额度；后台不可达时放行（fail-open）。"""
    url = f"{_AGENT_KB_BASE_URL}/llm/quota/check"
    try:
        async with httpx.AsyncClient(timeout=_TIMEOUT) as client:
            resp = await client.get(url, params={"username": username}, headers=_headers())
        if resp.status_code == 200:
            return resp.json()
    except Exception:
        pass
    return {"allowed": True, "remaining": None}


async def list_models(username: str) -> list[str]:
    """获取用户已配置的模型名列表；失败返回空列表。"""
    url = f"{_AGENT_KB_BASE_URL}/llm/quota/models"
    try:
        async with httpx.AsyncClient(timeout=_TIMEOUT) as client:
            resp = await client.get(url, params={"username": username}, headers=_headers())
        if resp.status_code == 200:
            return resp.json()
    except Exception:
        pass
    return []


async def list_agents(username: str | None = None) -> list[dict]:
    """获取管理后台已启用的 agent 列表（按用户名过滤已分配）；失败返回空列表。"""
    url = f"{_AGENT_KB_BASE_URL}/agents"
    params = {"username": username} if username else None
    try:
        async with httpx.AsyncClient(timeout=_TIMEOUT) as client:
            resp = await client.get(url, params=params, headers=_headers())
        if resp.status_code == 200:
            return [a for a in resp.json() if a.get("enabled") == 1]
    except Exception:
        pass
    return []


async def get_agent(agent_id: int) -> dict | None:
    """获取管理后台指定 agent 配置；失败或不存在返回 None。"""
    url = f"{_AGENT_KB_BASE_URL}/agents/{agent_id}"
    try:
        async with httpx.AsyncClient(timeout=_TIMEOUT) as client:
            resp = await client.get(url, headers=_headers())
        if resp.status_code == 200:
            return resp.json()
    except Exception:
        pass
    return None


async def resolve_model(username: str, model: str) -> dict | None:
    """解析模型配置（api_base + api_key）；失败返回 None。"""
    url = f"{_AGENT_KB_BASE_URL}/llm/quota/model-config"
    try:
        async with httpx.AsyncClient(timeout=_TIMEOUT) as client:
            resp = await client.get(url, params={"username": username, "model": model}, headers=_headers())
        if resp.status_code == 200:
            return resp.json()
    except Exception:
        pass
    return None


async def consume(username: str, model: str, prompt_tokens: int, completion_tokens: int) -> float:
    """上报用量并扣减额度；返回本次扣减积分，失败返回 0（不影响主流程）。"""
    url = f"{_AGENT_KB_BASE_URL}/llm/quota/consume"
    try:
        async with httpx.AsyncClient(timeout=_TIMEOUT) as client:
            resp = await client.post(
                url,
                json={
                    "username": username,
                    "model": model,
                    "prompt_tokens": prompt_tokens,
                    "completion_tokens": completion_tokens,
                },
                headers=_headers(),
            )
        if resp.status_code == 200:
            return float(resp.json().get("points") or 0)
    except Exception:
        pass
    return 0.0
