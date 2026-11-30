from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.crud.base import CRUDBase
from app.models.conversation import Conversation
from app.models.message import Message
from app.models.workspace import Workspace


class CRUDConversation(CRUDBase[Conversation]):
    async def list_by_user(
        self,
        db: AsyncSession,
        *,
        user_id: int,
        skip: int = 0,
        limit: int = 1000,
    ) -> list[Conversation]:
        result = await db.execute(
            select(Conversation)
            .where(Conversation.user_id == user_id)
            .options(selectinload(Conversation.workspace))
            .order_by(Conversation.updated_at.desc())
            .offset(skip)
            .limit(limit)
        )
        return list(result.scalars().all())

    async def search(
        self,
        db: AsyncSession,
        *,
        user_id: int,
        keyword: str,
    ) -> list[Conversation]:
        pattern = f"%{keyword}%"
        result = await db.execute(
            select(Conversation)
            .where(Conversation.user_id == user_id)
            .where(
                or_(
                    Conversation.title.like(pattern),
                    Conversation.model.like(pattern),
                    Conversation.workspace.has(Workspace.name.like(pattern)),
                )
            )
            .options(selectinload(Conversation.workspace))
            .order_by(Conversation.updated_at.desc())
        )
        return list(result.scalars().all())

    async def get_with_messages(
        self, db: AsyncSession, conversation_id: int
    ) -> Conversation | None:
        result = await db.execute(
            select(Conversation)
            .where(Conversation.id == conversation_id)
            .options(
                selectinload(Conversation.messages),
                selectinload(Conversation.workspace),
            )
        )
        return result.scalar_one_or_none()

    async def get_with_relations(
        self, db: AsyncSession, conversation_id: int
    ) -> Conversation | None:
        result = await db.execute(
            select(Conversation)
            .where(Conversation.id == conversation_id)
            .options(selectinload(Conversation.workspace))
        )
        return result.scalar_one_or_none()

    async def copy(
        self,
        db: AsyncSession,
        *,
        conversation_id: int,
        workspace_id: int | None = None,
    ) -> Conversation:
        result = await db.execute(
            select(Conversation)
            .where(Conversation.id == conversation_id)
            .options(selectinload(Conversation.messages))
        )
        source = result.scalar_one()

        new_conv = Conversation(
            title=source.title + " 副本",
            user_id=source.user_id,
            workspace_id=(
                workspace_id if workspace_id is not None else source.workspace_id
            ),
            model=source.model,
        )
        db.add(new_conv)
        await db.flush()
        for msg in source.messages:
            db.add(
                Message(
                    conversation_id=new_conv.id,
                    role=msg.role,
                    content=msg.content,
                )
            )
        await db.commit()

        result = await db.execute(
            select(Conversation)
            .where(Conversation.id == new_conv.id)
            .options(selectinload(Conversation.workspace))
        )
        return result.scalar_one()

    async def add_message(
        self,
        db: AsyncSession,
        *,
        conversation_id: int,
        obj_in: dict,
    ) -> Message:
        message = Message(conversation_id=conversation_id, **obj_in)
        db.add(message)
        await db.commit()
        await db.refresh(message)
        return message


conversation = CRUDConversation(Conversation)
