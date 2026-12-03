"""MCP 工具宿主（HTTP 版）：从管理后台拉取已发布 MCP 的 tools，构建 LangChain 工具。

与 skill 一致：助手平台只做 HTTP 客户端；stdio 子进程的拉起与会话管理
由管理后台的 app/mcp_runtime 负责（方案 A：模块；预留拆成独立容器 B）。
"""
from __future__ import annotations

import os
from typing import Optional

import httpx
import pydantic
from langchain_core.tools import StructuredTool

KB_BASE = os.getenv("AGENT_KB_BASE_URL", "http://host.docker.internal:8001/api/v1")
KB_MCPS_URL = f"{KB_BASE}/mcps"
KB_SERVICE_API_KEY = os.getenv("KB_SERVICE_API_KEY", "kb-internal-9f8e7d6c5b4a")
_AUTH_HEADERS = {"Authorization": f"Bearer {KB_SERVICE_API_KEY}"}


def _args_model(name: str, schema: dict | None) -> type[pydantic.BaseModel]:
    """按 MCP 工具的 input_schema 动态生成 pydantic 模型（作为 args_schema）。"""
    props = (schema or {}).get("properties") or {}
    fields: dict = {}
    for key, meta in props.items():
        py_type = {"number": float, "integer": int, "boolean": bool}.get(meta.get("type"), str)
        fields[key] = (
            Optional[py_type],
            pydantic.Field(default=None, description=meta.get("description", "")),
        )
    return pydantic.create_model(f"Mcp_{name}_Args", **fields)


def _one_tool(mcp_id: int, tool: dict) -> StructuredTool:
    name = f"mcp_{mcp_id}_{tool['name']}"
    args_model = _args_model(name, tool.get("input_schema"))

    def func(**kwargs) -> str:
        try:
            resp = httpx.post(
                f"{KB_MCPS_URL}/{mcp_id}/call",
                json={"name": tool["name"], "arguments": kwargs},
                headers=_AUTH_HEADERS,
                timeout=60.0,
            )
            resp.raise_for_status()
            return resp.json().get("result", "")
        except Exception as exc:  # noqa: BLE001
            return f"MCP 调用失败：{exc}"

    desc = (tool.get("description") or "").strip() or tool["name"]
    return StructuredTool.from_function(func, name=name, description=desc, args_schema=args_model)


def build_mcp_tools(enabled_ids: frozenset[int] | None = None) -> list:
    """拉取「已发布」MCP 的 tools（按用户过滤），构建为 LangChain 工具。

    失败时返回空列表，不阻断 agent 启动。
    """
    try:
        resp = httpx.get(KB_MCPS_URL, headers=_AUTH_HEADERS, timeout=15.0)
        resp.raise_for_status()
        mcps = [m for m in resp.json() if m.get("status") == "published"]
    except Exception:
        return []
    if enabled_ids is not None:
        mcps = [m for m in mcps if m.get("id") in enabled_ids]

    tools = []
    for m in mcps:
        try:
            r = httpx.get(f"{KB_MCPS_URL}/{m['id']}/tools", headers=_AUTH_HEADERS, timeout=30.0)
            r.raise_for_status()
            tlist = r.json()
        except Exception:
            continue
        for t in tlist:
            tools.append(_one_tool(m["id"], t))
    return tools
