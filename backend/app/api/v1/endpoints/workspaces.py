from fastapi import APIRouter, Depends, HTTPException, status

from app.api.deps import DbSession, get_current_active_user
from app.crud import workspace as workspace_crud
from app.schemas.workspace import WorkspaceCreate, WorkspaceOut, WorkspaceUpdate

router = APIRouter()


@router.get("", response_model=list[WorkspaceOut])
async def list_workspaces(
    db: DbSession,
    _: None = Depends(get_current_active_user),
) -> list[WorkspaceOut]:
    return await workspace_crud.list_all(db)


@router.post(
    "", response_model=WorkspaceOut, status_code=status.HTTP_201_CREATED
)
async def create_workspace(
    payload: WorkspaceCreate,
    db: DbSession,
    _: None = Depends(get_current_active_user),
) -> WorkspaceOut:
    return await workspace_crud.create(db, obj_in=payload.model_dump())


@router.patch("/{workspace_id}", response_model=WorkspaceOut)
async def update_workspace(
    workspace_id: int,
    payload: WorkspaceUpdate,
    db: DbSession,
    _: None = Depends(get_current_active_user),
) -> WorkspaceOut:
    obj = await workspace_crud.get(db, workspace_id)
    if obj is None:
        raise HTTPException(status_code=404, detail="工作区不存在")
    return await workspace_crud.update(
        db, obj=obj, obj_in=payload.model_dump(exclude_unset=True)
    )


@router.delete("/{workspace_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_workspace(
    workspace_id: int,
    db: DbSession,
    _: None = Depends(get_current_active_user),
) -> None:
    obj = await workspace_crud.get(db, workspace_id)
    if obj is None:
        raise HTTPException(status_code=404, detail="工作区不存在")
    await workspace_crud.delete(db, obj=obj)
