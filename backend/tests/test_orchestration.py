"""orchestration.py 单测：意图路由（chat/research/novel）+ 人机审批按模式放行。"""
import asyncio

from app.services import orchestration as orch


def _run(gen):
    async def collect():
        return [ev async for ev in gen]
    return asyncio.run(collect())


# ---------- _parse_plan ----------

def test_parse_plan_chat():
    raw = '{"mode": "chat", "reply": "你好，我是写小说助手", "steps": []}'
    assert orch._parse_plan(raw) == {"mode": "chat", "reply": "你好，我是写小说助手", "steps": []}


def test_parse_plan_research():
    raw = '{"mode": "research", "reply": "", "steps": [{"agent_id": 9, "instruction": "联网调研"}]}'
    r = orch._parse_plan(raw)
    assert r["mode"] == "research"
    assert r["reply"] == ""
    assert len(r["steps"]) == 1


def test_parse_plan_novel():
    raw = '{"mode": "novel", "reply": "", "steps": [{"agent_id": 1, "instruction": "构思"}]}'
    r = orch._parse_plan(raw)
    assert r["mode"] == "novel"
    assert len(r["steps"]) == 1


def test_parse_plan_code_fence():
    raw = '```json\n{"mode": "novel", "reply": "", "steps": [{"agent_id": 1, "instruction": "x"}]}\n```'
    r = orch._parse_plan(raw)
    assert r["mode"] == "novel"
    assert len(r["steps"]) == 1


def test_parse_plan_malformed_falls_back_novel():
    assert orch._parse_plan("不是 JSON") == {"mode": "novel", "reply": "", "steps": []}


# ---------- run_supervisor 路由 ----------

def _member(agent_id: int, name: str) -> dict:
    return {"agent_id": agent_id, "enabled": 1, "agent": {
        "id": agent_id, "name": name, "description": "", "model": "qwen3:32b",
        "temperature": None, "tool_ids": [], "skill_ids": [], "mcp_ids": [], "kb_ids": [],
    }}


def _orch_def(members: list[dict], human_review: int = 1) -> dict:
    return {
        "supervisor": {"model": "qwen3:32b"},
        "members": members,
        "budget_points": 0,
        "human_review": human_review,
    }


def test_run_supervisor_chat_short_circuit(monkeypatch):
    async def fake_plan(username, model, members, user_request):
        return {"mode": "chat", "reply": "你好，我是写小说助手", "steps": []}, {"prompt_tokens": 0, "completion_tokens": 0}

    async def fake_consume(username, model, usage):
        return 0.0

    monkeypatch.setattr(orch, "_plan", fake_plan)
    monkeypatch.setattr(orch, "_consume", fake_consume)
    events = _run(orch.run_supervisor("zhangsan", _orch_def([]), "你好"))
    assert [e[0] for e in events] == ["plan", "final"]
    final = events[1][1]
    assert final["content"] == "你好，我是写小说助手"
    assert final["requires_review"] is False


def test_run_supervisor_research_no_review(monkeypatch):
    async def fake_plan(username, model, members, user_request):
        return {"mode": "research", "reply": "", "steps": [{"agent_id": 9, "instruction": "联网调研"}]}, {"prompt_tokens": 0, "completion_tokens": 0}

    async def fake_consume(username, model, usage):
        return 0.0

    async def fake_run_member(username, member, instruction):
        return "调研结果...", {"prompt_tokens": 0, "completion_tokens": 0}, "qwen3:32b", False

    async def fake_aggregate(username, model, user_request, results):
        return "最终调研报告", {"prompt_tokens": 0, "completion_tokens": 0}

    monkeypatch.setattr(orch, "_plan", fake_plan)
    monkeypatch.setattr(orch, "_consume", fake_consume)
    monkeypatch.setattr(orch, "_run_member", fake_run_member)
    monkeypatch.setattr(orch, "_aggregate", fake_aggregate)
    events = _run(orch.run_supervisor("zhangsan", _orch_def([_member(9, "调研分析师")]), "帮我调研"))
    final = [e for e in events if e[0] == "final"][0][1]
    assert final["content"] == "最终调研报告"
    assert final["requires_review"] is False


def test_run_supervisor_novel_requires_review(monkeypatch):
    async def fake_plan(username, model, members, user_request):
        return {"mode": "novel", "reply": "", "steps": [{"agent_id": 1, "instruction": "构思"}]}, {"prompt_tokens": 0, "completion_tokens": 0}

    async def fake_consume(username, model, usage):
        return 0.0

    async def fake_run_member(username, member, instruction):
        return "构思结果", {"prompt_tokens": 0, "completion_tokens": 0}, "qwen3:32b", False

    async def fake_aggregate(username, model, user_request, results):
        return "最终章节", {"prompt_tokens": 0, "completion_tokens": 0}

    monkeypatch.setattr(orch, "_plan", fake_plan)
    monkeypatch.setattr(orch, "_consume", fake_consume)
    monkeypatch.setattr(orch, "_run_member", fake_run_member)
    monkeypatch.setattr(orch, "_aggregate", fake_aggregate)
    events = _run(orch.run_supervisor("zhangsan", _orch_def([_member(1, "创意策划人")]), "写小说"))
    final = [e for e in events if e[0] == "final"][0][1]
    assert final["content"] == "最终章节"
    assert final["requires_review"] is True
