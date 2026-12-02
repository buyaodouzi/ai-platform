"""工具宿主：agent 可调用的工具注册表。

- 内置工具：calculator / kb_search
- 动态工具：从管理后台拉取「已发布」的 skill，动态构建为可调用工具（最小闭环 L1）
"""
from __future__ import annotations

import ast
import operator as _op
import os
from typing import Optional

import httpx
import pydantic
from langchain_core.tools import StructuredTool, tool

# 白名单：只允许这些 AST 节点，杜绝任意代码执行
_BIN_OPS = {
    ast.Add: _op.add,
    ast.Sub: _op.sub,
    ast.Mult: _op.mul,
    ast.Div: _op.truediv,
    ast.Pow: _op.pow,
    ast.Mod: _op.mod,
    ast.FloorDiv: _op.floordiv,
}
_UNARY_OPS = {
    ast.USub: _op.neg,
    ast.UAdd: _op.pos,
}


def _eval(node: ast.AST):
    if isinstance(node, ast.Expression):
        return _eval(node.body)
    if isinstance(node, ast.Constant) and isinstance(node.value, (int, float)):
        return node.value
    if isinstance(node, ast.BinOp) and type(node.op) in _BIN_OPS:
        return _BIN_OPS[type(node.op)](_eval(node.left), _eval(node.right))
    if isinstance(node, ast.UnaryOp) and type(node.op) in _UNARY_OPS:
        return _UNARY_OPS[type(node.op)](_eval(node.operand))
    raise ValueError("仅支持数字与 + - * / // % ** 运算")


@tool
def calculator(expression: str) -> str:
    """计算一个数学表达式。支持 + - * / // % ** 和括号，例如 \"(23*17)+8\" 或 \"2**10\"。"""
    try:
        tree = ast.parse(expression, mode="eval")
        return str(_eval(tree))
    except Exception as exc:  # noqa: BLE001
        return f"计算失败：{exc}"


# ---------- 管理后台（agent-knowledge-base）基础地址 ----------
# 本地 Docker Desktop → http://host.docker.internal:8001/api/v1
# 云端 → 由 compose 注入 AGENT_KB_BASE_URL=http://agent-kb-backend:8000/api/v1
AGENT_KB_BASE = os.getenv("AGENT_KB_BASE_URL", "http://host.docker.internal:8001/api/v1")
KB_SERVICE_API_KEY = os.getenv("KB_SERVICE_API_KEY", "kb-internal-9f8e7d6c5b4a")
_AUTH_HEADERS = {"Authorization": f"Bearer {KB_SERVICE_API_KEY}"}

KB_RETRIEVE_URL = f"{AGENT_KB_BASE}/retrieve"
KB_SKILLS_URL = f"{AGENT_KB_BASE}/skills"


@tool
def kb_search(query: str) -> str:
    """在知识库文档中检索与查询相关的内容。输入检索查询文本，返回相关文档片段及出处。"""
    try:
        resp = httpx.post(
            KB_RETRIEVE_URL, json={"query": query, "top_k": 5}, timeout=60.0, headers=_AUTH_HEADERS
        )
        resp.raise_for_status()
        chunks = resp.json().get("chunks", [])
        if not chunks:
            return "知识库中未找到相关内容。"
        lines = [
            f"【{i}】《{c.get('document_name', '')}》：{c.get('content', '')}"
            for i, c in enumerate(chunks, 1)
        ]
        return "\n\n".join(lines)
    except Exception as exc:  # noqa: BLE001
        return f"知识库检索失败：{exc}"


# 内置工具注册表
TOOLS = [calculator, kb_search]


# ---------- 动态 skill 工具（最小闭环 L1）----------

def _skill_args_model(name: str, schema: dict | None) -> type[pydantic.BaseModel]:
    """根据 skill 的参数 JSON Schema 动态生成 pydantic 模型（作为工具的 args_schema）。

    L1 简化：类型仅映射 number/integer/boolean/string，其余一律按 string；
    所有字段可选、默认 None。更完整的类型映射见 SKILL-PRODUCTION-GAPS.md。
    """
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
    """拉取管理后台「已发布」的 skill，动态构建为 Agent 工具。

    enabled_ids：当前用户「已安装且启用」的 skill id 集合；None 表示不过滤（全部）。
    失败时返回空列表（不阻断 agent 启动），把可用性放在首位。
    """
    try:
        resp = httpx.get(KB_SKILLS_URL, headers=_AUTH_HEADERS, timeout=15.0)
        resp.raise_for_status()
        skills = [s for s in resp.json() if s.get("status") == "published"]
    except Exception:
        return []
    if enabled_ids is not None:
        skills = [s for s in skills if s.get("id") in enabled_ids]
    return [_one_skill_tool(s) for s in skills]
