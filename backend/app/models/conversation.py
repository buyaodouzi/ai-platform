from datetime import datetime
from typing import Optional

from sqlalchemy import DateTime, ForeignKey, String, func
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base

DEFAULT_MODEL = "deepseek-v4-flash"


class Conversation(Base):
    __tablename__ = "conversations"

    id: Mapped[int] = mapped_column(primary_key=True)
    title: Mapped[str] = mapped_column(String(255), default="新对话")
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    workspace_id: Mapped[int | None] = mapped_column(
        ForeignKey("workspaces.id", ondelete="CASCADE"), index=True
    )
    model: Mapped[str] = mapped_column(String(128), default=DEFAULT_MODEL)
    reasoning_level: Mapped[str] = mapped_column(String(32), default="medium")
    mode: Mapped[str] = mapped_column(String(16), default="model", comment="模式：model模型 / agent智能体 / orchestration编排")
    agent_id: Mapped[int | None] = mapped_column(nullable=True, comment="智能体 id（mode=agent 时）")
    agent_name: Mapped[str | None] = mapped_column(String(128), nullable=True, comment="智能体名称（静态显示）")
    orchestration_id: Mapped[int | None] = mapped_column(nullable=True, comment="编排 id（mode=orchestration 时）")
    orchestration_name: Mapped[str | None] = mapped_column(String(128), nullable=True, comment="编排名称（静态显示）")
    created_at: Mapped[datetime] = mapped_column(
        DateTime, server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime, server_default=func.now(), onupdate=func.now()
    )

    user: Mapped["User"] = relationship(back_populates="conversations")
    workspace: Mapped[Optional["Workspace"]] = relationship(
        back_populates="conversations"
    )
    messages: Mapped[list["Message"]] = relationship(
        back_populates="conversation",
        passive_deletes=True,
        order_by="Message.created_at",
    )

    @property
    def workspace_name(self) -> str | None:
        return self.workspace.name if self.workspace else None
