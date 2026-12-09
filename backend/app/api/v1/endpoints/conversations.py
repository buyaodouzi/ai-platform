import json

from fastapi import APIRouter, Depends, HTTPException, status
from fastapi.responses import StreamingResponse
from sqlalchemy import select

from app.api.deps import DbSession, get_current_active_user
from app.crud import conversation as conversation_crud
from app.models.user import User
from app.models.workspace import Workspace
from app.schemas.conversation import (
    ConversationCreate,
    ConversationDetail,
    ConversationOut,
    ConversationUpdate,
    MessageCreate,
    MessageOut,
)
from app.services import cost, llm, memory, model_router, quota, semantic_cache, tracing, vision

router = APIRouter()


def _sse(obj: dict) -> str:
    return f"data: {json.dumps(obj, ensure_ascii=False)}\n\n"


async def _default_workspace_id(db: DbSession) -> int:
    result = await db.execute(
        select(Workspace).order_by(Workspace.id).limit(1)
    )
    ws = result.scalar_one_or_none()
    if ws is None:
        raise HTTPException(status_code=500, detail="无可用工作区")
    return ws.id


async def _workspace_name(db: DbSession, workspace_id: int | None) -> str | None:
    """工作区名（反范式化进 SQLite，避免跨库 join）。"""
    if workspace_id is None:
        return None
    result = await db.execute(
        select(Workspace).where(Workspace.id == workspace_id)
    )
    ws = result.scalar_one_or_none()
    return ws.name if ws else None


@router.get("", response_model=list[ConversationOut])
async def list_conversations(
    db: DbSession,
    current_user: User = Depends(get_current_active_user),
    search: str | None = None,
) -> list[ConversationOut]:
    if search:
        return await conversation_crud.search(
            db, user_id=current_user.id, keyword=search
        )
    return await conversation_crud.list_by_user(db, user_id=current_user.id)


@router.post(
    "", response_model=ConversationOut, status_code=status.HTTP_201_CREATED
)
async def create_conversation(
    payload: ConversationCreate,
    db: DbSession,
    current_user: User = Depends(get_current_active_user),
) -> ConversationOut:
    workspace_id = payload.workspace_id or await _default_workspace_id(db)
    workspace_name = await _workspace_name(db, workspace_id)
    return await conversation_crud.create(
        db,
        obj_in={
            "user_id": current_user.id,
            "title": payload.title or "新对话",
            "workspace_id": workspace_id,
            "workspace_name": workspace_name,
            "model": payload.model,
            "reasoning_level": payload.reasoning_level,
            "mode": payload.mode,
            "agent_id": payload.agent_id,
            "agent_name": payload.agent_name,
            "orchestration_id": payload.orchestration_id,
            "orchestration_name": payload.orchestration_name,
        },
    )


@router.get("/{conversation_id}", response_model=ConversationDetail)
async def get_conversation(
    conversation_id: int,
    db: DbSession,
    current_user: User = Depends(get_current_active_user),
) -> ConversationDetail:
    obj = await conversation_crud.get_with_messages(db, conversation_id)
    if obj is None or obj["user_id"] != current_user.id:
        raise HTTPException(status_code=404, detail="会话不存在")
    return obj


@router.patch("/{conversation_id}", response_model=ConversationOut)
async def update_conversation(
    conversation_id: int,
    payload: ConversationUpdate,
    db: DbSession,
    current_user: User = Depends(get_current_active_user),
) -> ConversationOut:
    obj = await conversation_crud.get(db, conversation_id)
    if obj is None or obj["user_id"] != current_user.id:
        raise HTTPException(status_code=404, detail="会话不存在")
    obj_in = payload.model_dump(exclude_unset=True)
    if "workspace_id" in obj_in:
        obj_in["workspace_name"] = await _workspace_name(db, obj_in["workspace_id"])
    await conversation_crud.update(db, obj=obj, obj_in=obj_in)
    return await conversation_crud.get_with_relations(db, conversation_id)


@router.post(
    "/{conversation_id}/copy",
    response_model=ConversationOut,
    status_code=status.HTTP_201_CREATED,
)
async def copy_conversation(
    conversation_id: int,
    payload: ConversationUpdate,
    db: DbSession,
    current_user: User = Depends(get_current_active_user),
) -> ConversationOut:
    obj = await conversation_crud.get(db, conversation_id)
    if obj is None or obj["user_id"] != current_user.id:
        raise HTTPException(status_code=404, detail="会话不存在")
    workspace_name = (
        await _workspace_name(db, payload.workspace_id)
        if payload.workspace_id is not None
        else None
    )
    return await conversation_crud.copy(
        db,
        conversation_id=conversation_id,
        workspace_id=payload.workspace_id,
        workspace_name=workspace_name,
    )


