"""Agent 模式聊天端点：带工具调用的 LangGraph 推理（流式 SSE）。

与现有 /conversations/{id}/messages（纯对话）的区别：
本端点走 LangGraph，LLM 可调用注册的工具（如 calculator）。

SSE 事件类型：user / tool_call / tool_result / delta / done / error
"""
from __future__ import annotations

import json

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import StreamingResponse
from langchain_core.messages import AIMessageChunk, ToolMessage
from pydantic import BaseModel
from sqlalchemy import select

from app.api.deps import DbSession, get_current_active_user
from app.crud import conversation as conversation_crud
from app.models.message import Message
from app.models.user import User
from app.models.user_config import UserMcp, UserSkill
from app.schemas.conversation import MessageOut
from app.services.harness import agent as harness_agent

router = APIRouter()


class ChatRequest(BaseModel):
    content: str


def _sse(obj: dict) -> str:
    return f"data: {json.dumps(obj, ensure_ascii=False)}\n\n"


def _tool_call_name(tc) -> str:
    """兼容 dict 与对象两种 tool_call 形态。"""
    if isinstance(tc, dict):
        return tc.get("name") or ""
    return getattr(tc, "name", "") or ""


@router.post("/conversations/{conversation_id}/chat")
async def chat(
    conversation_id: int,
    payload: ChatRequest,
    db: DbSession,
    current_user: User = Depends(get_current_active_user),
) -> StreamingResponse:
    conv = await conversation_crud.get(db, conversation_id)
    if conv is None or conv.user_id != current_user.id:
        raise HTTPException(status_code=404, detail="会话不存在")

    # 1. 落库用户消息
    user_msg = await conversation_crud.add_message(
        db,
        conversation_id=conversation_id,
        obj_in={"role": "user", "content": payload.content},
    )

    # 2. 取完整历史并转 LangChain 消息（历史唯一来源是 MySQL）
    result = await db.execute(
        select(Message)
        .where(Message.conversation_id == conversation_id)
        .order_by(Message.created_at)
    )
    history = [
        {"role": m.role, "content": m.content} for m in result.scalars().all()
    ]
    lc_messages = harness_agent.to_langchain_messages(history)

    # 当前用户「已安装且启用」的 skill / mcp id 集合（按用户过滤工具）
    enabled_rows = (
        await db.execute(
            select(UserSkill).where(
                UserSkill.user_id == current_user.id,
                UserSkill.enabled.is_(True),
            )
        )
    ).scalars().all()
    enabled_skill_ids = frozenset(us.skill_id for us in enabled_rows)

    enabled_mcp_rows = (
        await db.execute(
            select(UserMcp).where(
                UserMcp.user_id == current_user.id,
                UserMcp.enabled.is_(True),
            )
        )
    ).scalars().all()
    enabled_mcp_ids = frozenset(um.mcp_id for um in enabled_mcp_rows)

    async def gen():
        yield _sse(
            {
                "type": "user",
                "message": MessageOut.model_validate(user_msg).model_dump(
                    mode="json"
                ),
            }
        )

        answer_parts: list[str] = []
        error: str | None = None
        seen_tools: set[str] = set()
        try:
            async for chunk, _meta in harness_agent.stream(lc_messages, enabled_skill_ids, enabled_mcp_ids):
                if isinstance(chunk, AIMessageChunk):
                    if chunk.content:
                        answer_parts.append(chunk.content)
                        yield _sse({"type": "delta", "content": chunk.content})
                    for tc in chunk.tool_calls or []:
                        name = _tool_call_name(tc)
                        if name and name not in seen_tools:
                            seen_tools.add(name)
                            yield _sse({"type": "tool_call", "name": name})
                elif isinstance(chunk, ToolMessage):
                    yield _sse(
                        {
                            "type": "tool_result",
                            "name": chunk.name,
                            "output": chunk.content,
                        }
                    )
        except Exception as exc:  # noqa: BLE001
            error = f"Agent 调用失败：{exc}"
            yield _sse({"type": "error", "content": error})

        # 3. 落库助手消息
        full_answer = "".join(answer_parts) or error or ""
        assistant_msg = await conversation_crud.add_message(
            db,
            conversation_id=conversation_id,
            obj_in={"role": "assistant", "content": full_answer},
        )
        yield _sse(
            {
                "type": "done",
                "message": MessageOut.model_validate(assistant_msg).model_dump(
                    mode="json"
                ),
            }
        )

    return StreamingResponse(gen(), media_type="text/event-stream")
