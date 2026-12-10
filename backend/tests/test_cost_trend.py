"""test_cost_trend.py —— 成本趋势按天聚合（透传 + fail-open）。"""
import asyncio

from app.services import cost, sqlite_store


def test_trend_returns_sqlite_result(monkeypatch):
    async def _trend(user_id, days=14):
        return [{"date": "2026-12-09", "cost_yuan": 0.0013, "calls": 2}]

    monkeypatch.setattr(sqlite_store, "cost_trend", _trend)
    out = asyncio.run(cost.trend(1, 14))
    assert out[0]["date"] == "2026-12-09"
    assert out[0]["calls"] == 2


def test_trend_fail_open(monkeypatch):
    async def _boom(user_id, days=14):
        raise RuntimeError("db down")

    monkeypatch.setattr(sqlite_store, "cost_trend", _boom)
    out = asyncio.run(cost.trend(1, 14))
    assert out == []
