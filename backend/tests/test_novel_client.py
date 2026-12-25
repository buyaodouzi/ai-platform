"""test_novel_client.py —— 小说 HTTP 客户端 + 工具壳 + 用户侧端点注册。"""
import inspect
import sys
from pathlib import Path

import httpx
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from app.services import novel_client
from app.services.harness.novel_tools import _build_novel_tools
from app.api.v1.endpoints import novels as novels_api


# ---------- 假 httpx 客户端 ----------

class _FakeResp:
    def __init__(self, status_code=200, payload=None):
        self.status_code = status_code
        self._payload = payload

    def json(self):
        return self._payload


class _FakeClient:
    """记录调用参数并返回预设响应的假 AsyncClient。"""

    def __init__(self, resp=None, exc=None):
        self._resp = resp
        self._exc = exc
        self.calls: list[dict] = []

    async def __aenter__(self):
        return self

    async def __aexit__(self, *args):
        return False

    async def request(self, method, url, **kwargs):
        self.calls.append({"method": method, "url": url, **kwargs})
        if self._exc is not None:
            raise self._exc
        return self._resp

    def stream(self, method, url, **kwargs):
        self.calls.append({"method": method, "url": url, **kwargs})
        return _FakeStreamCtx(self._resp, self._exc)


class _FakeStreamCtx:
    def __init__(self, resp=None, exc=None):
        self._resp = resp
        self._exc = exc

    async def __aenter__(self):
        if self._exc is not None:
            raise self._exc
        return self

    async def __aexit__(self, *args):
        return False

    @property
    def status_code(self):
        return getattr(self._resp, "status_code", 200)

    def aiter_lines(self):
        return self._resp.aiter_lines()


def _fake_client(monkeypatch, resp=None, exc=None):
    client = _FakeClient(resp=resp, exc=exc)
    monkeypatch.setattr(novel_client.httpx, "AsyncClient", lambda *a, **k: client)
    return client


def _run(coro):
    import asyncio

    return asyncio.run(coro)


# ---------- 客户端 ----------

def test_create_project_passes_platform_user_and_service_key(monkeypatch):
    client = _fake_client(monkeypatch, _FakeResp(201, {"id": 1}))
    result = _run(novel_client.create_project("alice", "测试书", genre="玄幻", theme="复仇"))
    assert result == {"id": 1}
    call = client.calls[0]
    assert call["method"] == "POST"
    assert call["url"] == f"{novel_client.AGENT_KB_BASE}/novels"
    assert call["params"]["platform_user"] == "alice"
    assert call["headers"]["Authorization"].startswith("Bearer ")
    assert call["json"]["name"] == "测试书"


def test_create_project_network_failure_returns_none(monkeypatch):
    _fake_client(monkeypatch, exc=httpx.ConnectError("boom"))
    assert _run(novel_client.create_project("alice", "x")) is None


def test_list_projects_fail_open_returns_empty(monkeypatch):
    _fake_client(monkeypatch, _FakeResp(500, None))
    assert _run(novel_client.list_projects("alice")) == []


def test_get_memory_passes_dict_through(monkeypatch):
    payload = {"project": {"id": 3}, "facts": [{"fact_key": "一句话梗概"}], "characters": []}
    client = _fake_client(monkeypatch, _FakeResp(200, payload))
    assert _run(novel_client.get_memory("bob", 3)) == payload
    assert client.calls[0]["url"].endswith("/novels/3/memory")


def test_get_memory_fail_open_returns_empty_dict(monkeypatch):
    _fake_client(monkeypatch, _FakeResp(500, [1, 2]))
    assert _run(novel_client.get_memory("alice", 3)) == {}


def test_run_stage_path_and_body(monkeypatch):
    client = _fake_client(monkeypatch, _FakeResp(200, {"ok": True, "stage": "构思"}))
    result = _run(novel_client.run_stage("bob", 3, "构思", "写快一点"))
    assert result == {"ok": True, "stage": "构思"}
    call = client.calls[0]
    assert call["url"].endswith("/novels/3/stages/构思/run")
    assert call["params"]["platform_user"] == "bob"
    assert call["json"] == {"instruction": "写快一点"}


def test_advance_and_reject_paths(monkeypatch):
    client = _fake_client(monkeypatch, _FakeResp(200, {"ok": True}))
    assert _run(novel_client.advance("alice", 3)) == {"ok": True}
    assert _run(novel_client.reject("alice", 3, "角色崩了")) == {"ok": True}
    urls = [c["url"] for c in client.calls]
    assert any(u.endswith("/novels/3/advance") for u in urls)
    assert any(u.endswith("/novels/3/reject") for u in urls)


