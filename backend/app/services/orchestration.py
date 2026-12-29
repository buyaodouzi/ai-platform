"""app/services/orchestration.py —— 多 Agent 编排运行。

从管理后台拉取编排定义（主管 + 成员），执行「主管拆解 → 成员执行 → 主管汇总」。
成员复用 harness.agent 的图（含工具/skill/mcp 调用），主管/汇总走 llm.chat。
"""
from __future__ import annotations

import asyncio
import json
import os
import re

import httpx
from langchain_core.messages import HumanMessage, SystemMessage

from app.services import llm, quota
from app.services.harness import agent as harness_agent

KB_BASE = os.getenv("AGENT_KB_BASE_URL", "http://host.docker.internal:8001/api/v1")
KB_SERVICE_API_KEY = os.getenv("KB_SERVICE_API_KEY", "kb-internal-9f8e7d6c5b4a")
_HEADERS = {"Authorization": f"Bearer {KB_SERVICE_API_KEY}"}
_TIMEOUT = httpx.Timeout(15.0, connect=5.0)

_PLAN_PROMPT = """你是「专业写小说」主编。先判断用户意图，再决定如何响应。只输出 JSON，不要其他文字。

意图（mode）三选一：
- chat：普通闲聊、问候、或与小说创作无关的通用问题（天气、写代码、翻译等）→ 直接回答（reply 填答案），steps 为空数组
- research：需要联网调研来帮助确定小说方向/题材/设定/参考作品/市场 → 拆解成调研子任务并分派给「调研分析师」（reply 留空）
- novel：用户已明确要创作/推进小说、或对小说项目提修改要求 → 拆解成小说创作环节子任务分派（reply 留空）

输出格式：
{{"mode": "chat", "reply": "", "steps": [{{"agent_id": 1, "instruction": "子任务描述"}}]}}

子 Agent 列表（id/名称/简介）：
{members}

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


def _parse_plan(raw: str) -> dict:
    """从主管输出中提取 {mode, reply, steps}，兼容裸 JSON 与 ```json 代码块。"""
    empty = {"mode": "novel", "reply": "", "steps": []}
    if not raw:
        return empty
    data: dict | None = None
    try:
        parsed = json.loads(raw)
        if isinstance(parsed, dict):
            data = parsed
    except Exception:
        pass
    if data is None:
        m = re.search(r"```json\s*(\{.*?\})\s*```", raw, re.DOTALL) or re.search(r"\{.*\}", raw, re.DOTALL)
        if m:
            try:
                data = json.loads(m.group(1))
            except Exception:
                pass
    if not isinstance(data, dict):
        return empty
    mode = data.get("mode")
    if mode not in ("chat", "research", "novel"):
        mode = "novel"
    reply = (data.get("reply") or "").strip() if mode == "chat" else ""
    steps = data.get("steps")
    if not isinstance(steps, list):
        steps = []
    return {"mode": mode, "reply": reply, "steps": steps}


async def _consume(username: str, model: str, usage: dict) -> float:
    """上报用量并返回本次扣减积分。"""
    return await quota.consume(
        username,
        model,
        usage.get("prompt_tokens", 0) or 0,
        usage.get("completion_tokens", 0) or 0,
    )


async def _plan(username: str, model: str, members: list[dict], user_request: str) -> tuple[dict, dict]:
    member_desc = "\n".join(
        f"- id={m['agent']['id']} name={m['agent']['name']} desc={m['agent'].get('description') or ''}"
        for m in members
    )
    prompt = _PLAN_PROMPT.format(members=member_desc, user_request=user_request)
    raw, pt, ct = await llm.chat_with_usage(username, model, [{"role": "user", "content": prompt}])
    return _parse_plan(raw), {"prompt_tokens": pt, "completion_tokens": ct}


MEMBER_MAX_RETRIES = 2


async def _run_member(username: str, member: dict, instruction: str) -> tuple[str, dict, str, bool]:
    """带重试的成员执行，返回 (output, usage, model, failed)。"""
    agent = member.get("agent") or {}
    model = agent.get("model") or "deepseek-v4-flash"
    cfg = await quota.resolve_model(username, model) or {}
    # Agent 级温度注入 cfg，供 _build_llm 读取（None 时走全局 agent_temperature 回退）
    if agent.get("temperature") is not None:
        cfg["temperature"] = agent["temperature"]
    tool_ids = frozenset(agent.get("tool_ids") or [])
    skill_ids = frozenset(agent.get("skill_ids") or [])
    mcp_ids = frozenset(agent.get("mcp_ids") or [])
    kb_ids = frozenset(agent.get("kb_ids") or [])
    # 专业写小说主编及其环节成员：注入小说 HTTP 工具（归属校验按会话用户 username）
    novel_agent = (agent.get("name") or "").startswith("专业写小说")
    msgs = [
        SystemMessage(content=agent.get("system_prompt") or ""),
        HumanMessage(content=instruction),
    ]
    last_error: Exception | None = None
    for _ in range(MEMBER_MAX_RETRIES + 1):
        try:
            text, usage = await harness_agent.run_with_usage(
                msgs, cfg, skill_ids, mcp_ids, tool_ids, kb_ids=kb_ids,
                username=username, novel_agent=novel_agent,
            )
            return text, usage, model, False
        except Exception as exc:  # noqa: BLE001
            last_error = exc
    return f"成员执行失败：{last_error}", {"prompt_tokens": 0, "completion_tokens": 0}, model, True


async def _aggregate(username: str, model: str, user_request: str, results: list[dict]) -> tuple[str, dict]:
    results_text = "\n\n".join(
        f"[{r['agent']}] 任务：{r['instruction']}\n结果：{r['output']}" for r in results
    )
    prompt = _AGG_PROMPT.format(user_request=user_request, results=results_text)
    final, pt, ct = await llm.chat_with_usage(username, model, [{"role": "user", "content": prompt}])
    return final, {"prompt_tokens": pt, "completion_tokens": ct}


async def run_supervisor(username: str, orch: dict, user_request: str):
    """主管编排主流程：yield (event_type, payload)。

    事件：plan / step_start / step_done / final / budget_exceeded
    - final payload 含 total_points（累计积分）
    - budget_exceeded 表示累计积分已达到编排预算上限（budget_points）
    """
    supervisor = orch.get("supervisor") or {}
    members = [m for m in orch.get("members", []) if m.get("enabled", 1) and m.get("agent")]
    sup_model = supervisor.get("model") or "deepseek-v4-flash"
    budget = orch.get("budget_points") or 0  # 0 = 不限
    total_points = 0.0

    def _over_budget() -> bool:
        return budget > 0 and total_points >= budget

    # 1. 主管拆解 + 意图路由（chat 直接答 / research 联网调研 / novel 小说环节）
    plan, usage = await _plan(username, sup_model, members, user_request)
    total_points += await _consume(username, sup_model, usage)
    mode = plan["mode"]
    steps = plan["steps"]
    yield "plan", {"steps": steps, "mode": mode}
    if _over_budget():
        yield "budget_exceeded", {"total_points": total_points, "budget": budget}
        return

    # 普通对话：直接回答，不派发子 Agent，也不走人机审批
    if mode == "chat":
        reply = plan["reply"] or "（未能理解你的意思，请换个说法再试）"
        yield "final", {"content": reply, "total_points": total_points, "requires_review": False}
        return

    # 2. 成员执行（并行：无依赖 worker 同时跑，降延迟）
    steps_info: list[tuple] = []
    for i, step in enumerate(steps):
        member = _find_member(members, step.get("agent_id"))
        instruction = step.get("instruction") or ""
        if member is None:
            continue
        name = member["agent"].get("name") or f"Agent#{member['agent_id']}"
        steps_info.append((i + 1, member, instruction, name))
        yield "step_start", {"step": i + 1, "agent_id": member["agent_id"], "agent": name, "instruction": instruction}

    async def _run_one(step_no: int, member: dict, instruction: str, name: str) -> dict:
        output, usage, model, failed = await _run_member(username, member, instruction)
        pts = await _consume(username, model, usage)
        if failed:
            try:
                backfill, bu_pt, bu_ct = await llm.chat_with_usage(
                    username, sup_model, [{"role": "user", "content": instruction}],
                )
                pts += await _consume(username, sup_model, {"prompt_tokens": bu_pt, "completion_tokens": bu_ct})
                output = f"[降级] 成员「{name}」执行失败，由主管补位：\n{backfill}"
            except Exception as bexc:  # noqa: BLE001
                output = f"[降级] 成员「{name}」执行失败，主管补位也失败：{bexc}"
        return {
            "step_no": step_no, "agent_id": member["agent_id"], "name": name,
            "instruction": instruction, "output": output, "failed": failed, "points": pts,
        }

    raw = await asyncio.gather(*[_run_one(*si) for si in steps_info]) if steps_info else []

    results: list[dict] = []
    for r in raw:
        total_points += r["points"]
        results.append({"agent": r["name"], "instruction": r["instruction"], "output": r["output"], "failed": r["failed"]})
        yield "step_done", {
            "step": r["step_no"], "agent_id": r["agent_id"], "agent": r["name"],
            "output": r["output"], "failed": r["failed"], "points": total_points,
        }
        if _over_budget():
            yield "budget_exceeded", {"total_points": total_points, "budget": budget}
            return

    # 3. 汇总
    final, usage = await _aggregate(username, sup_model, user_request, results)
    total_points += await _consume(username, sup_model, usage)
    # 只有小说创作模式走人机审批；普通对话/联网调研直接返回
    requires_review = mode == "novel" and bool(orch.get("human_review"))
    yield "final", {"content": final, "total_points": total_points, "requires_review": requires_review}


async def record_run(orch_id: int, run: dict) -> None:
    """把一次编排运行（plan + 每步 trace + 输出 + 状态）回写管理后台。失败不阻断主流程。"""
    url = f"{KB_BASE}/orchestrations/{orch_id}/runs"
    try:
        async with httpx.AsyncClient(timeout=_TIMEOUT) as client:
            await client.post(url, json=run, headers=_HEADERS)
    except Exception:
        pass
