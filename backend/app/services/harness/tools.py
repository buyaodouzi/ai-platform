"""工具宿主：从管理后台拉取内置工具构建为远程工具（助手平台不写工具代码）。

- 内置工具：管理后台声明式定义（http/expression），助手平台调 /tools/{code}/call 执行
- Skill：管理后台已发布 skill，动态构建为工具（调 /skills/{id}/invoke）
"""
from __future__ import annotations

import os
from typing import Optional

import httpx
import pydantic
from langchain_core.tools import StructuredTool

# 管理后台基础地址
AGENT_KB_BASE = os.getenv("AGENT_KB_BASE_URL", "http://host.docker.internal:8001/api/v1")
KB_SERVICE_API_KEY = os.getenv("KB_SERVICE_API_KEY", "kb-internal-9f8e7d6c5b4a")
_AUTH_HEADERS = {"Authorization": f"Bearer {KB_SERVICE_API_KEY}"}

KB_TOOLS_URL = f"{AGENT_KB_BASE}/tools"
KB_SKILLS_URL = f"{AGENT_KB_BASE}/skills"


def _args_model(name: str, schema: dict | None) -> type[pydantic.BaseModel]:
    """按 JSON Schema 动态生成 pydantic 模型（作为工具的 args_schema）。"""
    props = (schema or {}).get("properties") or {}
    fields: dict = {}
    for key, meta in props.items():
        py_type = {"number": float, "integer": int, "boolean": bool}.get(meta.get("type"), str)
        fields[key] = (
            Optional[py_type],
            pydantic.Field(default=None, description=meta.get("description", "")),
        )
    return pydantic.create_model(f"Tool_{name}_Args", **fields)


# ---------- 内置工具（远程执行）----------

def _one_builtin_tool(t: dict) -> StructuredTool:
    code = t["code"]
    name = t.get("name") or code
    desc = (t.get("description") or "").strip() or code
    args_model = _args_model(name, t.get("params_schema"))

    def func(**kwargs) -> str:
        try:
            resp = httpx.post(
                f"{KB_TOOLS_URL}/{code}/call",
                json={"arguments": kwargs},
                headers=_AUTH_HEADERS,
                timeout=60.0,
            )
            resp.raise_for_status()
            return resp.json().get("result", "")
        except Exception as exc:  # noqa: BLE001
            return f"工具调用失败：{exc}"

    return StructuredTool.from_function(func, name=name, description=desc, args_schema=args_model)


def build_builtin_tools(tool_ids: set[int] | None = None) -> list:
    """拉取管理后台的内置工具，构建为远程工具；失败返回空列表。

    tool_ids 非空时只保留指定 id 的工具（成员按 agent.tool_ids 精确过滤）。
    """
    try:
        resp = httpx.get(KB_TOOLS_URL, headers=_AUTH_HEADERS, timeout=15.0)
        resp.raise_for_status()
        tools = resp.json()
    except Exception:
        return []
    if tool_ids is not None:
        tools = [t for t in tools if t.get("id") in tool_ids]
    return [_one_builtin_tool(t) for t in tools if t.get("enabled") == 1]


# ---------- 动态 skill 工具 ----------

def _skill_args_model(name: str, schema: dict | None) -> type[pydantic.BaseModel]:
    props = (schema or {}).get("properties") or {}
    fields: dict = {}
    for key, meta in props.items():
        py_type = {"number": float, "integer": int, "boolean": bool}.get(meta.get("type"), str)
        fields[key] = (
            Optional[py_type],
            pydantic.Field(default=None, description=meta.get("description", "")),
        )
    return pydantic.create_model(f"Skill_{name}_Args", **fields)


def _one_skill_tool(s: dict):
    sid = s.get("id")
    name = f"skill_{sid}"  # 工具名需为合法标识符，故用 id 后缀
    desc = f"[Skill {s.get('name')}] {(s.get('description') or '').strip()}".strip()

    # 指令型（SKILL.md）：无参工具，调用即返回其指令内容，供 LLM 阅读并遵循
    if s.get("skill_type") == "prompt":
        instructions = s.get("instructions") or ""
        noargs = pydantic.create_model(f"Skill_{sid}_NoArgs")

        def _load() -> str:
            return instructions

        return StructuredTool.from_function(_load, name=name, description=desc, args_schema=noargs)

    # 可执行型：按参数 Schema 构建结构化工具，调用管理后台 invoke 执行
    args_model = _skill_args_model(str(sid), s.get("parameters"))

    def func(**kwargs) -> str:
        try:
            resp = httpx.post(
                f"{KB_SKILLS_URL}/{sid}/invoke",
                json={"params": kwargs},
                headers=_AUTH_HEADERS,
                timeout=30.0,
            )
            resp.raise_for_status()
            data = resp.json()
            if data.get("ok"):
                return data.get("result") or ""
            return f"Skill 调用失败：{data.get('error')}"
        except Exception as exc:  # noqa: BLE001
            return f"Skill 调用异常：{exc}"

    return StructuredTool.from_function(func, name=name, description=desc, args_schema=args_model)


def build_skill_tools(enabled_ids: set[int] | None = None) -> list:
    """拉取管理后台「已发布」的 skill，动态构建为 Agent 工具。"""
    try:
        resp = httpx.get(KB_SKILLS_URL, headers=_AUTH_HEADERS, timeout=15.0)
        resp.raise_for_status()
        skills = [s for s in resp.json() if s.get("status") == "published"]
    except Exception:
        return []
    if enabled_ids is not None:
        skills = [s for s in skills if s.get("id") in enabled_ids]
    return [_one_skill_tool(s) for s in skills]
