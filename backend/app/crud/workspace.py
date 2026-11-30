from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.crud.base import CRUDBase
from app.models.workspace import Workspace


class CRUDWorkspace(CRUDBase[Workspace]):
    async def list_all(self, db: AsyncSession) -> list[Workspace]:
        result = await db.execute(select(Workspace).order_by(Workspace.id))
        return list(result.scalars().all())


workspace = CRUDWorkspace(Workspace)
