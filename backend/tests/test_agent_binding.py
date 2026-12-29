"""test_agent_binding.py —— 会话智能体绑定：quota.get_agent 从管理后台拉取 Agent 配置。"""
import asyncio
import types

from app.services import quota

AGENT = {
    "id": 3,
    "name": "专业写小说",
    "model": "deepseek-chat",
    "system_prompt": "你是小说家",
    "temperature": 1.1,
    "tool_ids": [],
    "skill_ids": [],
    "mcp_ids": [],
    "kb_ids": [],
    "is_default": False,
    "enabled": 1,
}


class _Resp:
    def __init__(self, status_code, data=None):
        self.status_code = status_code
        self._data = data

    def json(self):
        return self._data


def _install_fake(monkeypatch, status_code, data=None, exc=None):
    captured = {}

    class _Client:
        def __init__(self, *a, **kw):
            captured["init_kw"] = kw

        async def __aenter__(self):
            return self

        async def __aexit__(self, *a, **kw):
            return False

        async def get(self, url, headers=None, **kw):
            captured["url"] = url
            captured["headers"] = headers
            captured["params"] = kw.get("params")
            if exc:
                raise exc
            return _Resp(status_code, data)

    monkeypatch.setattr(quota, "httpx", types.SimpleNamespace(AsyncClient=_Client))
    return captured


def test_get_agent_success(monkeypatch):
    captured = _install_fake(monkeypatch, 200, AGENT)
    assert asyncio.run(quota.get_agent(3)) == AGENT
    assert captured["url"] == "http://host.docker.internal:8001/api/v1/agents/3"
    assert captured["headers"] == {"Authorization": "Bearer kb-internal-9f8e7d6c5b4a"}


def test_get_agent_404_returns_none(monkeypatch):
    _install_fake(monkeypatch, 404)
    assert asyncio.run(quota.get_agent(999)) is None


def test_get_agent_error_returns_none(monkeypatch):
    _install_fake(monkeypatch, 200, exc=RuntimeError("kb down"))
    assert asyncio.run(quota.get_agent(1)) is None


def test_list_agents_passes_username(monkeypatch):
    captured = _install_fake(monkeypatch, 200, [AGENT])
    result = asyncio.run(quota.list_agents("zhangsan"))
    assert result == [AGENT]
    assert captured["url"] == "http://host.docker.internal:8001/api/v1/agents"
    assert captured["params"] == {"username": "zhangsan"}


def test_list_agents_without_username_omits_params(monkeypatch):
    captured = _install_fake(monkeypatch, 200, [AGENT])
    asyncio.run(quota.list_agents())
    assert captured["params"] is None


def test_list_agents_filters_disabled(monkeypatch):
    disabled = dict(AGENT, enabled=0)
    _install_fake(monkeypatch, 200, [AGENT, disabled])
    assert asyncio.run(quota.list_agents("zhangsan")) == [AGENT]
