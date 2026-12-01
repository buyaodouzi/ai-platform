"""LangGraph 推理循环：agent → tools → agent → ... → END。

这是 harness 的「大脑」：LLM 决定直接回答还是调用工具，工具结果喂回 LLM 循环。
P0 以无状态形式跑在控制面内（每次由端点层传入完整历史，历史唯一来源是 MySQL）；
P1 抽成独立 harness-runtime 镜像后，本文件仍是核心。
"""
from __future__ import annotations

from typing import Annotated, TypedDict

from langchain_openai import ChatOpenAI
from langgraph.graph import END, START, StateGraph
from langgraph.graph.message import add_messages
from langgraph.prebuilt import ToolNode, tools_condition

from app.core.config import settings
from app.services.harness.tools import TOOLS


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


def _active_tools() -> list:
    """从管理后台读启用的工具 code，过滤硬编码工具。"""
    import os

    import httpx

    url = os.getenv("KB_TOOLS_URL", "http://host.docker.internal:8001/api/v1/tools")
    key = os.getenv("KB_SERVICE_API_KEY", "kb-internal-9f8e7d6c5b4a")
    try:
        resp = httpx.get(url, headers={"Authorization": f"Bearer {key}"}, timeout=10)
        if resp.status_code == 200:
            codes = {t.get("code") for t in resp.json()}
            return [t for t in TOOLS if t.name in codes]
    except Exception:
        pass
    return list(TOOLS)  # 失败回退：全部启用


def build_agent():
    tools = _active_tools()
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


# 全局 agent 图实例
agent_graph = build_agent()
