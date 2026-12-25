"""api/v1/endpoints/novels.py —— 小说创作用户侧端点（L1/L2 数据面，G4 SSE 代理）。

裁决 A：状态机在管理后台执行；这里只做三件事——
1. 用户鉴权（get_current_active_user）后按 username 归属代理到管理后台 /novels；
2. 初稿环节的 SSE 两跳代理（管理后台 SSE → 用户端 SSE）；
3. 台账/章节的只读查询（L2「我的小说」数据源）。

说明：管理后台已对 platform_user 做归属校验（G1），本端点重复校验是纵深防御。
"""
from __future__ import annotations

import json

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field

from app.api.deps import get_current_active_user
from app.models.user import User
from app.services import novel_client

router = APIRouter()


class NovelCreateIn(BaseModel):
    name: str = Field(min_length=1, max_length=128)
    genre: str = Field(default="", max_length=64)
    theme: str = Field(default="", max_length=512)
    style_anchor: str = Field(default="", max_length=2000)
    intro: str = Field(default="", max_length=4000)


class StageRunIn(BaseModel):
    stage: str = Field(description="环节名：构思/深化构思/人物种子/全书规划/章节框架/初稿/审查/定稿")
    instruction: str = Field(default="", max_length=2000)


class RejectIn(BaseModel):
    reason: str = Field(min_length=1, max_length=512)


def _sse(obj: dict) -> str:
    return f"data: {json.dumps(obj, ensure_ascii=False)}\n\n"


def _or_502(data, what: str):
    if data is None:
        raise HTTPException(status_code=502, detail=f"小说服务不可用：{what}（管理后台未接入或未启用）")
    return data


@router.post("/projects", status_code=201)
async def create_project(
    payload: NovelCreateIn,
    current_user: User = Depends(get_current_active_user),
):
    project = await novel_client.create_project(
        current_user.username,
        name=payload.name,
        genre=payload.genre,
        theme=payload.theme,
        style_anchor=payload.style_anchor,
        intro=payload.intro,
    )
    return _or_502(project, "创建小说")


@router.get("/projects")
async def list_projects(current_user: User = Depends(get_current_active_user)):
    return await novel_client.list_projects(current_user.username)


@router.get("/projects/{project_id}")
async def get_project(project_id: int, current_user: User = Depends(get_current_active_user)):
    project = await novel_client.get_project(current_user.username, project_id)
    if project is None:
        raise HTTPException(status_code=404, detail="小说不存在")
    return project


@router.get("/projects/{project_id}/memory")
async def get_memory(
    project_id: int,
    keys: str | None = None,
    limit: int = 40,
    current_user: User = Depends(get_current_active_user),
):
    return await novel_client.get_memory(current_user.username, project_id, keys=keys, limit=limit)


@router.get("/projects/{project_id}/chapters")
async def list_chapters(project_id: int, current_user: User = Depends(get_current_active_user)):
    return await novel_client.list_chapters(current_user.username, project_id)


@router.get("/projects/{project_id}/chapters/{chapter_no}")
async def get_chapter(
    project_id: int, chapter_no: int, current_user: User = Depends(get_current_active_user)
):
    chapter = await novel_client.get_chapter(current_user.username, project_id, chapter_no)
    if chapter is None:
        raise HTTPException(status_code=404, detail="章节不存在")
    return chapter


@router.post("/projects/{project_id}/advance")
async def advance(project_id: int, current_user: User = Depends(get_current_active_user)):
    result = await novel_client.advance(current_user.username, project_id)
    return _or_502(result, "推进状态机")


@router.post("/projects/{project_id}/reject")
async def reject(
    project_id: int, payload: RejectIn, current_user: User = Depends(get_current_active_user)
):
    result = await novel_client.reject(current_user.username, project_id, payload.reason)
    return _or_502(result, "打回")


@router.get("/projects/{project_id}/aggregates")
async def get_aggregates(project_id: int, current_user: User = Depends(get_current_active_user)):
    """M3 聚合/闭包视图（L2 阅读页「层级聚合」数据源）。"""
    return await novel_client.get_aggregates(current_user.username, project_id)


@router.get("/projects/{project_id}/storyline")
async def get_storyline(project_id: int, current_user: User = Depends(get_current_active_user)):
    """M3 情节流视图（L2 阅读页情感弧线/伏笔追踪/Storyline 数据源）。"""
    return await novel_client.get_storyline(current_user.username, project_id)


@router.post("/projects/{project_id}/run")
async def run_stage(
    project_id: int,
    payload: StageRunIn,
    current_user: User = Depends(get_current_active_user),
):
    """执行环节。初稿 = SSE 两跳代理；其余环节同步返回 JSON。"""
    if payload.stage == "初稿":

        async def gen():
            async for event in novel_client.run_draft_stream(
                current_user.username, project_id, payload.instruction
            ):
                yield _sse(event)

        return StreamingResponse(gen(), media_type="text/event-stream")

    result = await novel_client.run_stage(
        current_user.username, project_id, payload.stage, payload.instruction
    )
    return _or_502(result, f"执行环节「{payload.stage}」")
