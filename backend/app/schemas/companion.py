
from datetime import datetime
from typing import Optional

from pydantic import BaseModel, ConfigDict, Field


class CompanionUpdateRequest(BaseModel):
    name: Optional[str] = Field(
        default=None,
        min_length=2,
        max_length=50,
    )

    personality: Optional[str] = Field(
        default=None,
        max_length=100,
    )

    communication_style: Optional[str] = Field(
        default=None,
        max_length=100,
    )

    preferred_language: Optional[str] = Field(
        default=None,
        min_length=2,
        max_length=10,
    )

    voice_id: Optional[str] = Field(
        default=None,
        max_length=100,
    )

    avatar_id: Optional[str] = Field(
        default=None,
        max_length=100,
    )

    custom_instructions: Optional[str] = Field(
        default=None,
        max_length=2000,
    )


class CompanionResponse(BaseModel):
    id: str
    user_id: str
    name: str
    personality: str
    communication_style: str
    preferred_language: str
    voice_id: Optional[str] = None
    avatar_id: Optional[str] = None
    custom_instructions: Optional[str] = None
    created_at: datetime
    updated_at: datetime

    model_config = ConfigDict(from_attributes=True)
