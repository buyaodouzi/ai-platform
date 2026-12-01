"""RAG 文档管理端点：转发到管理后台（agent-knowledge-base）的 /documents 接口。

数据权威源在 agent-knowledge-base（agent_kb 库 + Qdrant admin_documents），
本端点只做鉴权 + HTTP 转发，保证两个项目看到同一份文档数据。
"""
import os

import httpx
from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile, status

from app.api.deps import get_current_active_user
from app.models.user import User

router = APIRouter()

# agent-knowledge-base 后端地址（容器内访问宿主机用 host.docker.internal）
AGENT_KB_BASE = os.getenv(
    "AGENT_KB_BASE_URL", "http://host.docker.internal:8001/api/v1"
)
KB_SERVICE_API_KEY = os.getenv("KB_SERVICE_API_KEY", "kb-internal-9f8e7d6c5b4a")
_AUTH_HEADERS = {"Authorization": f"Bearer {KB_SERVICE_API_KEY}"}


def _raise_on_error(resp: httpx.Response) -> None:
    if resp.status_code >= 400:
        raise HTTPException(resp.status_code, resp.text[:500])


@router.get("")
async def list_documents(
    current_user: User = Depends(get_current_active_user),
):
    async with httpx.AsyncClient(timeout=30) as client:
        resp = await client.get(f"{AGENT_KB_BASE}/documents", headers=_AUTH_HEADERS)
    _raise_on_error(resp)
    return resp.json()


@router.post("", status_code=status.HTTP_201_CREATED)
async def upload_document(
    file: UploadFile = File(...),
    description: str | None = Form(None),
    current_user: User = Depends(get_current_active_user),
):
    content = await file.read()
    files = {
        "file": (
            file.filename or "未命名",
            content,
            file.content_type or "application/octet-stream",
        )
    }
    data = {"description": description} if description else None
    async with httpx.AsyncClient(timeout=300) as client:
        resp = await client.post(f"{AGENT_KB_BASE}/documents", files=files, data=data, headers=_AUTH_HEADERS)
    _raise_on_error(resp)
    return resp.json()


@router.delete("/{document_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_document(
    document_id: int,
    current_user: User = Depends(get_current_active_user),
):
    async with httpx.AsyncClient(timeout=30) as client:
        resp = await client.delete(f"{AGENT_KB_BASE}/documents/{document_id}", headers=_AUTH_HEADERS)
    _raise_on_error(resp)
    return None
