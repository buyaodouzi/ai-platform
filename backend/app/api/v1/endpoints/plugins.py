"""插件目录：转发管理后台 + 用户安装/启用配置（持久化）。"""
import os

import httpx
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select

from app.api.deps import DbSession, get_current_active_user
from app.models.user import User
from app.models.user_config import UserPlugin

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
async def list_plugins(db: DbSession, current_user: User = Depends(get_current_active_user)):
    items = await _fetch_published("plugins")
    rows = (await db.execute(select(UserPlugin).where(UserPlugin.user_id == current_user.id))).scalars().all()
    config = {up.plugin_id: up for up in rows}
    return [
        {
            **item,
            "installed": item["id"] in config,
            "enabled": config[item["id"]].enabled if item["id"] in config else False,
        }
        for item in items
    ]


@router.post("/{plugin_id}/install")
async def install_plugin(plugin_id: int, db: DbSession, current_user: User = Depends(get_current_active_user)):
    up = (
        await db.execute(
            select(UserPlugin).where(UserPlugin.user_id == current_user.id, UserPlugin.plugin_id == plugin_id)
        )
    ).scalar_one_or_none()
    if up is None:
        db.add(UserPlugin(user_id=current_user.id, plugin_id=plugin_id, enabled=True))
    else:
        up.enabled = True
    await db.commit()
    return {"installed": True, "enabled": True}


@router.post("/{plugin_id}/uninstall")
async def uninstall_plugin(plugin_id: int, db: DbSession, current_user: User = Depends(get_current_active_user)):
    up = (
        await db.execute(
            select(UserPlugin).where(UserPlugin.user_id == current_user.id, UserPlugin.plugin_id == plugin_id)
        )
    ).scalar_one_or_none()
    if up:
        await db.delete(up)
        await db.commit()
    return {"installed": False, "enabled": False}


@router.post("/{plugin_id}/toggle")
async def toggle_plugin(plugin_id: int, db: DbSession, current_user: User = Depends(get_current_active_user)):
    up = (
        await db.execute(
            select(UserPlugin).where(UserPlugin.user_id == current_user.id, UserPlugin.plugin_id == plugin_id)
        )
    ).scalar_one_or_none()
    if up is None:
        raise HTTPException(404, "尚未安装")
    up.enabled = not up.enabled
    await db.commit()
    return {"enabled": up.enabled}
