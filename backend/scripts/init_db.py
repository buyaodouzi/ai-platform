"""创建数据表并写入种子数据。

用法（在 backend 目录下）：
    python -m scripts.init_db

说明：会话（conversations）与消息（messages）已迁到本地 SQLite（见
app/services/sqlite_store.py，Phase 2b），不在共享 MySQL 中管理；本脚本只负责
共享控制面数据（用户/工作区/文档/Agent 配置等）。
"""

import asyncio

from sqlalchemy import select

from app.core.database import async_session_factory, engine
from app.core.security import hash_password
from app.models import Base, User, Workspace

DEFAULT_ADMIN = {
    "email": "admin@example.com",
    "username": "admin",
    "password": "admin123",
}

BUILTIN_WORKSPACE = "工作区"


async def init() -> None:
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)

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

        await db.commit()

    await engine.dispose()
    print("数据库初始化完成。默认管理员：admin / admin123")


if __name__ == "__main__":
    asyncio.run(init())
