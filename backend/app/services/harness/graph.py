"""LangGraph 推理循环：agent → tools → agent → ... → END。

这是 harness 的「大脑」：LLM 决定直接回答还是调用工具，工具结果喂回 LLM 循环。
P0 以无状态形式跑在控制面内（每次由端点层传入完整历史，历史唯一来源是 MySQL）；
P1 抽成独立 harness-runtime 镜像后，本文件仍是核心。
"""
from __future__ import annotations

import asyncio
import time
from typing import Annotated, TypedDict

from langchain_openai import ChatOpenAI
from langgraph.graph import END, START, StateGraph
from langgraph.graph.message import add_messages
from langgraph.prebuilt import ToolNode, tools_condition

from app.core.config import settings
from app.services.harness.mcp_tools import build_mcp_tools
from app.services.harness.tools import TOOLS, build_skill_tools


class AgentState(TypedDict):
    """agent 状态：会话消息列表，add_messages 归并（去重、按 id 合并）。"""

    messages: Annotated[list, add_messages]


def _build_llm() -> ChatOpenAI:
    """OpenAI 兼容协议连 DeepSeek（base_url 指向 /v1）。"""
    return ChatOpenAI(
        model=settings.agent_model,
        base_url=f"{settings.deepseek_base_url.rstrip('/')}/v1",
        api_key=settings.deepseek_api_key or "not-configured",
        temperature=settings.agent_temperature,
        streaming=True,
        timeout=120,
        max_retries=1,
    )


async def _active_tools(
    enabled_skill_ids: frozenset[int] | None = None,
    enabled_mcp_ids: frozenset[int] | None = None,
) -> tuple[list, object | None]:
    """汇总内置工具 + 已发布 skill 工具 + 已发布 MCP 工具。返回 (tools, mcp_client)。"""
    import os

    import httpx

    url = os.getenv("KB_TOOLS_URL", "http://host.docker.internal:8001/api/v1/tools")
    key = os.getenv("KB_SERVICE_API_KEY", "kb-internal-9f8e7d6c5b4a")
    tools: list = list(TOOLS)
    try:
        resp = httpx.get(url, headers={"Authorization": f"Bearer {key}"}, timeout=10)
        if resp.status_code == 200:
            codes = {t.get("code") for t in resp.json()}
            tools = [t for t in TOOLS if t.name in codes]
    except Exception:
        pass  # 失败回退：内置工具全部启用

    tools.extend(build_skill_tools(enabled_skill_ids))

    mcp_tools, mcp_client = await build_mcp_tools(enabled_mcp_ids)
    tools.extend(mcp_tools)
    return tools, mcp_client


async def build_agent(
    enabled_skill_ids: frozenset[int] | None = None,
    enabled_mcp_ids: frozenset[int] | None = None,
):
    """构建并编译 LangGraph 图，返回 (graph, mcp_client)。"""
    tools, mcp_client = await _active_tools(enabled_skill_ids, enabled_mcp_ids)
    llm = _build_llm().bind_tools(tools)

    def agent_node(state: AgentState) -> dict:
        response = llm.invoke(state["messages"])
        return {"messages": [response]}

    builder = StateGraph(AgentState)
    builder.add_node("agent", agent_node)
    builder.add_node("tools", ToolNode(tools))
    builder.add_edge(START, "agent")
    builder.add_conditional_edges("agent", tools_condition)
    builder.add_edge("tools", "agent")

    return builder.compile(), mcp_client


# 全局 agent 图缓存：按「用户已启用 skill 集合 + mcp 集合」分 key，TTL 惰性重建。
# key 为 (frozenset, frozenset)；None 表示不过滤。
_graph_lock = asyncio.Lock()
_graph_cache: dict = {}  # key -> {"graph":..., "at":..., "mcp_client":...}
GRAPH_TTL = 30.0  # 秒


async def get_agent_graph(
    enabled_skill_ids: frozenset[int] | None = None,
    enabled_mcp_ids: frozenset[int] | None = None,
):
    """获取 agent 图；超过 TTL 后按需重建，从而热加载最新工具集与已发布 skill/mcp。"""
    key = (enabled_skill_ids, enabled_mcp_ids)
    now = time.time()
    async with _graph_lock:
        entry = _graph_cache.get(key)
        if entry is None or (now - entry["at"]) > GRAPH_TTL:
            # 旧 entry 的 mcp_client 随引用丢弃由 GC 回收（0.3.x 无显式 close）
            graph, mcp_client = await build_agent(enabled_skill_ids, enabled_mcp_ids)
            _graph_cache[key] = {"graph": graph, "at": now, "mcp_client": mcp_client}
        return _graph_cache[key]["graph"]
