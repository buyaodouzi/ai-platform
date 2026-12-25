from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict

MessageRole = Literal["system", "user", "assistant"]

DEFAULT_MODEL = "deepseek-v4-flash"
DEFAULT_REASONING_LEVEL = "medium"


class MessageBase(BaseModel):
    role: MessageRole
    content: str


class MessageCreate(MessageBase):
    # 可选：base64 图片（data URL 或原始 base64），视觉模型理解后注入对话上下文
    image_base64: str | None = None


class MessageOut(MessageBase):
    model_config = ConfigDict(from_attributes=True)

    id: int
    conversation_id: int
    reasoning_content: str | None = None
    message_type: str | None = None
    created_at: datetime


class ConversationCreate(BaseModel):
    title: str | None = None
    workspace_id: int | None = None
    model: str = DEFAULT_MODEL
    reasoning_level: str = DEFAULT_REASONING_LEVEL
    mode: str = "model"
    agent_id: int | None = None
    agent_name: str | None = None
    orchestration_id: int | None = None
    orchestration_name: str | None = None


class ConversationUpdate(BaseModel):
    title: str | None = None
    workspace_id: int | None = None
    model: str | None = None
    reasoning_level: str | None = None
    mode: str | None = None
    agent_id: int | None = None
    agent_name: str | None = None
    orchestration_id: int | None = None
    orchestration_name: str | None = None


class ConversationOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    title: str
    user_id: int
    workspace_id: int | None
    workspace_name: str | None = None
    model: str
    reasoning_level: str
    mode: str = "model"
    agent_id: int | None = None
    agent_name: str | None = None
    orchestration_id: int | None = None
    orchestration_name: str | None = None
    created_at: datetime
    updated_at: datetime


class ConversationDetail(ConversationOut):
    messages: list[MessageOut] = []


class MessageReply(BaseModel):
    user_message: MessageOut
    assistant_message: MessageOut | None = None
