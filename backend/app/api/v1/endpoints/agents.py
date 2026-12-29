"""app/api/v1/endpoints/agents.py —— 智能体列表（转发管理后台已启用 agent）。"""
from fastapi import APIRouter, Depends

from app.api.deps import get_current_active_user
from app.models.user import User
from app.services import quota

router = APIRouter()


@router.get("")
async def list_agents(current_user: User = Depends(get_current_active_user)) -> list[dict]:
    return await quota.list_agents(current_user.username)
