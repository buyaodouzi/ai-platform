"""app/services/harness/web_search.py —— 联网搜索工具（Agent 内置工具）。

用 DuckDuckGo 即时回答 API（无需 key）做基础联网检索，返回标题 + 摘要 + 链接。
生产可替换为 Tavily / Bing / SerpAPI 等带 key 的搜索服务，这里保持零依赖零密钥。

fail-open：网络异常 / 超时返回错误字符串（作为工具结果回给 LLM），不抛异常。
"""
from __future__ import annotations

import httpx
from langchain_core.tools import StructuredTool
from pydantic import BaseModel, Field

from app.core.config import settings

_DDG_URL = "https://api.duckduckgo.com/"


class WebSearchArgs(BaseModel):
    query: str = Field(description="要搜索的关键词或问题")


def _search(query: str, max_results: int) -> str:
    """调用 DuckDuckGo 即时回答 API，返回格式化文本结果。"""
    try:
        resp = httpx.get(
            _DDG_URL,
            params={"q": query, "format": "json", "no_html": 1, "skip_disambig": 1},
            timeout=15.0,
        )
        resp.raise_for_status()
        data = resp.json()
    except Exception as exc:  # noqa: BLE001
        return f"联网搜索失败：{exc}"

    results: list[str] = []
    abstract = (data.get("AbstractText") or "").strip()
    if abstract:
        title = data.get("Heading") or query
        url = data.get("AbstractURL") or ""
        results.append(f"[1] {title}\n{abstract}\n来源: {url}".strip())

    idx = len(results) + 1
    for topic in data.get("RelatedTopics", []) or []:
        if isinstance(topic, dict) and topic.get("Text"):
            text = (topic.get("Text") or "").strip()
            url = topic.get("FirstURL") or ""
            if text:
                results.append(f"[{idx}] {text}\n来源: {url}".strip())
                idx += 1
            if len(results) >= max_results:
                break

    if not results:
        return f"未找到关于「{query}」的结果。"
    return "\n\n".join(results)


def build_web_search_tool() -> StructuredTool:
    """构建联网搜索工具；未启用时返回一个置空占位（调用方按需过滤）。

    返回的始终是合法 StructuredTool（web_search）；禁用态通过 description 标记，
    由 _active_tools 根据 settings.web_search_enabled 决定是否加入。
    """
    return StructuredTool.from_function(
        func=lambda query: _search(query, settings.web_search_max_results),
        name="web_search",
        description=(
            "联网搜索工具：当需要获取实时信息、最新资讯、或知识库之外的事实时使用。"
            "输入一个搜索关键词或问题，返回带 [编号] 的标题、摘要与来源链接。"
            "回答时请用 [编号](来源链接) 的形式标注引用来源，便于用户核对与溯源。"
        ),
        args_schema=WebSearchArgs,
    )


def web_search_tools() -> list:
    """按配置返回联网搜索工具列表（禁用时为空列表）。"""
    if not settings.web_search_enabled:
        return []
    return [build_web_search_tool()]
