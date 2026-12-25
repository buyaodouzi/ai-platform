"""services/novel_client.py —— 小说台账 HTTP 客户端（AI-Platform → 管理后台）。

裁决 A：8 环节状态机在管理后台（agent-knowledge-base）执行；助手平台只做三件事：
用户鉴权、HTTP 工具壳（供主编 Agent 调用）、SSE 代理（把初稿流式正文透传给用户端）。

安全约定：
- 所有调用带 `platform_user=<username>` 查询参数 → 管理后台按 UserLogin.username 归属校验（G1）；
- 服务账号 = Bearer KB_SERVICE_API_KEY（与 kb_retrieve / quota 共用通道）；
- 失败一律 fail-open：返回 None / [] / {"ok": False, "error": ...}，绝不抛异常打断编排。
"""
from __future__ import annotations

import json
import os
from typing import Any

import httpx

AGENT_KB_BASE = os.getenv("AGENT_KB_BASE_URL", "http://host.docker.internal:8001/api/v1")
KB_SERVICE_API_KEY = os.getenv("KB_SERVICE_API_KEY", "kb-internal-9f8e7d6c5b4a")
_TIMEOUT = httpx.Timeout(60.0, connect=5.0)
_DRAFT_TIMEOUT = httpx.Timeout(600.0, connect=5.0)


def _headers() -> dict[str, str]:
    return {"Authorization": f"Bearer {KB_SERVICE_API_KEY}"}


async def _request(
    method: str,
    path: str,
    *,
    username: str | None = None,
    params: dict[str, Any] | None = None,
    body: dict[str, Any] | None = None,
) -> tuple[int, Any | None]:
    """通用请求：返回 (status, data)；status==0 表示网络层失败。"""
    q = dict(params or {})
    if username:
        q["platform_user"] = username
    try:
        async with httpx.AsyncClient(timeout=_TIMEOUT) as client:
            resp = await client.request(
                method, f"{AGENT_KB_BASE}{path}", params=q, json=body, headers=_headers()
            )
    except httpx.HTTPError:
        return 0, None
    if resp.status_code >= 400:
        return resp.status_code, None
    try:
        return resp.status_code, resp.json()
    except ValueError:
        return resp.status_code, None


async def create_project(
    username: str,
    name: str,
    genre: str = "",
    theme: str = "",
    style_anchor: str = "",
    intro: str = "",
) -> dict[str, Any] | None:
    status, data = await _request(
        "POST",
        "/novels",
        username=username,
        body={
            "name": name,
            "genre": genre or None,
            "theme": theme or None,
            "style_anchor": style_anchor or None,
            "platform_user": username,
        },
    )
    return data if status else None


async def list_projects(username: str) -> list[dict[str, Any]]:
    status, data = await _request("GET", "/novels", username=username)
    return data if isinstance(data, list) else []


async def get_project(username: str, project_id: int) -> dict[str, Any] | None:
    status, data = await _request("GET", f"/novels/{project_id}", username=username)
    return data if isinstance(data, dict) else None


async def get_memory(
    username: str, project_id: int, keys: str | None = None, limit: int = 40
) -> dict[str, Any]:
    """返回 admin 记忆汇总 {project, facts, characters, open_foreshadows}；失败返回 {}。"""
    params: dict[str, Any] = {"limit": limit}
    if keys:
        params["keys"] = keys
    status, data = await _request("GET", f"/novels/{project_id}/memory", username=username, params=params)
    return data if isinstance(data, dict) else {}


async def get_clues(username: str, project_id: int) -> dict[str, Any]:
    """M2 开放线索视图：{open, recycled, open_count}；失败返回空结构。"""
    status, data = await _request("GET", f"/novels/{project_id}/clues", username=username)
    return data if isinstance(data, dict) else {"open": [], "recycled": [], "open_count": 0}


async def get_beliefs(username: str, project_id: int) -> dict[str, Any]:
    """M2 私有信念视图：{topics, total}；失败返回空结构。"""
    status, data = await _request("GET", f"/novels/{project_id}/beliefs", username=username)
    return data if isinstance(data, dict) else {"topics": [], "total": 0}


async def get_branches(username: str, project_id: int) -> list[dict[str, Any]]:
    """M2 假设分支存档：novel_branch 列表；失败返回 []。"""
    status, data = await _request("GET", f"/novels/{project_id}/branches", username=username)
    return data if isinstance(data, list) else []


async def get_aggregates(username: str, project_id: int) -> dict[str, Any]:
    """M3 聚合/闭包视图：{nodes, count}（卷摘要/闭包警告/返修记录）；失败返回空结构。"""
    status, data = await _request("GET", f"/novels/{project_id}/aggregates", username=username)
    return data if isinstance(data, dict) else {"nodes": [], "count": 0}


async def get_storyline(username: str, project_id: int) -> dict[str, Any]:
    """M3 情节流视图：{chapters, total, finished, emotion_range}；失败返回空结构。"""
    status, data = await _request("GET", f"/novels/{project_id}/storyline", username=username)
    return data if isinstance(data, dict) else {"chapters": [], "total": 0, "finished": 0, "emotion_range": [-5, 5]}


async def list_chapters(username: str, project_id: int) -> list[dict[str, Any]]:
    status, data = await _request("GET", f"/novels/{project_id}/chapters", username=username)
    return data if isinstance(data, list) else []


async def get_chapter(username: str, project_id: int, chapter_no: int) -> dict[str, Any] | None:
    status, data = await _request(
        "GET", f"/novels/{project_id}/chapters/{chapter_no}", username=username
    )
    return data if isinstance(data, dict) else None


async def run_stage(
    username: str, project_id: int, stage: str, instruction: str = ""
) -> dict[str, Any] | None:
    """执行非初稿环节（同步 JSON）；初稿环节请用 run_draft_stream。"""
    status, data = await _request(
        "POST",
        f"/novels/{project_id}/stages/{stage}/run",
        username=username,
        body={"instruction": instruction},
    )
    return data if isinstance(data, dict) else None


async def advance(username: str, project_id: int, force: bool = False) -> dict[str, Any] | None:
    status, data = await _request(
        "POST", f"/novels/{project_id}/advance", username=username, body={"force": force}
    )
    return data if isinstance(data, dict) else None


async def reject(username: str, project_id: int, reason: str) -> dict[str, Any] | None:
    status, data = await _request(
        "POST", f"/novels/{project_id}/reject", username=username, body={"reason": reason}
    )
    return data if isinstance(data, dict) else None


async def run_draft_stream(
    username: str, project_id: int, instruction: str = ""
):
    """执行初稿环节：消费管理后台 SSE，逐事件 yield dict（type=delta/stage_done/error）。"""
    url = f"{AGENT_KB_BASE}/novels/{project_id}/stages/初稿/run"
    body = {"instruction": instruction}
    params = {"platform_user": username}
    try:
        async with httpx.AsyncClient(timeout=_DRAFT_TIMEOUT) as client:
            async with client.stream(
                "POST", url, params=params, json=body, headers=_headers()
            ) as resp:
                if resp.status_code != 200:
                    yield {"type": "error", "content": f"管理后台返回 {resp.status_code}"}
                    return
                async for line in resp.aiter_lines():
                    line = (line or "").strip()
                    if not line.startswith("data:"):
                        continue
                    payload = line[5:].strip()
                    if not payload:
                        continue
                    try:
                        obj = json.loads(payload)
                    except ValueError:
                        continue
                    if isinstance(obj, dict):
                        yield obj
    except httpx.HTTPError as exc:
        yield {"type": "error", "content": f"初稿流失败：{exc}"}
