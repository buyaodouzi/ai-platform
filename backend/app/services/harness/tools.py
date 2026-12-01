"""工具宿主：agent 可调用的工具注册表。

新增工具只需：写一个 @tool 函数 → 追加进 TOOLS 列表。
后续 P3 扩展为「从管理后台目录动态加载 skill/mcp/插件」。
"""
from __future__ import annotations

import ast
import operator as _op
import os

import httpx
from langchain_core.tools import tool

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


# 知识库检索接口（管理后台 agent-knowledge-base）
KB_RETRIEVE_URL = os.getenv(
    "KB_RETRIEVE_URL", "http://host.docker.internal:8001/api/v1/retrieve"
)
KB_SERVICE_API_KEY = os.getenv("KB_SERVICE_API_KEY", "kb-internal-9f8e7d6c5b4a")
_AUTH_HEADERS = {"Authorization": f"Bearer {KB_SERVICE_API_KEY}"}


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


# 工具注册表：新增工具只需在此追加
TOOLS = [calculator, kb_search]
