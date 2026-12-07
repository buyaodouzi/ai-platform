"""Agent 服务层：历史消息 ↔ LangChain 消息转换 + 图执行。

边界约定（为 P1 拆分做准备）：
- 本层不碰数据库（历史由调用方传入）
- 本层不碰 HTTP（SSE 由端点层组装）
- 只做「消息转换 + 跑图」
"""
from __future__ import annotations

from langchain_core.messages import AIMessage, HumanMessage, SystemMessage

from app.services.harness.graph import get_agent_graph


def to_langchain_messages(history: list[dict]) -> list:
    """把落库的 {role, content} 列表转成 LangChain 消息列表。

    system→SystemMessage / user→HumanMessage / assistant→AIMessage
    （tool 角色 P0 不落库，历史里不会出现）
    """
    messages = []
    for item in history:
        role = item["role"]
        content = item["content"]
        if role == "system":
            messages.append(SystemMessage(content=content))
        elif role == "user":
            messages.append(HumanMessage(content=content))
        elif role == "assistant":
            messages.append(AIMessage(content=content))
    return messages


async def run(
    messages: list,
    model_config: dict,
    enabled_skill_ids: frozenset[int] | None = None,
    enabled_mcp_ids: frozenset[int] | None = None,
    tool_ids: frozenset[int] | None = None,
) -> AIMessage:
    """非流式：跑完整张图，返回最终 AI 消息。"""
    graph = get_agent_graph(model_config, tool_ids, enabled_skill_ids, enabled_mcp_ids)
    result = await graph.ainvoke({"messages": messages})
    return result["messages"][-1]


async def run_with_usage(
    messages: list,
    model_config: dict,
    enabled_skill_ids: frozenset[int] | None = None,
    enabled_mcp_ids: frozenset[int] | None = None,
    tool_ids: frozenset[int] | None = None,
) -> tuple[str, dict]:
    """非流式：跑完整张图，返回 (最终文本, 累计 token 用量)。"""
    graph = get_agent_graph(model_config, tool_ids, enabled_skill_ids, enabled_mcp_ids)
    result = await graph.ainvoke({"messages": messages})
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
):
    """流式：逐 chunk 产出 (message_chunk, metadata)，由端点层组装 SSE。"""
    graph = get_agent_graph(model_config, tool_ids, enabled_skill_ids, enabled_mcp_ids)
    async for chunk, meta in graph.astream(
        {"messages": messages}, stream_mode="messages"
    ):
        yield chunk, meta
