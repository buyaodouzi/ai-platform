"""成本账单端点：返回当前用户的 LLM 调用成本汇总。"""
from fastapi import APIRouter, Depends

from app.api.deps import get_current_active_user
from app.models.user import User
from app.services import cost

router = APIRouter()


@router.get("/summary")
async def cost_summary(current_user: User = Depends(get_current_active_user)) -> dict:
    """按模型汇总当前用户的调用成本 + 总计。"""
    return await cost.summary(current_user.id)
