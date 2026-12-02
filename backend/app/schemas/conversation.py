
from datetime import datetime, timezone
from typing import Literal

from pydantic import BaseModel, Field, ConfigDict


class MessageCreate(BaseModel):
    content: str = Field(
        min_length=1,
        max_length=10000,
        description="The message sent by the user.",
    )
    page_context: dict[str, object] | None = None


class MessageResponse(BaseModel):
    id: str
    conversation_id: str
    role: Literal["user", "assistant"]
    content: str
    created_at: datetime


class ConversationCreate(BaseModel):
    title: str | None = Field(
        default=None,
        max_length=150,
    )


class ConversationResponse(BaseModel):
    id: str
    title: str
    created_at: datetime
    updated_at: datetime


class ConversationDetailResponse(ConversationResponse):
    messages: list[MessageResponse] = Field(
        default_factory=list
    )


class ChatResponse(BaseModel):
    conversation_id: str
    message: MessageResponse
    assistant_message: MessageResponse


class ConversationListResponse(BaseModel):
    conversations: list[ConversationResponse]
    total: int


class ConversationHistoryResponse(BaseModel):
    conversation_id: str
    messages: list[MessageResponse]
    total: int
