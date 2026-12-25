"""app/services/sqlite_store.py —— 应用级 SQLite 持久化（进程生命周期之外的应用状态）。

模型 A 目标：每用户 Pod 的本地 SQLite（/data/app.db）存该用户私有的、需要跨进程重启保留的状态。
当前用途：
  - 编排人机审批草稿（pending_approvals，原 endpoints/orchestration.py 的进程内 _PENDING，重启即丢）
  - 会话 + 消息（conversations / messages，Phase 2b 从共享 MySQL 迁到本地 SQLite）
"""
from __future__ import annotations

import os
import time
from datetime import datetime

import aiosqlite

from app.core.config import settings

_conn: aiosqlite.Connection | None = None

_SCHEMA = """
CREATE TABLE IF NOT EXISTS pending_approvals (
    conversation_id INTEGER PRIMARY KEY,
    content        TEXT NOT NULL,
    created_at     REAL NOT NULL
);

CREATE TABLE IF NOT EXISTS conversations (
    id                 INTEGER PRIMARY KEY AUTOINCREMENT,
    title              TEXT NOT NULL DEFAULT '新对话',
    user_id            INTEGER NOT NULL,
    workspace_id       INTEGER,
    workspace_name     TEXT,
    model              TEXT NOT NULL DEFAULT 'deepseek-v4-flash',
    reasoning_level    TEXT NOT NULL DEFAULT 'medium',
    mode               TEXT NOT NULL DEFAULT 'model',
    agent_id           INTEGER,
    agent_name         TEXT,
    orchestration_id   INTEGER,
    orchestration_name TEXT,
    created_at         REAL NOT NULL,
    updated_at         REAL NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_conversations_user ON conversations(user_id, updated_at);

CREATE TABLE IF NOT EXISTS messages (
    id                INTEGER PRIMARY KEY AUTOINCREMENT,
    conversation_id   INTEGER NOT NULL,
    role              TEXT NOT NULL,
    content           TEXT NOT NULL,
    reasoning_content TEXT,
    message_type      TEXT NOT NULL DEFAULT 'text',
    created_at        REAL NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_messages_conversation ON messages(conversation_id, id);

CREATE TABLE IF NOT EXISTS conversation_memories (
    conversation_id  INTEGER PRIMARY KEY,
    summary          TEXT NOT NULL,
    last_message_id  INTEGER NOT NULL,
    updated_at       REAL NOT NULL
);

CREATE TABLE IF NOT EXISTS llm_cost_log (
    id                 INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id            INTEGER NOT NULL,
    username           TEXT NOT NULL,
    model              TEXT NOT NULL,
    prompt_tokens      INTEGER NOT NULL DEFAULT 0,
    completion_tokens  INTEGER NOT NULL DEFAULT 0,
    cost_yuan          REAL NOT NULL DEFAULT 0,
    created_at         REAL NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_cost_user_time ON llm_cost_log(user_id, created_at);
"""

# 审批草稿过期时间（秒）：超时视为失效并清理（TTL）
PENDING_TTL_SECONDS = 24 * 3600
# 每会话保留最近 N 条消息（超限裁剪，约 100 轮问答），配合 Phase 1 的 LLM 级 trim
MESSAGE_RETENTION_COUNT = 200

_CONV_COLS = (
    "id", "title", "user_id", "workspace_id", "workspace_name", "model",
    "reasoning_level", "mode", "agent_id", "agent_name",
    "orchestration_id", "orchestration_name", "created_at", "updated_at",
)
_MSG_COLS = ("id", "conversation_id", "role", "content", "reasoning_content", "message_type", "created_at")


def _to_dt(ts: float) -> datetime:
    return datetime.fromtimestamp(ts)


def _conv_dict(row) -> dict:
    d = dict(zip(_CONV_COLS, row))
    d["created_at"] = _to_dt(d["created_at"])
    d["updated_at"] = _to_dt(d["updated_at"])
    return d


