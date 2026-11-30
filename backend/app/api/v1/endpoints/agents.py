from fastapi import APIRouter, Depends, HTTPException, status

from app.api.deps import DbSession, get_current_active_user
from app.crud import agent as agent_crud
from app.schemas.agent import AgentCreate, AgentOut, AgentUpdate

router = APIRouter()


@router.get("", response_model=list[AgentOut])
async def list_agents(
    db: DbSession,
    _: None = Depends(get_current_active_user),
    skip: int = 0,
    limit: int = 100,
) -> list[AgentOut]:
    return list(await agent_crud.list(db, skip=skip, limit=limit))


@router.post(
    "", response_model=AgentOut, status_code=status.HTTP_201_CREATED
)
async def create_agent(
    payload: AgentCreate,
    db: DbSession,
    _: None = Depends(get_current_active_user),
) -> AgentOut:
    return await agent_crud.create(db, obj_in=payload.model_dump())


@router.get("/{agent_id}", response_model=AgentOut)
async def get_agent(
    agent_id: int,
    db: DbSession,
    _: None = Depends(get_current_active_user),
) -> AgentOut:
    obj = await agent_crud.get(db, agent_id)
    if obj is None:
        raise HTTPException(status_code=404, detail="智能体不存在")
    return obj


@router.patch("/{agent_id}", response_model=AgentOut)
async def update_agent(
    agent_id: int,
    payload: AgentUpdate,
    db: DbSession,
    _: None = Depends(get_current_active_user),
) -> AgentOut:
    obj = await agent_crud.get(db, agent_id)
    if obj is None:
        raise HTTPException(status_code=404, detail="智能体不存在")
    return await agent_crud.update(
        db, obj=obj, obj_in=payload.model_dump(exclude_unset=True)
    )


@router.delete("/{agent_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_agent(
    agent_id: int,
    db: DbSession,
    _: None = Depends(get_current_active_user),
) -> None:
    obj = await agent_crud.get(db, agent_id)
    if obj is None:
        raise HTTPException(status_code=404, detail="智能体不存在")
    await agent_crud.delete(db, obj=obj)