@router.post("/{conversation_id}/messages")
async def add_message(
    conversation_id: int,
    payload: MessageCreate,
    db: DbSession,
    current_user: User = Depends(get_current_active_user),
) -> StreamingResponse:
    conv = await conversation_crud.get(db, conversation_id)
    if conv is None or conv["user_id"] != current_user.id:
        raise HTTPException(status_code=404, detail="会话不存在")

    # 多模态：图片先经视觉模型理解成文字，再进入对话（无图/失败时原样返回文本）
    effective_content = await vision.build_user_content(payload.content, payload.image_base64)

    # 存储用户消息
    user_msg = await conversation_crud.add_message(
        db,
        conversation_id=conversation_id,
        obj_in={"role": "user", "content": effective_content},
    )

    # 取完整历史（本地 SQLite）
    messages = await conversation_crud.get_messages(db, conversation_id)
    history = [{"role": m["role"], "content": m["content"]} for m in messages]

    # 埋点：根 span（请求级）
    trace_id = tracing.new_trace_id()
    root = tracing.Span(
        trace_id,
        "chat.model",
        kind="request",
        username=current_user.username,
        user_id=current_user.id,
        conversation_id=conversation_id,
        model=conv["model"],
    )

    async def gen():
        root_status = "ok"
        try:
            # 1. 回传用户消息
            yield _sse(
                {
                    "type": "user",
                    "message": MessageOut(**user_msg).model_dump(mode="json"),
                }
            )
            # 1.5 额度校验
            quota_info = await quota.check(current_user.username)
            if not quota_info.get("allowed", True):
                yield _sse({"type": "error", "content": "额度不足"})
                return
            # 2. 长期记忆：滚动摘要 + 语义召回（作为 system 前置）
            memory_text = await memory.memory_context(
                conversation_id,
                current_user.id,
                current_user.username,
                conv["model"],
                effective_content,
            )
            chat_history = history
            if memory_text:
                chat_history = [{"role": "system", "content": memory_text}] + history

            # 2.5 模型路由：按查询复杂度选模型（便宜/强模型）
            effective_model = await model_router.route_model(
                current_user.username, conv["model"], effective_content
            )

            # 2.6 语义缓存：相似查询命中缓存则直接返回，跳过 LLM 调用
            cached = await semantic_cache.lookup(
                current_user.id, effective_model, effective_content
            )
            if cached is not None:
                assistant_msg = await conversation_crud.add_message(
                    db,
                    conversation_id=conversation_id,
                    obj_in={"role": "assistant", "content": cached},
                )
                yield _sse({"type": "delta", "content": cached})
                yield _sse(
                    {
                        "type": "done",
                        "message": MessageOut(**assistant_msg).model_dump(mode="json"),
                    }
                )
                return

            # 3. 流式：思考过程 + 最终回答
            reasoning_parts: list[str] = []
            answer_parts: list[str] = []
            error: str | None = None
            usage_prompt = 0
            usage_completion = 0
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
                async for kind, text in llm.chat_stream(
                    username=current_user.username,
                    model=effective_model,
                    messages=chat_history,
                    reasoning_level=conv["reasoning_level"],
                ):
                    if kind == "reasoning":
                        reasoning_parts.append(text)
                        yield _sse({"type": "reasoning", "content": text})
                    elif kind == "usage":
                        usage_prompt = text.get("prompt_tokens", 0) or 0
                        usage_completion = text.get("completion_tokens", 0) or 0
                        llm_span.set_tokens(usage_prompt, usage_completion)
                    else:
                        answer_parts.append(text)
                        yield _sse({"type": "delta", "content": text})
            except Exception as exc:  # noqa: BLE001
                error = f"模型调用失败：{exc}"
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
            # 3.5 上报用量 + 成本账单
            if usage_prompt or usage_completion:
                await quota.consume(current_user.username, effective_model, usage_prompt, usage_completion)
                await cost.record(
                    current_user.id,
                    current_user.username,
                    effective_model,
                    usage_prompt,
                    usage_completion,
                )
            # 3.6 语义缓存：回写本次回答（供后续相似查询命中）
            full_answer = "".join(answer_parts) or error or ""
            if not error:
                await semantic_cache.store(
                    current_user.id, effective_model, effective_content, full_answer
                )
            # 4. 存储助手消息并回传
            full_reasoning = "".join(reasoning_parts)
            assistant_msg = await conversation_crud.add_message(
                db,
                conversation_id=conversation_id,
                obj_in={
                    "role": "assistant",
                    "content": full_answer,
                    "reasoning_content": full_reasoning,
                },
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


@router.delete("/{conversation_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_conversation(
    conversation_id: int,
    db: DbSession,
    current_user: User = Depends(get_current_active_user),
) -> None:
    obj = await conversation_crud.get(db, conversation_id)
    if obj is None or obj["user_id"] != current_user.id:
        raise HTTPException(status_code=404, detail="会话不存在")
    await conversation_crud.delete(db, obj=obj)