def _msg_dict(row) -> dict:
    d = dict(zip(_MSG_COLS, row))
    d["created_at"] = _to_dt(d["created_at"])
    return d


async def init() -> None:
    """启动时初始化：建连接 + 建表（幂等）。"""
    global _conn
    if _conn is not None:
        return
    path = os.path.abspath(settings.data_db_path)
    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    _conn = await aiosqlite.connect(path)
    await _conn.execute("PRAGMA journal_mode=WAL")
    await _conn.execute("PRAGMA foreign_keys=ON")
    await _conn.executescript(_SCHEMA)
    await _conn.commit()
    # 存量库迁移：messages.message_type（L1 章节卡片标记；CREATE IF NOT EXISTS 不改旧表）
    cursor = await _conn.execute("PRAGMA table_info(messages)")
    msg_cols = [r[1] for r in await cursor.fetchall()]
    if "message_type" not in msg_cols:
        await _conn.execute(
            "ALTER TABLE messages ADD COLUMN message_type TEXT NOT NULL DEFAULT 'text'"
        )
        await _conn.commit()


async def close() -> None:
    """关闭时释放连接。"""
    global _conn
    if _conn is not None:
        await _conn.close()
    _conn = None


def _get_conn() -> aiosqlite.Connection:
    if _conn is None:
        raise RuntimeError("sqlite_store 未初始化，请先调用 init()")
    return _conn


async def _expire_stale(conn: aiosqlite.Connection) -> None:
    """清理过期审批草稿（TTL）。"""
    cutoff = time.time() - PENDING_TTL_SECONDS
    await conn.execute("DELETE FROM pending_approvals WHERE created_at < ?", (cutoff,))
    await conn.commit()


# ---------- 审批草稿 ----------

async def set_pending(conversation_id: int, content: str) -> None:
    """写入/覆盖一条待审批草稿。"""
    conn = _get_conn()
    await conn.execute(
        "INSERT INTO pending_approvals (conversation_id, content, created_at) VALUES (?, ?, ?) "
        "ON CONFLICT(conversation_id) DO UPDATE SET content=excluded.content, created_at=excluded.created_at",
        (conversation_id, content, time.time()),
    )
    await conn.commit()


async def pop_pending(conversation_id: int) -> str | None:
    """取出并删除待审批草稿；不存在或已过期返回 None。"""
    conn = _get_conn()
    await _expire_stale(conn)
    cursor = await conn.execute(
        "SELECT content FROM pending_approvals WHERE conversation_id = ?", (conversation_id,)
    )
    row = await cursor.fetchone()
    if row is None:
        return None
    await conn.execute("DELETE FROM pending_approvals WHERE conversation_id = ?", (conversation_id,))
    await conn.commit()
    return row[0]


# ---------- 会话 ----------

