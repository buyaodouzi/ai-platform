"""LangGraph 推理循环：agent → tools → agent → ... → END。

这是 harness 的「大脑」：LLM 决定直接回答还是调用工具，工具结果喂回 LLM 循环。
P0 以无状态形式跑在控制面内（每次由端点层传入完整历史，历史唯一来源是 MySQL）；
P1 抽成独立 harness-runtime 镜像后，本文件仍是核心。

checkpoint：会话状态通过 AsyncSqliteSaver 持久化到 SQLite（模型A：每用户 Pod 落 PVC /data）。
"""
from __future__ import annotations

import os
import threading
import time
from typing import Annotated, TypedDict

import aiosqlite
from langchain_openai import ChatOpenAI
from langgraph.checkpoint.sqlite.aio import AsyncSqliteSaver
from langgraph.graph import END, START, StateGraph
from langgraph.graph.message import add_messages
from langgraph.prebuilt import ToolNode, tools_condition

from app.core.config import settings
from app.services.harness.context import trim_langchain_messages
from app.services.harness.kb_retrieve import kb_retrieve_tools
from app.services.harness.mcp_tools import build_mcp_tools
from app.services.harness.novel_tools import _build_novel_tools
from app.services.harness.tools import build_builtin_tools, build_skill_tools
from app.services.harness.web_search import web_search_tools


class AgentState(TypedDict):
    """agent 状态：会话消息列表，add_messages 归并（去重、按 id 合并）。"""

    messages: Annotated[list, add_messages]


# ---- LangGraph checkpoint（SQLite 持久化）----
_checkpointer: AsyncSqliteSaver | None = None
_checkpoint_conn: aiosqlite.Connection | None = None


async def init_checkpointer() -> None:
    """启动时初始化 checkpointer：建连接 + 建表（幂等）。"""
    global _checkpointer, _checkpoint_conn
    if _checkpointer is not None:
        return
    path = os.path.abspath(settings.checkpoint_db_path)
    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    _checkpoint_conn = await aiosqlite.connect(path)
    _checkpointer = AsyncSqliteSaver(_checkpoint_conn)
    await _checkpointer.setup()


async def close_checkpointer() -> None:
    """关闭时释放 checkpointer 连接。"""
    global _checkpointer, _checkpoint_conn
    if _checkpoint_conn is not None:
        await _checkpoint_conn.close()
    _checkpointer = None
    _checkpoint_conn = None


def get_checkpointer() -> AsyncSqliteSaver:
    """获取共享 checkpointer（需先 init_checkpointer）。"""
    if _checkpointer is None:
        raise RuntimeError("checkpointer 未初始化，请先调用 init_checkpointer()")
    return _checkpointer


def _build_llm(model_config: dict) -> ChatOpenAI:
    """OpenAI 兼容协议连接模型（base_url 含 /v1）。

    温度：优先读 Agent 配置（model_config["temperature"]），否则回退全局 settings.agent_temperature。
    """
    return ChatOpenAI(
        model=model_config.get("model", settings.agent_model),
        base_url=model_config.get("api_base", f"{settings.deepseek_base_url.rstrip('/')}/v1").rstrip("/"),
        api_key=model_config.get("api_key", settings.deepseek_api_key) or "not-configured",
        temperature=model_config.get("temperature", settings.agent_temperature),
        streaming=True,
        stream_usage=True,
        timeout=120,
        max_retries=1,
    )


def _active_tools(
    tool_ids: frozenset[int] | None = None,
    enabled_skill_ids: frozenset[int] | None = None,
    enabled_mcp_ids: frozenset[int] | None = None,
    kb_ids: frozenset[int] | None = None,
    username: str | None = None,
    novel_agent: bool = False,
) -> list:
    """汇总内置工具（远程）+ 已发布 skill 工具 + 已发布 MCP 工具 + 联网搜索工具。

    tool_ids 非空时内置工具按指定 id 精确过滤（成员/Agent 按 tool_ids 绑定工具）。
    kb_ids 非空时 kb_retrieve 只检索绑定的知识库（Agent 级知识库绑定）。
    novel_agent=True（主编 Agent）时追加专业写小说 HTTP 工具（归属校验用 username）。
    """
    tools: list = build_builtin_tools(tool_ids)
    tools.extend(build_skill_tools(enabled_skill_ids))
    tools.extend(build_mcp_tools(enabled_mcp_ids))
    tools.extend(web_search_tools())
    tools.extend(kb_retrieve_tools(kb_ids))
    if novel_agent and username:
        tools.extend(_build_novel_tools(username))
    return tools


def build_agent(
    model_config: dict,
    tool_ids: frozenset[int] | None = None,
    enabled_skill_ids: frozenset[int] | None = None,
    enabled_mcp_ids: frozenset[int] | None = None,
    kb_ids: frozenset[int] | None = None,
    username: str | None = None,
    novel_agent: bool = False,
):
    tools = _active_tools(tool_ids, enabled_skill_ids, enabled_mcp_ids, kb_ids, username, novel_agent)
    llm = _build_llm(model_config).bind_tools(tools)

    def agent_node(state: AgentState) -> dict:
        # 上下文裁剪：checkpoint 存全量，喂给 LLM 只保留近期（Last-N + token 预算）
        messages = trim_langchain_messages(state["messages"])
        response = llm.invoke(messages)
        return {"messages": [response]}

    builder = StateGraph(AgentState)
    builder.add_node("agent", agent_node)
    builder.add_node("tools", ToolNode(tools))
    builder.add_edge(START, "agent")
    builder.add_conditional_edges("agent", tools_condition)
    builder.add_edge("tools", "agent")

    return builder.compile(checkpointer=get_checkpointer())


# 全局 agent 图缓存：按「内置工具 id 集合 + 用户已启用 skill 集合 + mcp 集合」分 key，TTL 惰性重建。
_graph_lock = threading.Lock()
_graph_cache: dict = {}
GRAPH_TTL = 30.0  # 秒


def get_agent_graph(
    model_config: dict,
    tool_ids: frozenset[int] | None = None,
    enabled_skill_ids: frozenset[int] | None = None,
    enabled_mcp_ids: frozenset[int] | None = None,
    kb_ids: frozenset[int] | None = None,
    username: str | None = None,
    novel_agent: bool = False,
):
    """获取 agent 图；超过 TTL 后按需重建，从而热加载最新工具集与已发布 skill/mcp。"""
    novel_key = (username, 1) if novel_agent else None
    key = (model_config.get("model"), tool_ids, enabled_skill_ids, enabled_mcp_ids, kb_ids, novel_key)
    now = time.time()
    with _graph_lock:
        entry = _graph_cache.get(key)
        if entry is None or (now - entry[0]) > GRAPH_TTL:
            entry = (
                now,
                build_agent(
                    model_config, tool_ids, enabled_skill_ids, enabled_mcp_ids, kb_ids,
                    username, novel_agent,
                ),
            )
            _graph_cache[key] = entry
        return entry[1]
