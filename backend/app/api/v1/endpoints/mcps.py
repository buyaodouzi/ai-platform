"""MCP 目录：转发到管理后台，只返回已发布（published）的 MCP。"""
import os

import httpx
from fastapi import APIRouter, Depends, HTTPException

from app.api.deps import get_current_active_user
from app.models.user import User

router = APIRouter()

AGENT_KB_BASE = os.getenv("AGENT_KB_BASE_URL", "http://host.docker.internal:8001/api/v1")


@router.get("")
async def list_mcps(current_user: User = Depends(get_current_active_user)):
    async with httpx.AsyncClient(timeout=30) as client:
        resp = await client.get(f"{AGENT_KB_BASE}/mcps")
    if resp.status_code >= 400:
        raise HTTPException(resp.status_code, resp.text)
    return [m for m in resp.json() if m.get("status") == "published"]
