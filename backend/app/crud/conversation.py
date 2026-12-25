"""app/crud/conversation.py —— 会话 + 消息 CRUD。

Phase 2b：会话与消息已从共享 MySQL 迁到本地 SQLite（app/services/sqlite_store.py）。
本模块保留原函数名与调用签名，返回 dict（而非 SQLAlchemy ORM 对象），
`db` 参数仅为兼容端点签名而保留（不再用于会话/消息读写）。
"""
from __future__ import annotations

from app.services import sqlite_store


async def list_by_user(db, *, user_id: int, skip: int = 0, limit: int = 1000) -> list[dict]:
    rows = await sqlite_store.list_conversations(user_id)
    return rows[skip : skip + limit]


async def search(db, *, user_id: int, keyword: str) -> list[dict]:
    return await sqlite_store.search_conversations(user_id, keyword)


async def get(db, conversation_id: int) -> dict | None:
    return await sqlite_store.get_conversation(conversation_id)


async def get_with_messages(db, conversation_id: int) -> dict | None:
    conv = await sqlite_store.get_conversation(conversation_id)
    if conv is None:
        return None
    conv["messages"] = await sqlite_store.get_messages(conversation_id)
    return conv


async def get_with_relations(db, conversation_id: int) -> dict | None:
    return await sqlite_store.get_conversation(conversation_id)


async def get_messages(db, conversation_id: int) -> list[dict]:
    return await sqlite_store.get_messages(conversation_id)


async def create(db, *, obj_in: dict) -> dict:
    return await sqlite_store.create_conversation(obj_in)


async def update(db, *, obj: dict, obj_in: dict) -> dict:
    return await sqlite_store.update_conversation(obj["id"], obj_in)


async def delete(db, *, obj: dict) -> None:
    await sqlite_store.delete_conversation(obj["id"])


async def copy(
    db,
    *,
    conversation_id: int,
    workspace_id: int | None = None,
    workspace_name: str | None = None,
) -> dict:
    return await sqlite_store.copy_conversation(conversation_id, workspace_id, workspace_name)


async def add_message(
    db, *, conversation_id: int, obj_in: dict
) -> dict:
    return await sqlite_store.add_message(
        conversation_id,
        role=obj_in["role"],
        content=obj_in["content"],
        reasoning_content=obj_in.get("reasoning_content"),
        message_type=obj_in.get("message_type", "text"),
    )
