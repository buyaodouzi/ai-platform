"""Agent 服务层：历史消息 ↔ LangChain 消息转换 + 图执行。

边界约定（为 P1 拆分做准备）：
- 本层不碰数据库（历史由调用方传入）
- 本层不碰 HTTP（SSE 由端点层组装）
- 只做「消息转换 + 跑图」
"""
from __future__ import annotations

from langchain_core.messages import AIMessage, HumanMessage, SystemMessage

from app.services.harness.graph import get_agent_graph, get_checkpointer


def to_langchain_messages(history: list[dict]) -> list:
    """把落库的 {role, content, id?} 列表转成 LangChain 消息列表。

    system→SystemMessage / user→HumanMessage / assistant→AIMessage
    id 透传，保证 checkpoint 的 add_messages 能按 id 去重。
    （tool 角色 P0 不落库，历史里不会出现）
    """
    messages = []
    for item in history:
        role = item["role"]
        content = item["content"]
        kwargs: dict = {"content": content}
        if item.get("id"):
            kwargs["id"] = item["id"]
        if role == "system":
            messages.append(SystemMessage(**kwargs))
        elif role == "user":
            messages.append(HumanMessage(**kwargs))
        elif role == "assistant":
            messages.append(AIMessage(**kwargs))
    return messages


async def _graph_input(messages: list, thread_id: str | None) -> list:
    """构建 graph 输入。

    有 thread_id 时走 checkpoint：
    - checkpoint 已有该会话 → 只传最新一条消息（messages 末尾），避免重复；
    - checkpoint 为空（首条 / 被清） → 用全量 messages seed。
    无 thread_id（如编排成员）→ 原样传入。
    """
    if not thread_id or not messages:
        return messages
    checkpointer = get_checkpointer()
    existing = await checkpointer.aget(
        {"configurable": {"thread_id": thread_id, "checkpoint_ns": ""}}
    )
    if existing:
        return [messages[-1]]
    return messages


async def run(
    messages: list,
    model_config: dict,
    enabled_skill_ids: frozenset[int] | None = None,
    enabled_mcp_ids: frozenset[int] | None = None,
    tool_ids: frozenset[int] | None = None,
    thread_id: str | None = None,
    kb_ids: frozenset[int] | None = None,
    username: str | None = None,
    novel_agent: bool = False,
) -> AIMessage:
    """非流式：跑完整张图，返回最终 AI 消息。"""
    graph = get_agent_graph(
        model_config, tool_ids, enabled_skill_ids, enabled_mcp_ids, kb_ids, username, novel_agent
    )
    config = {"configurable": {"thread_id": thread_id}} if thread_id else None
    result = await graph.ainvoke(
        {"messages": await _graph_input(messages, thread_id)}, config=config
    )
    return result["messages"][-1]


async def run_with_usage(
    messages: list,
    model_config: dict,
    enabled_skill_ids: frozenset[int] | None = None,
    enabled_mcp_ids: frozenset[int] | None = None,
    tool_ids: frozenset[int] | None = None,
    thread_id: str | None = None,
    kb_ids: frozenset[int] | None = None,
    username: str | None = None,
    novel_agent: bool = False,
) -> tuple[str, dict]:
    """非流式：跑完整张图，返回 (最终文本, 累计 token 用量)。

    注意：thread_id 非空（checkpoint 模式）时 result["messages"] 是全量历史，
    累计 usage 会重复计入旧消息——当前编排路径不传 thread_id，无此问题；待 Phase2 修正。
    """
    graph = get_agent_graph(
        model_config, tool_ids, enabled_skill_ids, enabled_mcp_ids, kb_ids, username, novel_agent
    )
    config = {"configurable": {"thread_id": thread_id}} if thread_id else None
    result = await graph.ainvoke(
        {"messages": await _graph_input(messages, thread_id)}, config=config
    )
    last = result["messages"][-1]
    text = last.content if hasattr(last, "content") else str(last)
    usage = {"prompt_tokens": 0, "completion_tokens": 0}
    for m in result["messages"]:
        u = getattr(m, "usage_metadata", None)
        if u:
            usage["prompt_tokens"] += u.get("input_tokens", 0) or 0
            usage["completion_tokens"] += u.get("output_tokens", 0) or 0
    return text, usage


async def stream(
    messages: list,
    model_config: dict,
    enabled_skill_ids: frozenset[int] | None = None,
    enabled_mcp_ids: frozenset[int] | None = None,
    tool_ids: frozenset[int] | None = None,
    thread_id: str | None = None,
    kb_ids: frozenset[int] | None = None,
    username: str | None = None,
    novel_agent: bool = False,
):
    """流式：逐 chunk 产出 (message_chunk, metadata)，由端点层组装 SSE。"""
    graph = get_agent_graph(
        model_config, tool_ids, enabled_skill_ids, enabled_mcp_ids, kb_ids, username, novel_agent
    )
    config = {"configurable": {"thread_id": thread_id}} if thread_id else None
    async for chunk, meta in graph.astream(
        {"messages": await _graph_input(messages, thread_id)},
        config=config,
        stream_mode="messages",
    ):
        yield chunk, meta
