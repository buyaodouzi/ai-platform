"""Skill 目录：转发管理后台 + 用户安装/启用配置（持久化）。"""
import os

import httpx
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select

from app.api.deps import DbSession, get_current_active_user
from app.models.user import User
from app.models.user_config import UserSkill

router = APIRouter()

AGENT_KB_BASE = os.getenv("AGENT_KB_BASE_URL", "http://host.docker.internal:8001/api/v1")
KB_SERVICE_API_KEY = os.getenv("KB_SERVICE_API_KEY", "kb-internal-9f8e7d6c5b4a")
_AUTH_HEADERS = {"Authorization": f"Bearer {KB_SERVICE_API_KEY}"}


async def _fetch_published(resource: str) -> list[dict]:
    async with httpx.AsyncClient(timeout=30) as client:
        resp = await client.get(f"{AGENT_KB_BASE}/{resource}", headers=_AUTH_HEADERS)
    if resp.status_code >= 400:
        raise HTTPException(resp.status_code, resp.text)
    return [item for item in resp.json() if item.get("status") == "published"]


@router.get("")
async def list_skills(db: DbSession, current_user: User = Depends(get_current_active_user)):
    items = await _fetch_published("skills")
    rows = (await db.execute(select(UserSkill).where(UserSkill.user_id == current_user.id))).scalars().all()
    config = {us.skill_id: us for us in rows}
    return [
        {
            **item,
            "installed": item["id"] in config,
            "enabled": config[item["id"]].enabled if item["id"] in config else False,
        }
        for item in items
    ]


@router.post("/{skill_id}/install")
async def install_skill(skill_id: int, db: DbSession, current_user: User = Depends(get_current_active_user)):
    us = (
        await db.execute(
            select(UserSkill).where(UserSkill.user_id == current_user.id, UserSkill.skill_id == skill_id)
        )
    ).scalar_one_or_none()
    if us is None:
        db.add(UserSkill(user_id=current_user.id, skill_id=skill_id, enabled=True))
    else:
        us.enabled = True
    await db.commit()
    return {"installed": True, "enabled": True}


@router.post("/{skill_id}/uninstall")
async def uninstall_skill(skill_id: int, db: DbSession, current_user: User = Depends(get_current_active_user)):
    us = (
        await db.execute(
            select(UserSkill).where(UserSkill.user_id == current_user.id, UserSkill.skill_id == skill_id)
        )
    ).scalar_one_or_none()
    if us:
        await db.delete(us)
        await db.commit()
    return {"installed": False, "enabled": False}


@router.post("/{skill_id}/toggle")
async def toggle_skill(skill_id: int, db: DbSession, current_user: User = Depends(get_current_active_user)):
    us = (
        await db.execute(
            select(UserSkill).where(UserSkill.user_id == current_user.id, UserSkill.skill_id == skill_id)
        )
    ).scalar_one_or_none()
    if us is None:
        raise HTTPException(404, "尚未安装")
    us.enabled = not us.enabled
    await db.commit()
    return {"enabled": us.enabled}
