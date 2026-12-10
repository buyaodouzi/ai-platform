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


@router.get("/trend")
async def cost_trend(
    days: int = 14,
    current_user: User = Depends(get_current_active_user),
) -> list[dict]:
    """按天聚合当前用户的成本趋势（最近 days 天）。"""
    return await cost.trend(current_user.id, days)
