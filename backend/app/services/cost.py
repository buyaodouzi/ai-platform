"""app/services/cost.py —— 成本账单：按 token 单价计算每次 LLM 调用成本并落库汇总。

单价表（元/百万 token）与 agent-knowledge-base 的 model_catalog.py 保持一致。
积分 = 成本 × 100（1 元 = 100 积分），与后台额度体系对齐。

fail-open：任何落库异常都静默跳过，不影响对话主流程。
"""
from __future__ import annotations

from decimal import Decimal

from app.core.config import settings
from app.services import sqlite_store

# 模型单价：元 / 百万 token（input_price, output_price）
PRICE_TABLE: dict[str, tuple[float, float]] = {
    "deepseek-chat": (0.27, 1.10),
    "deepseek-reasoner": (0.55, 2.19),
    "deepseek-v4-pro": (0.50, 2.00),
    "deepseek-v4-flash": (0.10, 0.40),
    "kimi-k3": (3.00, 15.00),
    "moonshot-v1-8k": (12.00, 12.00),
    "moonshot-v1-32k": (24.00, 24.00),
    "qwen-plus": (0.80, 2.00),
    "qwen-turbo": (0.30, 0.60),
    "qwen-max": (2.40, 9.60),
    "qwen3.8-max": (2.00, 8.00),
    "glm-5": (1.00, 4.00),
    "glm-4.6": (0.50, 2.00),
    "glm-4-flash": (0.10, 0.30),
}


def compute_cost_yuan(model: str, prompt_tokens: int, completion_tokens: int) -> float:
    """按模型单价计算成本（元）；未知模型按 0 计。"""
    in_price, out_price = PRICE_TABLE.get(model, (0.0, 0.0))
    cost = (
        Decimal(str(prompt_tokens)) / Decimal(1_000_000) * Decimal(str(in_price))
        + Decimal(str(completion_tokens)) / Decimal(1_000_000) * Decimal(str(out_price))
    )
    return float(cost.quantize(Decimal("0.000001")))


async def record(
    user_id: int,
    username: str,
    model: str,
    prompt_tokens: int,
    completion_tokens: int,
) -> float:
    """记录一次调用成本并返回成本（元）；失败返回 0.0（fail-open）。"""
    if not settings.cost_billing_enabled:
        return 0.0
    cost = compute_cost_yuan(model, prompt_tokens, completion_tokens)
    try:
        await sqlite_store.record_cost(
            user_id, username, model, prompt_tokens, completion_tokens, cost
        )
    except Exception:  # noqa: BLE001
        pass
    return cost


async def summary(user_id: int) -> dict:
    """查询某用户成本汇总。"""
    try:
        return await sqlite_store.cost_summary(user_id)
    except Exception:  # noqa: BLE001
        return {"total_cost_yuan": 0.0, "total_calls": 0, "by_model": []}


async def trend(user_id: int, days: int = 14) -> list[dict]:
    """查询某用户按天聚合的成本趋势（最近 days 天）。"""
    try:
        return await sqlite_store.cost_trend(user_id, days)
    except Exception:  # noqa: BLE001
        return []