def test_run_draft_stream_yields_events(monkeypatch):
    class _LinesResp:
        status_code = 200

        async def aiter_lines(self):
            for line in ["data: {\"type\":\"delta\",\"content\":\"你好\"}",
                         "data: {\"type\":\"stage_done\"}",
                         "garbage-line",
                         "data: not-json"]:
                yield line

    _fake_client(monkeypatch, _LinesResp())

    async def _collect():
        return [e async for e in novel_client.run_draft_stream("alice", 3)]

    events = _run(_collect())
    assert events == [
        {"type": "delta", "content": "你好"},
        {"type": "stage_done"},
    ]


def test_run_draft_stream_network_failure_yields_error(monkeypatch):
    _fake_client(monkeypatch, exc=httpx.ReadTimeout("slow"))

    async def _collect():
        return [e async for e in novel_client.run_draft_stream("alice", 3)]

    events = _run(_collect())
    assert len(events) == 1
    assert events[0]["type"] == "error"


# ---------- 工具壳 ----------

def test_build_novel_tools_names():
    tools = _build_novel_tools("alice")
    names = {t.name for t in tools}
    assert names == {
        "novel_status",
        "novel_create",
        "novel_memory",
        "novel_run_stage",
        "novel_advance",
        "novel_reject",
        "novel_chapters",
        "novel_clues",
        "novel_storyline",
    }


# ---------- M2 三视图客户端 ----------

def test_get_clues_get_beliefs_get_branches_paths(monkeypatch):
    client = _fake_client(
        monkeypatch,
        _FakeResp(200, {"open": [], "recycled": [], "open_count": 0}),
    )
    assert _run(novel_client.get_clues("bob", 3)) == {"open": [], "recycled": [], "open_count": 0}
    urls = [c["url"] for c in client.calls]
    assert urls[0].endswith("/novels/3/clues")
    _fake_client(monkeypatch, _FakeResp(200, {"topics": [], "total": 0}))
    assert _run(novel_client.get_beliefs("bob", 3)) == {"topics": [], "total": 0}
    _fake_client(monkeypatch, _FakeResp(200, [{"id": 1}]))
    assert _run(novel_client.get_branches("bob", 3)) == [{"id": 1}]


def test_m2_getters_fail_open(monkeypatch):
    _fake_client(monkeypatch, _FakeResp(500, None))
    assert _run(novel_client.get_clues("alice", 3)) == {"open": [], "recycled": [], "open_count": 0}
    assert _run(novel_client.get_beliefs("alice", 3)) == {"topics": [], "total": 0}
    assert _run(novel_client.get_branches("alice", 3)) == []


# ---------- M3 聚合/情节流客户端 ----------

def test_m3_getters_paths_and_passthrough(monkeypatch):
    client = _fake_client(
        monkeypatch,
        _FakeResp(200, {"nodes": [{"fact_key": "聚合@卷1"}], "count": 1}),
    )
    assert _run(novel_client.get_aggregates("bob", 3)) == {"nodes": [{"fact_key": "聚合@卷1"}], "count": 1}
    assert client.calls[-1]["url"].endswith("/novels/3/aggregates")
    _fake_client(monkeypatch, _FakeResp(200, {"chapters": [{"chapter_no": 1}], "total": 1, "finished": 1, "emotion_range": [-5, 5]}))
    data = _run(novel_client.get_storyline("bob", 3))
    assert data["finished"] == 1 and data["chapters"][0]["chapter_no"] == 1


def test_m3_getters_fail_open(monkeypatch):
    _fake_client(monkeypatch, _FakeResp(500, None))
    assert _run(novel_client.get_aggregates("alice", 3)) == {"nodes": [], "count": 0}
    data = _run(novel_client.get_storyline("alice", 3))
    assert data == {"chapters": [], "total": 0, "finished": 0, "emotion_range": [-5, 5]}


# ---------- 用户侧端点注册 ----------

def test_novels_api_router_paths():
    paths = {getattr(r, "path", "") for r in novels_api.router.routes}
    expected = {
        "/projects",
        "/projects/{project_id}",
        "/projects/{project_id}/memory",
        "/projects/{project_id}/chapters",
        "/projects/{project_id}/chapters/{chapter_no}",
        "/projects/{project_id}/advance",
        "/projects/{project_id}/reject",
        "/projects/{project_id}/run",
        "/projects/{project_id}/aggregates",
        "/projects/{project_id}/storyline",
    }
    missing = expected - paths
    assert not missing, f"未注册端点: {missing}"


# ---------- T1.8 message_type 落库契约 ----------

def test_sqlite_store_msg_cols_include_message_type():
    from app.services import sqlite_store

    assert "message_type" in sqlite_store._MSG_COLS
    sig = inspect.signature(sqlite_store.add_message)
    assert sig.parameters["message_type"].default == "text"


def test_message_out_has_message_type():
    from app.schemas.conversation import MessageOut

    msg = MessageOut(
        id=1, conversation_id=1, role="assistant", content="第1章 正文",
        message_type="novel_chapter", created_at="2026-01-01T00:00:00",
    )
    assert msg.message_type == "novel_chapter"