async def create_conversation(fields: dict) -> dict:
    """新建会话，返回完整 dict（含 id/created_at/updated_at）。"""
    conn = _get_conn()
    now = time.time()
    cursor = await conn.execute(
        """INSERT INTO conversations
           (title, user_id, workspace_id, workspace_name, model, reasoning_level,
            mode, agent_id, agent_name, orchestration_id, orchestration_name,
            created_at, updated_at)
           VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
        (
            fields.get("title") or "新对话",
            fields["user_id"],
            fields.get("workspace_id"),
            fields.get("workspace_name"),
            fields.get("model") or "deepseek-v4-flash",
            fields.get("reasoning_level") or "medium",
            fields.get("mode") or "model",
            fields.get("agent_id"),
            fields.get("agent_name"),
            fields.get("orchestration_id"),
            fields.get("orchestration_name"),
            now,
            now,
        ),
    )
    await conn.commit()
    return await get_conversation(cursor.lastrowid)


async def get_conversation(conversation_id: int) -> dict | None:
    conn = _get_conn()
    cursor = await conn.execute(
        f"SELECT {', '.join(_CONV_COLS)} FROM conversations WHERE id = ?",
        (conversation_id,),
    )
    row = await cursor.fetchone()
    return _conv_dict(row) if row else None


async def list_conversations(user_id: int, limit: int = 1000) -> list[dict]:
    conn = _get_conn()
    cursor = await conn.execute(
        f"SELECT {', '.join(_CONV_COLS)} FROM conversations "
        "WHERE user_id = ? ORDER BY updated_at DESC LIMIT ?",
        (user_id, limit),
    )
    rows = await cursor.fetchall()
    return [_conv_dict(r) for r in rows]


async def search_conversations(user_id: int, keyword: str) -> list[dict]:
    conn = _get_conn()
    pattern = f"%{keyword}%"
    cursor = await conn.execute(
        f"SELECT {', '.join(_CONV_COLS)} FROM conversations "
        "WHERE user_id = ? AND (title LIKE ? OR model LIKE ? OR COALESCE(workspace_name, '') LIKE ?) "
        "ORDER BY updated_at DESC",
        (user_id, pattern, pattern, pattern),
    )
    rows = await cursor.fetchall()
    return [_conv_dict(r) for r in rows]


async def update_conversation(conversation_id: int, fields: dict) -> dict:
    conn = _get_conn()
    allowed = {
        "title", "workspace_id", "workspace_name", "model", "reasoning_level",
        "mode", "agent_id", "agent_name", "orchestration_id", "orchestration_name",
    }
    updates = {k: v for k, v in fields.items() if k in allowed}
    if updates:
        updates["updated_at"] = time.time()
        set_clause = ", ".join(f"{k} = ?" for k in updates)
        await conn.execute(
            f"UPDATE conversations SET {set_clause} WHERE id = ?",
            (*updates.values(), conversation_id),
        )
        await conn.commit()
    return await get_conversation(conversation_id)


async def delete_conversation(conversation_id: int) -> None:
    conn = _get_conn()
    await conn.execute("DELETE FROM messages WHERE conversation_id = ?", (conversation_id,))
    await conn.execute("DELETE FROM conversation_memories WHERE conversation_id = ?", (conversation_id,))
    await conn.execute("DELETE FROM conversations WHERE id = ?", (conversation_id,))
    await conn.commit()


async def copy_conversation(
    conversation_id: int,
    workspace_id: int | None = None,
    workspace_name: str | None = None,
) -> dict:
    """复制会话及其消息；workspace_id 显式传入时同时采用传入的 workspace_name。"""
    conn = _get_conn()
    source = await get_conversation(conversation_id)
    if source is None:
        raise ValueError(f"会话 {conversation_id} 不存在")
    now = time.time()
    new_ws_id = workspace_id if workspace_id is not None else source["workspace_id"]
    new_ws_name = workspace_name if workspace_id is not None else source["workspace_name"]
    cursor = await conn.execute(
        """INSERT INTO conversations
           (title, user_id, workspace_id, workspace_name, model, reasoning_level,
            mode, agent_id, agent_name, orchestration_id, orchestration_name,
            created_at, updated_at)
           VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
        (
            source["title"] + " 副本",
            source["user_id"],
            new_ws_id,
            new_ws_name,
            source["model"],
            source["reasoning_level"],
            source["mode"],
            source["agent_id"],
            source["agent_name"],
            source["orchestration_id"],
            source["orchestration_name"],
            now,
            now,
        ),
    )
    new_id = cursor.lastrowid
    msgs = await get_messages(conversation_id)
    if msgs:
        await conn.executemany(
            "INSERT INTO messages (conversation_id, role, content, reasoning_content, message_type, created_at) "
            "VALUES (?, ?, ?, ?, ?, ?)",
            [
                (new_id, m["role"], m["content"], m["reasoning_content"], m.get("message_type", "text"), time.time())
                for m in msgs
            ],
        )
    await conn.commit()
    return await get_conversation(new_id)


