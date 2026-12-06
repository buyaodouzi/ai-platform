"""创建数据表、执行轻量迁移并写入种子数据。

用法（在 backend 目录下）：
    python -m scripts.init_db
"""

import asyncio

from sqlalchemy import inspect, select, update

from app.core.database import async_session_factory, engine
from app.core.security import hash_password
from app.models import Base, Conversation, Message, User, Workspace

DEFAULT_ADMIN = {
    "email": "admin@example.com",
    "username": "admin",
    "password": "admin123",
}

BUILTIN_WORKSPACE = "工作区"
DEFAULT_MODEL = "deepseek-v4-flash"


def _migrate(sync_conn) -> None:
    """为老库补充缺失的列（幂等）。"""
    insp = inspect(sync_conn)
    if "conversations" not in insp.get_table_names():
        return
    cols = [c["name"] for c in insp.get_columns("conversations")]
    if "workspace_id" not in cols:
        sync_conn.exec_driver_sql(
            "ALTER TABLE conversations ADD COLUMN workspace_id INT NULL"
        )
        sync_conn.exec_driver_sql(
            "ALTER TABLE conversations ADD CONSTRAINT fk_conversations_workspace "
            "FOREIGN KEY (workspace_id) REFERENCES workspaces (id) ON DELETE CASCADE"
        )
    if "model" not in cols:
        sync_conn.exec_driver_sql(
            "ALTER TABLE conversations ADD COLUMN model VARCHAR(128) "
            "NOT NULL DEFAULT 'deepseek-v4-flash'"
        )
    if "reasoning_level" not in cols:
        sync_conn.exec_driver_sql(
            "ALTER TABLE conversations ADD COLUMN reasoning_level VARCHAR(32) "
            "NOT NULL DEFAULT 'medium'"
        )
    if "mode" not in cols:
        sync_conn.exec_driver_sql(
            "ALTER TABLE conversations ADD COLUMN mode VARCHAR(16) "
            "NOT NULL DEFAULT 'model'"
        )
    if "agent_id" not in cols:
        sync_conn.exec_driver_sql(
            "ALTER TABLE conversations ADD COLUMN agent_id INT NULL"
        )
    if "agent_name" not in cols:
        sync_conn.exec_driver_sql(
            "ALTER TABLE conversations ADD COLUMN agent_name VARCHAR(128) NULL"
        )
    if "orchestration_id" not in cols:
        sync_conn.exec_driver_sql(
            "ALTER TABLE conversations ADD COLUMN orchestration_id INT NULL"
        )
    if "orchestration_name" not in cols:
        sync_conn.exec_driver_sql(
            "ALTER TABLE conversations ADD COLUMN orchestration_name VARCHAR(128) NULL"
        )
    # agent_id 指向管理后台 agent（跨服务），不应有本地外键；移除历史遗留外键
    try:
        sync_conn.exec_driver_sql(
            "ALTER TABLE conversations DROP FOREIGN KEY fk_conversations_agent"
        )
    except Exception:
        pass
    # messages 表：思考过程列
    if "messages" in insp.get_table_names():
        msg_cols = [c["name"] for c in insp.get_columns("messages")]
        if "reasoning_content" not in msg_cols:
            sync_conn.exec_driver_sql(
                "ALTER TABLE messages ADD COLUMN reasoning_content TEXT NULL"
            )


async def init() -> None:
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
        await conn.run_sync(_migrate)

    async with async_session_factory() as db:
        # 管理员
        result = await db.execute(
            select(User).where(User.username == DEFAULT_ADMIN["username"])
        )
        admin = result.scalar_one_or_none()
        if admin is None:
            admin = User(
                email=DEFAULT_ADMIN["email"],
                username=DEFAULT_ADMIN["username"],
                hashed_password=hash_password(DEFAULT_ADMIN["password"]),
                is_superuser=True,
            )
            db.add(admin)
            await db.flush()

        # 内置工作区
        result = await db.execute(
            select(Workspace).where(Workspace.name == BUILTIN_WORKSPACE)
        )
        workspace = result.scalar_one_or_none()
        if workspace is None:
            workspace = Workspace(name=BUILTIN_WORKSPACE)
            db.add(workspace)
            await db.flush()

        # 回填老会话到内置工作区
        await db.execute(
            update(Conversation)
            .where(Conversation.workspace_id.is_(None))
            .values(workspace_id=workspace.id)
        )

        # 内置会话：工作区里为管理员建一个默认会话
        result = await db.execute(
            select(Conversation).where(
                Conversation.user_id == admin.id,
                Conversation.workspace_id == workspace.id,
            )
        )
        if result.scalars().first() is None:
            conv = Conversation(
                title="默认会话",
                user_id=admin.id,
                workspace_id=workspace.id,
                model=DEFAULT_MODEL,
                reasoning_level="medium",
            )
            db.add(conv)
            await db.flush()
            db.add(
                Message(
                    conversation_id=conv.id,
                    role="assistant",
                    content="你好，我是 AI 助手，有什么可以帮你？",
                )
            )

        # 修正历史会话里的旧模型名 → 与管理后台模型名一致
        await db.execute(
            update(Conversation)
            .where(Conversation.model.in_(["deepseek-flash", "deepseek-v4.1-flash"]))
            .values(model="deepseek-v4-flash")
        )
        await db.execute(
            update(Conversation)
            .where(Conversation.model == "deepseek-v4.1-pro")
            .values(model="deepseek-v4-pro")
        )

        await db.commit()

    await engine.dispose()
    print("数据库初始化完成。默认管理员：admin / admin123")


if __name__ == "__main__":
    asyncio.run(init())
