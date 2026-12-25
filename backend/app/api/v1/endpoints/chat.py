"""Agent 模式聊天端点：带工具调用的 LangGraph 推理（流式 SSE）。

与现有 /conversations/{id}/messages（纯对话）的区别：
本端点走 LangGraph，LLM 可调用注册的工具（如 calculator）。

SSE 事件类型：user / tool_call / tool_result / delta / done / error
"""
from __future__ import annotations

import json

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import StreamingResponse
from langchain_core.messages import AIMessageChunk, SystemMessage, ToolMessage
from pydantic import BaseModel
from sqlalchemy import select

from app.api.deps import DbSession, get_current_active_user
from app.crud import conversation as conversation_crud
from app.models.user import User
from app.models.user_config import UserMcp, UserSkill
from app.schemas.conversation import MessageOut
from app.services import cost, memory, model_router, quota, tracing, vision
from app.services.harness import agent as harness_agent

router = APIRouter()


class ChatRequest(BaseModel):
    content: str
    # 可选：base64 图片（data URL 或原始 base64），视觉模型理解后注入对话上下文
    image_base64: str | None = None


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
    if conv is None or conv["user_id"] != current_user.id:
        raise HTTPException(status_code=404, detail="会话不存在")

    # 智能体模式：从管理后台拉取绑定的 Agent 配置（system_prompt/温度/模型/工具/知识库）
    bound_agent = None
    if conv.get("mode") == "agent" and conv.get("agent_id"):
        bound_agent = await quota.get_agent(conv["agent_id"])

    # 多模态：图片先经视觉模型理解成文字，再进入对话（无图/失败时原样返回文本）
    effective_content = await vision.build_user_content(payload.content, payload.image_base64)

    # 1. 落库用户消息
    user_msg = await conversation_crud.add_message(
        db,
        conversation_id=conversation_id,
        obj_in={"role": "user", "content": effective_content},
    )

    # 2. 取完整历史并转 LangChain 消息（历史唯一来源是本地 SQLite）
    messages = await conversation_crud.get_messages(db, conversation_id)
    history = [
        {"role": m["role"], "content": m["content"], "id": f"msg-{m['id']}"}
        for m in messages
    ]
    lc_messages = harness_agent.to_langchain_messages(history)

    # 工具范围：智能体模式用 Agent 绑定的 skill/mcp/tool/kb；否则用当前用户已启用的
    if bound_agent is not None:
        enabled_skill_ids = frozenset(bound_agent.get("skill_ids") or [])
        enabled_mcp_ids = frozenset(bound_agent.get("mcp_ids") or [])
        tool_ids = frozenset(bound_agent.get("tool_ids") or [])
        kb_ids = frozenset(bound_agent.get("kb_ids") or [])
    else:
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
        tool_ids = None
        kb_ids = None

    # 埋点：根 span（请求级）
    trace_id = tracing.new_trace_id()
    root = tracing.Span(
        trace_id,
        "chat.agent",
        kind="request",
        username=current_user.username,
        user_id=current_user.id,
        conversation_id=conversation_id,
        model=conv["model"],
    )

    async def gen():
        root_status = "ok"
        try:
            yield _sse(
                {
                    "type": "user",
                    "message": MessageOut(**user_msg).model_dump(mode="json"),
                }
            )

            # 额度校验
            quota_info = await quota.check(current_user.username)
            if not quota_info.get("allowed", True):
                yield _sse({"type": "error", "content": "额度不足"})
                return

            # system 前缀：智能体模式先放 Agent 系统提示，再放长期记忆
            system_prefix: list = []
            if bound_agent is not None and bound_agent.get("system_prompt"):
                system_prefix.append(SystemMessage(content=bound_agent["system_prompt"]))
            memory_text = await memory.memory_context(
                conversation_id,
                current_user.id,
                current_user.username,
                conv["model"],
                effective_content,
            )
            if memory_text:
                system_prefix.append(SystemMessage(content=memory_text))
            final_lc = system_prefix + lc_messages

            # 模型：智能体模式用 Agent 绑定模型（跳过路由）；否则按查询复杂度路由
            if bound_agent is not None and bound_agent.get("model"):
                effective_model = bound_agent["model"]
            else:
                effective_model = await model_router.route_model(
                    current_user.username, conv["model"], effective_content
                )

            answer_parts: list[str] = []
            error: str | None = None
            seen_tools: set[str] = set()
            total_prompt = 0
            total_completion = 0
            model_config = await quota.resolve_model(current_user.username, effective_model) or {}
            if bound_agent is not None and bound_agent.get("temperature") is not None:
                model_config["temperature"] = bound_agent["temperature"]
            # 专业写小说主编：注入小说 HTTP 工具（归属校验按当前用户 username）
            novel_agent = bool(
                bound_agent is not None and (bound_agent.get("name") or "") == "专业写小说"
            )

            # 埋点：llm span（覆盖整段 Agent 推理循环）
            llm_span = tracing.Span(
                trace_id,
                "llm.call",
                kind="llm",
                parent_span_id=root.span_id,
                username=current_user.username,
                user_id=current_user.id,
                conversation_id=conversation_id,
                model=effective_model,
            )
            try:
                async for chunk, _meta in harness_agent.stream(
                    final_lc,
                    model_config,
                    enabled_skill_ids,
                    enabled_mcp_ids,
                    tool_ids=tool_ids,
                    kb_ids=kb_ids,
                    thread_id=str(conversation_id),
                    username=current_user.username,
                    novel_agent=novel_agent,
                ):
                    if isinstance(chunk, AIMessageChunk):
                        if chunk.content:
                            answer_parts.append(chunk.content)
                            yield _sse({"type": "delta", "content": chunk.content})
                        for tc in chunk.tool_calls or []:
                            name = _tool_call_name(tc)
                            if name and name not in seen_tools:
                                seen_tools.add(name)
                                yield _sse({"type": "tool_call", "name": name})
                        usage = getattr(chunk, "usage_metadata", None)
                        if usage:
                            total_prompt += usage.get("input_tokens", 0) or 0
                            total_completion += usage.get("output_tokens", 0) or 0
                            llm_span.set_tokens(total_prompt, total_completion)
                    elif isinstance(chunk, ToolMessage):
                        # 埋点：工具 span（一次工具调用结果；耗时在端点层不可测，记为 0）
                        tool_span = tracing.Span(
                            trace_id,
                            f"tool.{chunk.name}",
                            kind="tool",
                            parent_span_id=llm_span.span_id,
                            username=current_user.username,
                            user_id=current_user.id,
                            conversation_id=conversation_id,
                            model=conv["model"],
                        )
                        tool_span.set_attributes({"output": (chunk.content or "")[:500]})
                        tool_span.finish("ok")
                        yield _sse(
                            {
                                "type": "tool_result",
                                "name": chunk.name,
                                "output": chunk.content,
                            }
                        )
            except Exception as exc:  # noqa: BLE001
                error = f"Agent 调用失败：{exc}"
                llm_span.finish("error")
                root_status = "error"
                tracing.record_log(
                    error,
                    trace_id=trace_id,
                    level="error",
                    attributes={"conversation_id": conversation_id, "model": effective_model},
                )
                yield _sse({"type": "error", "content": error})
            else:
                llm_span.finish("ok")

            # 上报用量 + 成本账单
            if total_prompt or total_completion:
                await quota.consume(current_user.username, effective_model, total_prompt, total_completion)
                await cost.record(
                    current_user.id,
                    current_user.username,
                    effective_model,
                    total_prompt,
                    total_completion,
                )

            # 3. 落库助手消息（小说 Agent 产出章节正文 → message_type=novel_chapter，前端渲染章节卡片）
            full_answer = "".join(answer_parts) or error or ""
            message_type = "text"
            if novel_agent and len(full_answer) >= 300 and any(
                name.startswith("novel_run_stage") for name in seen_tools
            ):
                message_type = "novel_chapter"
            assistant_msg = await conversation_crud.add_message(
                db,
                conversation_id=conversation_id,
                obj_in={"role": "assistant", "content": full_answer, "message_type": message_type},
            )
            yield _sse(
                {
                    "type": "done",
                    "message": MessageOut(**assistant_msg).model_dump(mode="json"),
                }
            )
        finally:
            root.finish(root_status)

    return StreamingResponse(gen(), media_type="text/event-stream")