# ---------- 消息 ----------

async def get_messages(conversation_id: int) -> list[dict]:
    conn = _get_conn()
    cursor = await conn.execute(
        f"SELECT {', '.join(_MSG_COLS)} FROM messages "
        "WHERE conversation_id = ? ORDER BY id",
        (conversation_id,),
    )
    rows = await cursor.fetchall()
    return [_msg_dict(r) for r in rows]


async def _prune_messages(conn: aiosqlite.Connection, conversation_id: int) -> None:
    """裁剪超出保留条数的最旧消息（TTL，配合 Phase 1 的 LLM 级 trim）。"""
    await conn.execute(
        """DELETE FROM messages WHERE conversation_id = ? AND id NOT IN (
               SELECT id FROM messages WHERE conversation_id = ? ORDER BY id DESC LIMIT ?
           )""",
        (conversation_id, conversation_id, MESSAGE_RETENTION_COUNT),
    )


async def add_message(
    conversation_id: int,
    role: str,
    content: str,
    reasoning_content: str | None = None,
    message_type: str = "text",
) -> dict:
    """插入一条消息并回写会话 updated_at + 裁剪超限历史。"""
    conn = _get_conn()
    now = time.time()
    cursor = await conn.execute(
        "INSERT INTO messages (conversation_id, role, content, reasoning_content, message_type, created_at) "
        "VALUES (?, ?, ?, ?, ?, ?)",
        (conversation_id, role, content, reasoning_content, message_type, now),
    )
    msg_id = cursor.lastrowid
    await conn.execute(
        "UPDATE conversations SET updated_at = ? WHERE id = ?", (now, conversation_id)
    )
    await _prune_messages(conn, conversation_id)
    await conn.commit()
    return _msg_dict((msg_id, conversation_id, role, content, reasoning_content, message_type, now))


# ---------- 长期记忆（滚动摘要）----------

async def get_memory(conversation_id: int) -> dict | None:
    """读取会话的长期记忆摘要；不存在返回 None。"""
    conn = _get_conn()
    cursor = await conn.execute(
        "SELECT conversation_id, summary, last_message_id, updated_at "
        "FROM conversation_memories WHERE conversation_id = ?",
        (conversation_id,),
    )
    row = await cursor.fetchone()
    if row is None:
        return None
    return {
        "conversation_id": row[0],
        "summary": row[1],
        "last_message_id": row[2],
        "updated_at": _to_dt(row[3]),
    }


async def upsert_memory(conversation_id: int, summary: str, last_message_id: int) -> dict:
    """写入/覆盖会话的长期记忆摘要。"""
    conn = _get_conn()
    now = time.time()
    await conn.execute(
        "INSERT INTO conversation_memories (conversation_id, summary, last_message_id, updated_at) "
        "VALUES (?, ?, ?, ?) "
        "ON CONFLICT(conversation_id) DO UPDATE SET "
        "summary=excluded.summary, last_message_id=excluded.last_message_id, updated_at=excluded.updated_at",
        (conversation_id, summary, last_message_id, now),
    )
    await conn.commit()
    return await get_memory(conversation_id)


async def delete_memory(conversation_id: int) -> None:
    """删除会话的长期记忆（随会话删除）。"""
    conn = _get_conn()
    await conn.execute(
        "DELETE FROM conversation_memories WHERE conversation_id = ?", (conversation_id,)
    )
    await conn.commit()


