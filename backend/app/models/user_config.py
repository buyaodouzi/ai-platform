"""用户配置：用户安装/启用的 skill/mcp/插件（持久化）。

skill_id/mcp_id/plugin_id 为逻辑引用，指向管理后台（agent-knowledge-base）对应目录项的 id。
"""
from datetime import datetime

from sqlalchemy import Boolean, DateTime, ForeignKey, Integer, UniqueConstraint, func
from sqlalchemy.dialects.mysql import INTEGER as MySQLInteger
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base


class UserSkill(Base):
    __tablename__ = "user_skills"
    __table_args__ = (UniqueConstraint("user_id", "skill_id", name="uk_user_skill"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(
        MySQLInteger(unsigned=True), ForeignKey("users.id", ondelete="CASCADE"), index=True
    )
    skill_id: Mapped[int] = mapped_column(Integer)  # 逻辑引用管理后台 skill.id
    enabled: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(
        DateTime, server_default=func.now(), onupdate=func.now()
    )


class UserMcp(Base):
    __tablename__ = "user_mcps"
    __table_args__ = (UniqueConstraint("user_id", "mcp_id", name="uk_user_mcp"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(
        MySQLInteger(unsigned=True), ForeignKey("users.id", ondelete="CASCADE"), index=True
    )
    mcp_id: Mapped[int] = mapped_column(Integer)  # 逻辑引用管理后台 mcp.id
    enabled: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(
        DateTime, server_default=func.now(), onupdate=func.now()
    )


class UserPlugin(Base):
    __tablename__ = "user_plugins"
    __table_args__ = (UniqueConstraint("user_id", "plugin_id", name="uk_user_plugin"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(
        MySQLInteger(unsigned=True), ForeignKey("users.id", ondelete="CASCADE"), index=True
    )
    plugin_id: Mapped[int] = mapped_column(Integer)  # 逻辑引用管理后台 plugin.id
    enabled: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(
        DateTime, server_default=func.now(), onupdate=func.now()
    )
