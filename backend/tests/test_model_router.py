"""model_router.py 单测：复杂度判定 + 模型路由 fail-open。"""
import asyncio

from app.services import model_router, quota


def test_is_complex_empty():
    assert model_router.is_complex("") is False
    assert model_router.is_complex("   ") is False


def test_is_complex_keyword():
    assert model_router.is_complex("请分析一下这个问题") is True


def test_is_complex_length(monkeypatch):
    monkeypatch.setattr(model_router.settings, "model_router_complex_min_len", 10)
    assert model_router.is_complex("一二三四五六七八九十") is True  # 10 字命中阈值
    assert model_router.is_complex("短句") is False


def test_route_disabled(monkeypatch):
    monkeypatch.setattr(model_router.settings, "model_router_enabled", False)
    assert asyncio.run(model_router.route_model("u", "orig", "随便什么查询")) == "orig"


def test_route_complex_available(monkeypatch):
    monkeypatch.setattr(model_router.settings, "model_router_enabled", True)
    monkeypatch.setattr(model_router.settings, "model_router_complex_model", "deepseek-chat")
    monkeypatch.setattr(model_router.settings, "model_router_simple_model", "deepseek-v4-flash")

    async def fake_list_models(username):
        return ["deepseek-chat", "deepseek-v4-flash"]

    monkeypatch.setattr(quota, "list_models", fake_list_models)
    # "分析" 命中复杂关键词 → 路由到 deepseek-chat
    assert asyncio.run(model_router.route_model("u", "deepseek-v4-flash", "请分析一下")) == "deepseek-chat"


def test_route_simple_available(monkeypatch):
    monkeypatch.setattr(model_router.settings, "model_router_enabled", True)
    monkeypatch.setattr(model_router.settings, "model_router_complex_model", "deepseek-chat")
    monkeypatch.setattr(model_router.settings, "model_router_simple_model", "deepseek-v4-flash")

    async def fake_list_models(username):
        return ["deepseek-chat", "deepseek-v4-flash"]

    monkeypatch.setattr(quota, "list_models", fake_list_models)
    # 短查询无关键词 → 路由到 deepseek-v4-flash
    assert asyncio.run(model_router.route_model("u", "deepseek-chat", "你好")) == "deepseek-v4-flash"


def test_route_target_unavailable_fallback(monkeypatch):
    monkeypatch.setattr(model_router.settings, "model_router_enabled", True)
    monkeypatch.setattr(model_router.settings, "model_router_complex_model", "deepseek-chat")
    monkeypatch.setattr(model_router.settings, "model_router_simple_model", "deepseek-v4-flash")

    async def fake_list_models(username):
        return ["deepseek-chat"]  # flash 不在可用列表

    monkeypatch.setattr(quota, "list_models", fake_list_models)
    # 目标 flash 不可用 → 回退原 model
    assert asyncio.run(model_router.route_model("u", "deepseek-chat", "你好")) == "deepseek-chat"


def test_route_list_fails_fail_open(monkeypatch):
    monkeypatch.setattr(model_router.settings, "model_router_enabled", True)

    async def fake_list_models(username):
        raise RuntimeError("kb down")

    monkeypatch.setattr(quota, "list_models", fake_list_models)
    assert asyncio.run(model_router.route_model("u", "orig", "请分析一下")) == "orig"
