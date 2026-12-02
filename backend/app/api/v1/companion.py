
from datetime import datetime, timezone
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, status

from app.api.dependencies.auth import get_current_user
from app.repositories.companion_repository import companion_repository
from app.schemas.companion import (
    CompanionResponse,
    CompanionUpdateRequest,
)


router = APIRouter(prefix="/companion", tags=["AI Companion"])


def serialize_companion(
    companion: dict[str, Any],
) -> CompanionResponse:
    return CompanionResponse(
        id=str(companion["_id"]),
        user_id=companion["user_id"],
        name=companion["name"],
        personality=companion["personality"],
        communication_style=companion["communication_style"],
        preferred_language=companion["preferred_language"],
        voice_id=companion.get("voice_id"),
        avatar_id=companion.get("avatar_id"),
        custom_instructions=companion.get("custom_instructions"),
        created_at=companion["created_at"],
        updated_at=companion["updated_at"],
    )


@router.get(
    "/me",
    response_model=CompanionResponse,
)
async def get_my_companion(
    current_user: dict[str, Any] = Depends(get_current_user),
):
    """Retrieve or initialize the authenticated user's AI companion."""

    user_id = str(current_user["_id"])

    companion = await companion_repository.get_by_user_id(user_id)

    if companion is None:
        companion = await companion_repository.create_companion(
            user_id=user_id,
        )

    return serialize_companion(companion)


@router.patch(
    "/me",
    response_model=CompanionResponse,
)
async def update_my_companion(
    payload: CompanionUpdateRequest,
    current_user: dict[str, Any] = Depends(get_current_user),
):
    """Update the authenticated user's companion configuration."""

    user_id = str(current_user["_id"])

    updates = payload.model_dump(exclude_unset=True)

    if not updates:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="At least one companion field must be provided.",
        )

    companion = await companion_repository.get_by_user_id(user_id)

    if companion is None:
        companion = await companion_repository.create_companion(
            user_id=user_id,
        )

    updates["updated_at"] = datetime.now(timezone.utc)

    updated_companion = await companion_repository.update_companion(
        user_id=user_id,
        updates=updates,
    )

    if updated_companion is None:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Unable to update companion configuration.",
        )

    return serialize_companion(updated_companion)
