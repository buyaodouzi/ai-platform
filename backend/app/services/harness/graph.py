"""LangGraph 推理循环：agent → tools → agent → ... → END。

这是 harness 的「大脑」：LLM 决定直接回答还是调用工具，工具结果喂回 LLM 循环。
P0 以无状态形式跑在控制面内（每次由端点层传入完整历史，历史唯一来源是 MySQL）；
P1 抽成独立 harness-runtime 镜像后，本文件仍是核心。
"""
from __future__ import annotations

import threading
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


def _build_llm(model_config: dict) -> ChatOpenAI:
    """OpenAI 兼容协议连接模型（base_url 含 /v1）。"""
    return ChatOpenAI(
        model=model_config.get("model", settings.agent_model),
        base_url=model_config.get("api_base", f"{settings.deepseek_base_url.rstrip('/')}/v1").rstrip("/"),
        api_key=model_config.get("api_key", settings.deepseek_api_key) or "not-configured",
        temperature=settings.agent_temperature,
        streaming=True,
        stream_usage=True,
        timeout=120,
        max_retries=1,
    )


def _active_tools(
    enabled_skill_ids: frozenset[int] | None = None,
    enabled_mcp_ids: frozenset[int] | None = None,
) -> list:
    """汇总内置工具 + 已发布 skill 工具 + 已发布 MCP 工具。"""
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
    tools.extend(build_mcp_tools(enabled_mcp_ids))
    return tools


def build_agent(
    model_config: dict,
    enabled_skill_ids: frozenset[int] | None = None,
    enabled_mcp_ids: frozenset[int] | None = None,
):
    tools = _active_tools(enabled_skill_ids, enabled_mcp_ids)
    llm = _build_llm(model_config).bind_tools(tools)

    def agent_node(state: AgentState) -> dict:
        response = llm.invoke(state["messages"])
        return {"messages": [response]}

    builder = StateGraph(AgentState)
    builder.add_node("agent", agent_node)
    builder.add_node("tools", ToolNode(tools))
    builder.add_edge(START, "agent")
    builder.add_conditional_edges("agent", tools_condition)
    builder.add_edge("tools", "agent")

    return builder.compile()


# 全局 agent 图缓存：按「用户已启用 skill 集合 + mcp 集合」分 key，TTL 惰性重建。
_graph_lock = threading.Lock()
_graph_cache: dict = {}
GRAPH_TTL = 30.0  # 秒


def get_agent_graph(
    model_config: dict,
    enabled_skill_ids: frozenset[int] | None = None,
    enabled_mcp_ids: frozenset[int] | None = None,
):
    """获取 agent 图；超过 TTL 后按需重建，从而热加载最新工具集与已发布 skill/mcp。"""
    key = (model_config.get("model"), enabled_skill_ids, enabled_mcp_ids)
    now = time.time()
    with _graph_lock:
        entry = _graph_cache.get(key)
        if entry is None or (now - entry[0]) > GRAPH_TTL:
            entry = (now, build_agent(model_config, enabled_skill_ids, enabled_mcp_ids))
            _graph_cache[key] = entry
        return entry[1]
