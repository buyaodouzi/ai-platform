"""app/services/harness/kb_retrieve.py —— 内部知识库检索工具（Agent 内置工具）。

让 Agent 在对话中能主动查企业知识库：调用管理后台（agent-knowledge-base）的
`POST /retrieve` 接口，返回命中切片 + 引用出处 + 实体关系 + 关系自然语言答案。

与 web_search（外部联网）互补：kb_retrieve 查的是企业私有知识库，答案可溯源到文档。
认证复用服务账号（Bearer KB_SERVICE_API_KEY），与内置工具/skill/quota 同一套凭证。

fail-open：后台不可达 / 超时返回错误字符串（作为工具结果回给 LLM），不抛异常。
"""
from __future__ import annotations

import os

import httpx
from langchain_core.tools import StructuredTool
from pydantic import BaseModel, Field

from app.core.config import settings

_AGENT_KB_BASE = os.getenv("AGENT_KB_BASE_URL", "http://host.docker.internal:8001/api/v1")
_KB_SERVICE_API_KEY = os.getenv("KB_SERVICE_API_KEY", "kb-internal-9f8e7d6c5b4a")
_AUTH_HEADERS = {"Authorization": f"Bearer {_KB_SERVICE_API_KEY}"}


class KbRetrieveArgs(BaseModel):
    query: str = Field(description="检索问题或关键词，用自然语言描述想从知识库查找的内容")
    top_k: int = Field(default=5, description="返回的切片数量，默认 5")


def _retrieve(query: str, top_k: int, kb_ids: frozenset[int] | None = None) -> str:
    """调管理后台 /retrieve 接口，把切片 + 关系 + 关系答案格式化为文本。

    kb_ids：Agent 绑定的知识库 id 集合（非空时只检索这些知识库；None/空 = 检索全部）。
    """
    body: dict = {"query": query, "top_k": top_k}
    if kb_ids:
        body["kb_ids"] = sorted(kb_ids)
    try:
        resp = httpx.post(
            f"{_AGENT_KB_BASE}/retrieve",
            json=body,
            headers=_AUTH_HEADERS,
            timeout=30.0,
        )
        resp.raise_for_status()
        data = resp.json()
    except Exception as exc:  # noqa: BLE001
        return f"知识库检索失败：{exc}"

    lines: list[str] = []
    chunks = data.get("chunks") or []
    for i, c in enumerate(chunks, 1):
        doc = c.get("document_name") or ""
        content = (c.get("content") or "").strip()
        if content:
            lines.append(f"{i}. 【{doc}】{content}")

    relationships = data.get("relationships") or []
    if relationships:
        lines.append("实体关系：")
        for r in relationships:
            src = r.get("source") or ""
            tgt = r.get("target") or ""
            rel = r.get("relation") or "相关"
            lines.append(f"- {src} --{rel}--> {tgt}")

    answer = data.get("relationship_answer")
    if answer:
        lines.append(f"关系答案：{answer}")

    if not lines:
        return f"知识库中未找到关于「{query}」的内容。"
    return "\n".join(lines)


def build_kb_retrieve_tool(kb_ids: frozenset[int] | None = None) -> StructuredTool:
    """构建内部知识库检索工具；kb_ids 非空时把检索限定在绑定的知识库内。"""
    return StructuredTool.from_function(
        func=lambda query, top_k=settings.kb_retrieve_top_k: _retrieve(query, top_k, kb_ids),
        name="kb_retrieve",
        description=(
            "内部知识库检索工具：当需要查询企业私有知识库、内部文档、规章制度、"
            "项目资料等知识库内容时使用。输入一个检索问题或关键词，返回命中切片、"
            "引用出处文档名、实体关系与关系答案。与 web_search 区分：本工具查内部知识库，"
            "web_search 查外部互联网。"
        ),
        args_schema=KbRetrieveArgs,
    )


def kb_retrieve_tools(kb_ids: frozenset[int] | None = None) -> list:
    """按配置返回内部知识库检索工具列表（禁用时为空列表）。

    kb_ids 非空时只检索绑定的知识库（Agent 级知识库绑定）。
    """
    if not settings.kb_retrieve_enabled:
        return []
    return [build_kb_retrieve_tool(kb_ids)]
