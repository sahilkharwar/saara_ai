
import hashlib
import secrets
from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, Field

from app.api.dependencies.auth import get_current_user
from app.repositories.conversation_repository import (
    DAILY_VOICE_LIMIT_DETAIL,
    conversation_repository,
)
from app.repositories.voice_session_repository import (
    voice_session_repository,
)

router = APIRouter(
    prefix="/voice",
    tags=["Voice Sessions"],
)

TICKET_TTL_SECONDS = 60


class VoiceSessionTicketRequest(BaseModel):
    conversation_id: str = Field(min_length=1, max_length=100)


@router.get(
    "/daily-usage",
    summary="Get the authenticated user's remaining daily voice time",
)
async def get_daily_voice_usage(
    current_user: dict = Depends(get_current_user),
):
    user_id = current_user.get("_id") or current_user.get("id")

    if user_id is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid authenticated user.",
        )

    is_limit_reached, remaining_seconds = (
        await conversation_repository.get_daily_usage_status(str(user_id))
    )
    return {
        "is_limit_reached": is_limit_reached,
        "remaining_seconds": remaining_seconds,
    }


@router.post(
    "/session-ticket",
    summary="Create a short-lived live voice session ticket",
)
async def create_voice_session_ticket(
    request: VoiceSessionTicketRequest,
    current_user: dict = Depends(get_current_user),
):
    """Issue a single-use ticket for an authenticated voice session."""

    user_id = current_user.get("_id") or current_user.get("id")

    if user_id is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid authenticated user.",
        )

    user_id = str(user_id)

    is_limit_reached, _ = (
        await conversation_repository.get_daily_usage_status(user_id)
    )
    if is_limit_reached:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=DAILY_VOICE_LIMIT_DETAIL,
        )

    conversation = await conversation_repository.get_conversation(
        conversation_id=request.conversation_id,
        user_id=user_id,
    )

    if conversation is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Conversation not found.",
        )

    # Generate a random opaque ticket. Store only its SHA-256 hash.
    raw_ticket = secrets.token_urlsafe(32)
    token_hash = hashlib.sha256(
        raw_ticket.encode("utf-8")
    ).hexdigest()

    expires_at = datetime.now(timezone.utc) + timedelta(
        seconds=TICKET_TTL_SECONDS
    )

    await voice_session_repository.create_ticket(
        token_hash=token_hash,
        user_id=user_id,
        conversation_id=request.conversation_id,
        expires_at=expires_at,
    )

    return {
        "ticket": raw_ticket,
        "token_type": "VoiceSession",
        "expires_in": TICKET_TTL_SECONDS,
        "conversation_id": request.conversation_id,
    }
