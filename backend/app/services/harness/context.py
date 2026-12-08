"""上下文裁剪（trim）：控制喂给 LLM 的历史长度，避免超出上下文窗口。

策略：Last-N 消息数硬上限 + token 预算，保留 system 消息，从 human 消息边界开始。
分两套：LangChain 消息（agent 路径）与 {role, content} 字典（纯对话 llm.py 路径）。
"""
from __future__ import annotations

from langchain_core.messages import BaseMessage
from langchain_core.messages.utils import trim_messages

from app.core.config import settings


def trim_langchain_messages(messages: list[BaseMessage]) -> list[BaseMessage]:
    """裁剪 LangChain 消息列表：先按消息数硬上限取尾部，再按 token 预算裁剪。"""
    if not messages:
        return messages
    max_messages = settings.context_max_messages
    if max_messages > 0 and len(messages) > max_messages:
        messages = messages[-max_messages:]
    return trim_messages(
        list(messages),
        max_tokens=settings.context_max_tokens,
        token_counter="approximate",
        strategy="last",
        include_system=True,
        start_on="human",
    )


def _approx_size(text: str) -> int:
    """粗略 token 估算：2 字符 ≈ 1 token（保守）。"""
    return max(1, len(text or "") // 2)


def trim_dict_messages(messages: list[dict]) -> list[dict]:
    """裁剪 {role, content} 字典消息列表（纯对话路径 llm.py 用）。"""
    if not messages:
        return messages
    system = [m for m in messages if m.get("role") == "system"]
    rest = [m for m in messages if m.get("role") != "system"]

    max_messages = settings.context_max_messages
    if max_messages > 0 and len(rest) > max_messages:
        rest = rest[-max_messages:]

    kept: list[dict] = []
    total = 0
    for m in reversed(rest):
        size = _approx_size(str(m.get("content", "")))
        if kept and total + size > settings.context_max_tokens:
            break
        kept.append(m)
        total += size
    kept.reverse()
    return system + kept
