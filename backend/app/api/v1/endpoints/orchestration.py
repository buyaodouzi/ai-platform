"""app/api/v1/endpoints/orchestration.py —— 多 Agent 编排运行端点（SSE + 人机审批）。"""
from __future__ import annotations

import json
import time

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import StreamingResponse
from pydantic import BaseModel

from app.api.deps import DbSession, get_current_active_user
from app.crud import conversation as conversation_crud
from app.models.user import User
from app.schemas.conversation import MessageOut
from app.services import orchestration as orch_svc
from app.services import quota, sqlite_store

router = APIRouter()


def _sse(obj: dict) -> str:
    return f"data: {json.dumps(obj, ensure_ascii=False)}\n\n"


class OrchestrateRequest(BaseModel):
    content: str


class ApprovalRequest(BaseModel):
    approved: bool


@router.get("/orchestrations")
async def list_orchestrations(current_user: User = Depends(get_current_active_user)) -> list[dict]:
    return await orch_svc.list_orchestrations()


@router.post("/conversations/{conversation_id}/orchestrate")
async def orchestrate(
    conversation_id: int,
    payload: OrchestrateRequest,
    db: DbSession,
    current_user: User = Depends(get_current_active_user),
) -> StreamingResponse:
    conv = await conversation_crud.get(db, conversation_id)
    if conv is None or conv["user_id"] != current_user.id:
        raise HTTPException(status_code=404, detail="会话不存在")
    if conv["mode"] != "orchestration" or not conv["orchestration_id"]:
        raise HTTPException(status_code=400, detail="当前会话不是编排模式")

    orch = await orch_svc.fetch_orchestration(conv["orchestration_id"])
    if orch is None:
        raise HTTPException(status_code=404, detail="编排不存在或未启用")

    # 落库用户消息
    user_msg = await conversation_crud.add_message(
        db, conversation_id=conversation_id, obj_in={"role": "user", "content": payload.content}
    )
    user_request = payload.content

    async def gen():
        yield _sse({
            "type": "user",
            "message": MessageOut(**user_msg).model_dump(mode="json"),
        })
        quota_info = await quota.check(current_user.username)
        if not quota_info.get("allowed", True):
            yield _sse({"type": "error", "content": "额度不足"})
            return

        start = time.monotonic()
        plan: list[dict] = []
        steps: list[dict] = []
        final_text: str | None = None
        total_points: float = 0.0
        requires_review: bool = bool(orch.get("human_review"))
        error: str | None = None

        try:
            async for event, data in orch_svc.run_supervisor(
                current_user.username, orch, user_request
            ):
                if event == "plan":
                    plan = data["steps"]
                    yield _sse({"type": "plan", "steps": data["steps"], "mode": data.get("mode", "novel")})
                elif event == "step_start":
                    steps.append({
                        "step_no": data["step"],
                        "agent_id": data.get("agent_id"),
                        "role": "worker",
                        "instruction": data.get("instruction") or "",
                        "output": "",
                    })
                    yield _sse({"type": "step_start", **data})
                elif event == "step_done":
                    for s in steps:
                        if s["step_no"] == data["step"]:
                            s["output"] = data.get("output") or ""
                    if "points" in data:
                        total_points = data["points"]
                    yield _sse({"type": "step_done", **data})
                elif event == "final":
                    final_text = data["content"]
                    total_points = data.get("total_points", total_points)
                    requires_review = bool(data.get("requires_review", requires_review))
                elif event == "budget_exceeded":
                    total_points = data.get("total_points", total_points)
                    budget = data.get("budget", 0)
                    error = f"超出编排预算（已用 {total_points:.4f} / 上限 {budget} 积分）"
                    yield _sse({"type": "error", "content": error})
                    break
        except Exception as exc:  # noqa: BLE001
            error = f"编排执行失败：{exc}"
            yield _sse({"type": "error", "content": error})

        latency = int((time.monotonic() - start) * 1000)
        status = "failed" if error else ("interrupted" if (final_text and requires_review) else "success")
        # 回写运行记录（plan + 每步 trace + 输出 + 状态 + 积分），打通可观测
        await orch_svc.record_run(conv["orchestration_id"], {
            "conversation_id": conversation_id,
            "trace_id": f"orch-{conversation_id}-{int(time.time() * 1000)}",
            "input": user_request,
            "output": final_text or "",
            "plan": plan,
            "status": status,
            "latency_ms": latency,
            "total_points": total_points,
            "error_msg": error,
            "steps": steps,
        })

        if error or not final_text:
            return
        if requires_review:
            await sqlite_store.set_pending(conversation_id, final_text)
            yield _sse({"type": "approval_request", "content": final_text})
        else:
            assistant_msg = await conversation_crud.add_message(
                db, conversation_id=conversation_id,
                obj_in={"role": "assistant", "content": final_text},
            )
            yield _sse({
                "type": "done",
                "message": MessageOut(**assistant_msg).model_dump(mode="json"),
            })

    return StreamingResponse(gen(), media_type="text/event-stream")


@router.post("/conversations/{conversation_id}/approval")
async def approval(
    conversation_id: int,
    payload: ApprovalRequest,
    db: DbSession,
    current_user: User = Depends(get_current_active_user),
) -> dict:
    conv = await conversation_crud.get(db, conversation_id)
    if conv is None or conv["user_id"] != current_user.id:
        raise HTTPException(status_code=404, detail="会话不存在")
    draft = await sqlite_store.pop_pending(conversation_id)
    if draft is None:
        raise HTTPException(status_code=404, detail="没有待审批内容")

    if payload.approved:
        assistant_msg = await conversation_crud.add_message(
            db, conversation_id=conversation_id,
            obj_in={"role": "assistant", "content": draft},
        )
        return {
            "ok": True,
            "message": MessageOut(**assistant_msg).model_dump(mode="json"),
        }
    return {"ok": True, "rejected": True, "message": None}
