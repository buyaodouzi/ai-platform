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


def _active_tools(enabled_skill_ids: frozenset[int] | None = None) -> list:
    """从管理后台读启用的工具 code，过滤硬编码工具；再追加「已发布且当前用户已启用」的 skill 工具。"""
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
    # 动态工具：按用户已启用的 skill 过滤（enabled_skill_ids=None 表示不过滤）
    tools.extend(build_skill_tools(enabled_skill_ids))
    return tools


def build_agent(enabled_skill_ids: frozenset[int] | None = None):
    tools = _active_tools(enabled_skill_ids)
    llm = _build_llm().bind_tools(tools)

    def agent_node(state: AgentState) -> dict:
        # 调用已绑定工具的 LLM，产出新的 AI 消息（可能含 tool_calls）
        response = llm.invoke(state["messages"])
        return {"messages": [response]}

    builder = StateGraph(AgentState)
    builder.add_node("agent", agent_node)
    builder.add_node("tools", ToolNode(tools))
    builder.add_edge(START, "agent")
    # agent 之后：LLM 决定调工具 → tools，否则 → END
    builder.add_conditional_edges("agent", tools_condition)
    builder.add_edge("tools", "agent")

    # 无 checkpointer：每次请求传入完整历史，历史唯一来源是 MySQL（控制面无状态）
    return builder.compile()


# 全局 agent 图缓存：按「用户已启用 skill 集合」分 key，TTL 惰性重建，实现工具热加载。
# key=None 表示不过滤（全部 skill）；frozenset() 表示该用户未启用任何 skill。
_GRAPH_LOCK = threading.Lock()
_graph_cache: dict = {}
GRAPH_TTL = 30.0  # 秒


def get_agent_graph(enabled_skill_ids: frozenset[int] | None = None):
    """获取 agent 图；超过 TTL 后按需重建，从而热加载最新的工具集与已发布 skill。"""
    key = enabled_skill_ids
    now = time.time()
    with _GRAPH_LOCK:
        entry = _graph_cache.get(key)
        if entry is None or (now - entry[0]) > GRAPH_TTL:
            entry = (now, build_agent(enabled_skill_ids))
            _graph_cache[key] = entry
        return entry[1]