async def evict_memories(user_id: int, ttl_days: int = 0, max_count: int = 0) -> list[int]:
    """遗忘机制：删除该用户 TTL 过期 / 超容量的记忆，返回被删除的 conversation_id 列表。

    记忆行只存 conversation_id，用户归属经 conversations 表联表得到。
    ttl_days / max_count 传 0 表示禁用对应机制。
    """
    conn = _get_conn()
    cursor = await conn.execute(
        "SELECT m.conversation_id, m.updated_at FROM conversation_memories m "
        "JOIN conversations c ON c.id = m.conversation_id "
        "WHERE c.user_id = ? ORDER BY m.updated_at DESC",
        (user_id,),
    )
    rows = await cursor.fetchall()
    if not rows:
        return []

    stale_ids: list[int] = []
    if ttl_days:
        cutoff = time.time() - ttl_days * 86400
        for cid, ts in rows:
            if ts < cutoff:
                stale_ids.append(cid)
    if max_count and len(rows) > max_count:
        # rows 已按 updated_at DESC 排序，保留前 max_count，删除剩余旧记忆
        for cid, _ in rows[max_count:]:
            if cid not in stale_ids:
                stale_ids.append(cid)

    for cid in stale_ids:
        await conn.execute(
            "DELETE FROM conversation_memories WHERE conversation_id = ?", (cid,)
        )
    if stale_ids:
        await conn.commit()
    return stale_ids


# ---------- 成本账单（LLM 调用成本） ----------

async def record_cost(
    user_id: int,
    username: str,
    model: str,
    prompt_tokens: int,
    completion_tokens: int,
    cost_yuan: float,
) -> None:
    """记录一次 LLM 调用成本。"""
    conn = _get_conn()
    await conn.execute(
        "INSERT INTO llm_cost_log "
        "(user_id, username, model, prompt_tokens, completion_tokens, cost_yuan, created_at) "
        "VALUES (?, ?, ?, ?, ?, ?, ?)",
        (user_id, username, model, prompt_tokens, completion_tokens, cost_yuan, time.time()),
    )
    await conn.commit()


async def cost_summary(user_id: int) -> dict:
    """汇总某用户成本：按模型聚合 + 总计。"""
    conn = _get_conn()
    cursor = await conn.execute(
        "SELECT model, SUM(prompt_tokens), SUM(completion_tokens), SUM(cost_yuan), COUNT(*) "
        "FROM llm_cost_log WHERE user_id = ? GROUP BY model ORDER BY SUM(cost_yuan) DESC",
        (user_id,),
    )
    rows = await cursor.fetchall()
    by_model = [
        {
            "model": r[0],
            "prompt_tokens": int(r[1] or 0),
            "completion_tokens": int(r[2] or 0),
            "cost_yuan": round(float(r[3] or 0), 6),
            "calls": int(r[4] or 0),
        }
        for r in rows
    ]
    cursor = await conn.execute(
        "SELECT SUM(cost_yuan), COUNT(*) FROM llm_cost_log WHERE user_id = ?",
        (user_id,),
    )
    total_row = await cursor.fetchone()
    return {
        "total_cost_yuan": round(float(total_row[0] or 0), 6) if total_row else 0.0,
        "total_calls": int(total_row[1] or 0) if total_row else 0,
        "by_model": by_model,
    }


async def cost_trend(user_id: int, days: int = 14) -> list[dict]:
    """按天聚合某用户成本（最近 days 天），返回 [{date, cost_yuan, calls, prompt_tokens, completion_tokens}]。"""
    conn = _get_conn()
    cutoff = time.time() - days * 86400
    cursor = await conn.execute(
        "SELECT date(created_at, 'unixepoch', 'localtime') AS d, "
        "SUM(cost_yuan), COUNT(*), SUM(prompt_tokens), SUM(completion_tokens) "
        "FROM llm_cost_log WHERE user_id = ? AND created_at >= ? "
        "GROUP BY d ORDER BY d",
        (user_id, cutoff),
    )
    rows = await cursor.fetchall()
    return [
        {
            "date": r[0],
            "cost_yuan": round(float(r[1] or 0), 6),
            "calls": int(r[2] or 0),
            "prompt_tokens": int(r[3] or 0),
            "completion_tokens": int(r[4] or 0),
        }
        for r in rows
    ]
