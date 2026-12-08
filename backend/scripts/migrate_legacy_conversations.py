"""scripts/migrate_legacy_conversations.py —— Phase 4 数据迁移（老共享 MySQL → 每用户本地 SQLite）。

背景：Phase 2b 已把新会话写入本地 SQLite（sqlite_store，schema 见 _SCHEMA），并删除了
models/Conversation、models/Message。但老共享 MySQL 的 conversations / messages 表还在
（含历史数据），K8s 每用户 Pod 是全新空 SQLite，不迁移历史会话会消失。

本脚本只读 MySQL，按 user_id 分桶，为每个用户生成一个与 sqlite_store 同 schema 的
SQLite 文件（保留原 id / 时间戳），可直接作为该用户 Pod 的 /data/app.db。

用法（在 backend 环境，能连 MySQL 且 settings 可导入）：
    python -m scripts.migrate_legacy_conversations --output-dir /tmp/migrate [--force]

输出：<output-dir>/user_<id>.db
"""
from __future__ import annotations

import argparse
import asyncio
import os
from collections import defaultdict

import aiosqlite
from sqlalchemy import text

from app.core.database import engine
from app.services.sqlite_store import _SCHEMA  # 复用同一 schema，保证与 app 读写一致


async def migrate(output_dir: str, force: bool) -> None:
    os.makedirs(output_dir, exist_ok=True)

    # 1. 只读 MySQL（UNIX_TIMESTAMP 把 DATETIME 转 epoch 秒，与 sqlite_store 的 time.time() 对齐）
    async with engine.connect() as conn:
        ws_rows = (await conn.execute(text("SELECT id, name FROM workspaces"))).fetchall()
        conv_rows = (await conn.execute(text(
            "SELECT c.id, c.title, c.user_id, c.workspace_id, c.model, c.reasoning_level, "
            "c.mode, c.agent_id, c.agent_name, c.orchestration_id, c.orchestration_name, "
            "UNIX_TIMESTAMP(c.created_at), UNIX_TIMESTAMP(c.updated_at) "
            "FROM conversations c ORDER BY c.id"
        ))).fetchall()
        msg_rows = (await conn.execute(text(
            "SELECT id, conversation_id, role, content, reasoning_content, UNIX_TIMESTAMP(created_at) "
            "FROM messages ORDER BY id"
        ))).fetchall()

    ws_name = {r[0]: r[1] for r in ws_rows}
    convs_by_user: dict[int, list] = defaultdict(list)
    for r in conv_rows:
        convs_by_user[r[2]].append(r)
    msgs_by_conv: dict[int, list] = defaultdict(list)
    for r in msg_rows:
        msgs_by_conv[r[1]].append(r)

    # 2. 每个用户一个 SQLite 文件
    n_users = 0
    for user_id, convs in sorted(convs_by_user.items()):
        path = os.path.join(output_dir, f"user_{user_id}.db")
        if os.path.exists(path):
            if not force:
                print(f"跳过已存在: {path}（用 --force 覆盖）")
                continue
            os.remove(path)
        async with aiosqlite.connect(path) as db:
            await db.executescript(_SCHEMA)
            for r in convs:
                (cid, title, uid, ws_id, model, rl, mode,
                 aid, aname, oid, oname, created, updated) = r
                await db.execute(
                    """INSERT INTO conversations
                       (id, title, user_id, workspace_id, workspace_name, model,
                        reasoning_level, mode, agent_id, agent_name,
                        orchestration_id, orchestration_name, created_at, updated_at)
                       VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                    (cid, title or "新对话", uid, ws_id,
                     ws_name.get(ws_id) if ws_id else None,
                     model or "deepseek-v4-flash", rl or "medium", mode or "model",
                     aid, aname, oid, oname, created, updated),
                )
                for m in msgs_by_conv.get(cid, []):
                    (mid, mcid, role, content, rc, mcreated) = m
                    await db.execute(
                        "INSERT INTO messages "
                        "(id, conversation_id, role, content, reasoning_content, created_at) "
                        "VALUES (?,?,?,?,?,?)",
                        (mid, mcid, role, content, rc, mcreated),
                    )
            await db.commit()
        n_msgs = sum(len(msgs_by_conv.get(r[0], [])) for r in convs)
        print(f"user_{user_id}: {len(convs)} 会话 / {n_msgs} 消息 -> {path}")
        n_users += 1

    print(f"迁移完成: {len(conv_rows)} 会话 / {len(msg_rows)} 消息 / {n_users} 用户 -> {output_dir}")
    await engine.dispose()


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description="老 MySQL 会话/消息 → 每用户 SQLite")
    ap.add_argument("--output-dir", default="/tmp/migrate", help="输出目录（每用户一个 .db）")
    ap.add_argument("--force", action="store_true", help="覆盖已存在的输出文件")
    args = ap.parse_args()
    asyncio.run(migrate(args.output_dir, args.force))
