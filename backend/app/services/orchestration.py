"""app/services/orchestration.py —— 多 Agent 编排运行。

从管理后台拉取编排定义（主管 + 成员），执行「主管拆解 → 成员执行 → 主管汇总」。
成员复用 harness.agent 的图（含工具/skill/mcp 调用），主管/汇总走 llm.chat。
"""
from __future__ import annotations

import json
import os
import re

import httpx
from langchain_core.messages import AIMessage, HumanMessage, SystemMessage

from app.services import llm, quota
from app.services.harness import agent as harness_agent

KB_BASE = os.getenv("AGENT_KB_BASE_URL", "http://host.docker.internal:8001/api/v1")
KB_SERVICE_API_KEY = os.getenv("KB_SERVICE_API_KEY", "kb-internal-9f8e7d6c5b4a")
_HEADERS = {"Authorization": f"Bearer {KB_SERVICE_API_KEY}"}
_TIMEOUT = httpx.Timeout(15.0, connect=5.0)

_PLAN_PROMPT = """你是多 Agent 编排的主管。根据用户需求，把任务拆解成若干子任务，并分派给下面的子 Agent。

子 Agent 列表（id/名称/简介）：
{members}

请只输出 JSON，不要其他文字，格式：
{{"steps": [{{"agent_id": 1, "instruction": "子任务描述"}}]}}

用户需求：{user_request}
"""

_AGG_PROMPT = """你是多 Agent 编排的主管。根据各子 Agent 的执行结果，汇总成对用户需求的最终回答。

用户需求：{user_request}

各子任务结果：
{results}

请输出最终回答。
"""


async def list_orchestrations() -> list[dict]:
    url = f"{KB_BASE}/orchestrations"
    try:
        async with httpx.AsyncClient(timeout=_TIMEOUT) as client:
            resp = await client.get(url, headers=_HEADERS)
        if resp.status_code == 200:
            return [o for o in resp.json() if o.get("enabled") == 1]
    except Exception:
        pass
    return []


async def fetch_orchestration(orch_id: int) -> dict | None:
    url = f"{KB_BASE}/orchestrations/{orch_id}"
    try:
        async with httpx.AsyncClient(timeout=_TIMEOUT) as client:
            resp = await client.get(url, headers=_HEADERS)
        if resp.status_code == 200:
            return resp.json()
    except Exception:
        pass
    return None


def _find_member(members: list[dict], agent_id: int) -> dict | None:
    for m in members:
        if m.get("agent_id") == agent_id:
            return m
    return None


def _parse_plan(raw: str) -> list[dict]:
    """从主管输出中提取 steps 列表，兼容裸 JSON 与 ```json 代码块。"""
    if not raw:
        return []
    try:
        data = json.loads(raw)
        if isinstance(data, dict) and isinstance(data.get("steps"), list):
            return data["steps"]
    except Exception:
        pass
    m = re.search(r"```json\s*(\{.*?\})\s*```", raw, re.DOTALL)
    if m:
        try:
            return json.loads(m.group(1)).get("steps", [])
        except Exception:
            pass
    m = re.search(r"\{.*\}", raw, re.DOTALL)
    if m:
        try:
            return json.loads(m.group(0)).get("steps", [])
        except Exception:
            pass
    return []


async def _plan(username: str, model: str, members: list[dict], user_request: str) -> list[dict]:
    member_desc = "\n".join(
        f"- id={m['agent']['id']} name={m['agent']['name']} desc={m['agent'].get('description') or ''}"
        for m in members
    )
    prompt = _PLAN_PROMPT.format(members=member_desc, user_request=user_request)
    raw = await llm.chat(username, model, [{"role": "user", "content": prompt}])
    return _parse_plan(raw)


async def _run_member(username: str, member: dict, instruction: str) -> str:
    agent = member.get("agent") or {}
    model = agent.get("model") or "deepseek-v4-flash"
    cfg = await quota.resolve_model(username, model) or {}
    skill_ids = frozenset(agent.get("skill_ids") or [])
    mcp_ids = frozenset(agent.get("mcp_ids") or [])
    msgs = [
        SystemMessage(content=agent.get("system_prompt") or ""),
        HumanMessage(content=instruction),
    ]
    try:
        result: AIMessage = await harness_agent.run(msgs, cfg, skill_ids, mcp_ids)
        return result.content if hasattr(result, "content") else str(result)
    except Exception as exc:  # noqa: BLE001
        return f"成员执行失败：{exc}"


async def _aggregate(username: str, model: str, user_request: str, results: list[dict]) -> str:
    results_text = "\n\n".join(
        f"[{r['agent']}] 任务：{r['instruction']}\n结果：{r['output']}" for r in results
    )
    prompt = _AGG_PROMPT.format(user_request=user_request, results=results_text)
    return await llm.chat(username, model, [{"role": "user", "content": prompt}])


async def run_supervisor(username: str, orch: dict, user_request: str):
    """主管编排主流程：yield (event_type, payload)。"""
    supervisor = orch.get("supervisor") or {}
    members = [m for m in orch.get("members", []) if m.get("enabled", 1) and m.get("agent")]
    sup_model = supervisor.get("model") or "deepseek-v4-flash"

    plan = await _plan(username, sup_model, members, user_request)
    yield "plan", {"steps": plan}

    results: list[dict] = []
    for i, step in enumerate(plan):
        member = _find_member(members, step.get("agent_id"))
        instruction = step.get("instruction") or ""
        if member is None:
            continue
        name = member["agent"].get("name") or f"Agent#{member['agent_id']}"
        yield "step_start", {"step": i + 1, "agent_id": member["agent_id"], "agent": name, "instruction": instruction}
        output = await _run_member(username, member, instruction)
        results.append({"agent": name, "instruction": instruction, "output": output})
        yield "step_done", {"step": i + 1, "agent_id": member["agent_id"], "agent": name, "output": output}

    final = await _aggregate(username, sup_model, user_request, results)
    yield "final", {"content": final}


async def record_run(orch_id: int, run: dict) -> None:
    """把一次编排运行（plan + 每步 trace + 输出 + 状态）回写管理后台。失败不阻断主流程。"""
    url = f"{KB_BASE}/orchestrations/{orch_id}/runs"
    try:
        async with httpx.AsyncClient(timeout=_TIMEOUT) as client:
            await client.post(url, json=run, headers=_HEADERS)
    except Exception:
        pass
