"""app/services/model_router.py —— 模型路由：按查询复杂度路由到便宜/强模型。

策略（规则式，零额外 LLM 成本）：
- 短查询（口语、简单问答）→ 便宜模型（如 deepseek-v4-flash）；
- 长查询 / 明显复杂（分析、对比、总结、生成代码等）→ 强模型（如 deepseek-chat）。

fail-open：路由失败、目标模型不可用时回退到调用方传入的原 model，
绝不因路由逻辑把对话搞挂。
"""
from __future__ import annotations

from app.core.config import settings
from app.services import quota

# 判定为「复杂意图」的关键词（命中即走强模型）
_COMPLEX_KEYWORDS = (
    "分析", "对比", "比较", "总结", "归纳", "设计", "实现", "解释", "为什么",
    "方案", "优化", "重构", "代码", "审查", "推导", "详细", "深入", "评估",
    "架构", "原理", "区别", "优缺点", "步骤", "流程",
)


def is_complex(query: str) -> bool:
    """规则判定查询是否复杂：命中关键词或长度超阈值。"""
    q = query.strip()
    if not q:
        return False
    if any(k in q for k in _COMPLEX_KEYWORDS):
        return True
    return len(q) >= settings.model_router_complex_min_len


async def route_model(username: str, model: str, query: str) -> str:
    """返回应使用的模型名；不可用/未启用时回退原 model。

    只在目标模型确实存在于该用户可用模型列表时切换，避免路由到未配置的模型。
    """
    if not settings.model_router_enabled:
        return model
    target = (
        settings.model_router_complex_model if is_complex(query)
        else settings.model_router_simple_model
    )
    if not target or target == model:
        return model
    try:
        available = await quota.list_models(username)
    except Exception:  # noqa: BLE001
        return model
    if available and target in available:
        return target
    return model
