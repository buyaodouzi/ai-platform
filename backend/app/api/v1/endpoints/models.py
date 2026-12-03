"""模型端点：返回当前用户在管理后台配置的模型。"""
from fastapi import APIRouter, Depends

from app.api.deps import get_current_active_user
from app.models.user import User
from app.services import quota

router = APIRouter()


@router.get("", response_model=list[str])
async def list_models(current_user: User = Depends(get_current_active_user)) -> list[str]:
    return await quota.list_models(current_user.username)
