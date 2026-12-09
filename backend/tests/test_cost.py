"""cost.py 单测：成本计算、未知模型、record fail-open。"""
import asyncio

import pytest

from app.services import cost


def test_compute_known_model():
    # deepseek-chat: 0.27 元/百万 in + 1.10 元/百万 out = 1.37
    assert cost.compute_cost_yuan("deepseek-chat", 1_000_000, 1_000_000) == pytest.approx(1.37)


def test_compute_zero_tokens():
    assert cost.compute_cost_yuan("deepseek-chat", 0, 0) == 0.0


def test_compute_unknown_model():
    assert cost.compute_cost_yuan("not-a-real-model", 1000, 1000) == 0.0


def test_compute_rounding():
    # 1000 个 input token × 0.27 / 1e6 = 0.00027 元
    assert cost.compute_cost_yuan("deepseek-chat", 1000, 0) == pytest.approx(0.00027)


def test_record_disabled_fail_open(monkeypatch):
    monkeypatch.setattr(cost.settings, "cost_billing_enabled", False)
    assert asyncio.run(cost.record(1, "u", "m", 10, 10)) == 0.0


def test_record_enabled(monkeypatch):
    monkeypatch.setattr(cost.settings, "cost_billing_enabled", True)

    calls: list[tuple] = []

    async def fake_record_cost(user_id, username, model, prompt_tokens, completion_tokens, c):
        calls.append((user_id, username, model, prompt_tokens, completion_tokens, c))

    monkeypatch.setattr(cost.sqlite_store, "record_cost", fake_record_cost)
    result = asyncio.run(cost.record(7, "admin", "deepseek-chat", 1_000_000, 1_000_000))
    assert result == pytest.approx(1.37)
    assert len(calls) == 1
    assert calls[0][:5] == (7, "admin", "deepseek-chat", 1_000_000, 1_000_000)


def test_record_db_error_fail_open(monkeypatch):
    monkeypatch.setattr(cost.settings, "cost_billing_enabled", True)

    async def fake_record_cost(*args, **kwargs):
        raise RuntimeError("db down")

    monkeypatch.setattr(cost.sqlite_store, "record_cost", fake_record_cost)
    # 落库失败也返回成本，不抛异常
    assert asyncio.run(cost.record(1, "u", "deepseek-chat", 1000, 0)) == pytest.approx(0.00027)
