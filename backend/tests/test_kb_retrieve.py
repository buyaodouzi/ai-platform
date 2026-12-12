"""test_kb_retrieve.py —— kb_retrieve 知识库绑定（kb_ids 透传到 /retrieve）。"""
from app.services.harness import kb_retrieve as kb


class _FakeResp:
    def __init__(self, data):
        self._data = data

    def raise_for_status(self):
        return None

    def json(self):
        return self._data


def _fake_http(captured):
    class _Http:
        def post(self, url, json=None, headers=None, timeout=None):
            captured["json"] = json
            return _FakeResp({"chunks": [], "relationships": [], "relationship_answer": None})

    return _Http()


def test_retrieve_includes_kb_ids(monkeypatch):
    captured: dict = {}
    monkeypatch.setattr(kb, "httpx", _fake_http(captured))
    kb._retrieve("q", 5, frozenset([1, 2]))
    assert captured["json"] == {"query": "q", "top_k": 5, "kb_ids": [1, 2]}


def test_retrieve_omits_kb_ids_when_none(monkeypatch):
    captured: dict = {}
    monkeypatch.setattr(kb, "httpx", _fake_http(captured))
    kb._retrieve("q", 5, None)
    assert captured["json"] == {"query": "q", "top_k": 5}
    assert "kb_ids" not in captured["json"]


def test_retrieve_omits_kb_ids_when_empty(monkeypatch):
    captured: dict = {}
    monkeypatch.setattr(kb, "httpx", _fake_http(captured))
    kb._retrieve("q", 5, frozenset())
    assert "kb_ids" not in captured["json"]


def test_build_tool_binds_kb_ids(monkeypatch):
    monkeypatch.setattr(kb.settings, "kb_retrieve_enabled", True)
    tools = kb.kb_retrieve_tools(frozenset([1]))
    assert len(tools) == 1
    assert tools[0].name == "kb_retrieve"
