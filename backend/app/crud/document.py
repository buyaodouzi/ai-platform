"""文档 CRUD。"""
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.crud.base import CRUDBase
from app.models.document import Document


class CRUDDocument(CRUDBase[Document]):
    async def list_with_uploader(self, db: AsyncSession) -> list[Document]:
        result = await db.execute(
            select(Document)
            .options(selectinload(Document.uploader))
            .order_by(Document.created_at.desc())
        )
        return list(result.scalars().all())

    async def get_with_uploader(
        self, db: AsyncSession, id: int
    ) -> Document | None:
        result = await db.execute(
            select(Document)
            .where(Document.id == id)
            .options(selectinload(Document.uploader))
        )
        return result.scalar_one_or_none()


document = CRUDDocument(Document)
