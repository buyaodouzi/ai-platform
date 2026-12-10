"""test_web_search.py —— 联网搜索来源引用标注（编号 + 来源链接 + fail-open）。"""
from app.services.harness import web_search as ws


class _FakeResp:
    def __init__(self, data):
        self._data = data

    def raise_for_status(self):
        return None

    def json(self):
        return self._data


class _FakeHttp:
    def get(self, url, params=None, timeout=None):
        return _FakeResp(
            {
                "AbstractText": "DuckDuckGo 是一个强调隐私的搜索引擎。",
                "Heading": "DuckDuckGo",
                "AbstractURL": "https://duckduckgo.com/about",
                "RelatedTopics": [
                    {"Text": "它不追踪用户。", "FirstURL": "https://example.com/a"},
                    {"Text": "它提供加密搜索。", "FirstURL": "https://example.com/b"},
                ],
            }
        )


class _BoomHttp:
    def get(self, url, params=None, timeout=None):
        raise RuntimeError("network down")


def test_search_has_numbered_sources(monkeypatch):
    monkeypatch.setattr(ws, "httpx", _FakeHttp())
    out = ws._search("DuckDuckGo", 5)
    assert "[1]" in out
    assert "[2]" in out
    assert "来源:" in out
    assert "https://duckduckgo.com/about" in out


def test_search_fail_open(monkeypatch):
    monkeypatch.setattr(ws, "httpx", _BoomHttp())
    out = ws._search("x", 5)
    assert out.startswith("联网搜索失败")


def test_search_empty_result(monkeypatch):
    class _EmptyHttp:
        def get(self, url, params=None, timeout=None):
            return _FakeResp({"AbstractText": "", "RelatedTopics": []})

    monkeypatch.setattr(ws, "httpx", _EmptyHttp())
    out = ws._search("xyz", 5)
    assert "未找到" in out


def test_build_tool_has_citation_instruction(monkeypatch):
    monkeypatch.setattr(ws.settings, "web_search_enabled", True)
    tool = ws.build_web_search_tool()
    assert tool.name == "web_search"
    assert "来源链接" in tool.description or "引用来源" in tool.description
