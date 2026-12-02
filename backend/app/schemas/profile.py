
from datetime import datetime
from typing import Optional

from pydantic import BaseModel, ConfigDict, Field


class ProfileUpdateRequest(BaseModel):
    bio: Optional[str] = Field(default=None, max_length=500)
    preferred_language: str = Field(default="en", min_length=2, max_length=10)
    timezone: str = Field(default="Asia/Kolkata", max_length=50)


class ProfileResponse(BaseModel):
    id: str
    user_id: str
    bio: Optional[str] = None
    preferred_language: str
    timezone: str
    created_at: datetime
    updated_at: datetime

    model_config = ConfigDict(from_attributes=True)
