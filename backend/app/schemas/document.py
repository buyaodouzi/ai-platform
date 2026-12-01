"""文档相关 Pydantic 模型。"""
from datetime import datetime

from pydantic import BaseModel, ConfigDict


class DocumentOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    name: str
    description: str | None = None
    uploader_id: int
    uploader_name: str | None = None
    file_type: str
    chunk_count: int
    status: str
    can_delete: bool = False
    created_at: datetime
