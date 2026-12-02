
from datetime import datetime, timezone
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, status

from app.api.dependencies.auth import get_current_user
from app.repositories.profile_repository import profile_repository
from app.schemas.profile import ProfileResponse, ProfileUpdateRequest
from app.services.voice_context_cache import voice_context_cache

router = APIRouter(prefix="/profile", tags=["User Profile"])


def serialize_profile(profile: dict[str, Any]) -> ProfileResponse:
    return ProfileResponse(
        id=str(profile["_id"]),
        user_id=profile["user_id"],
        bio=profile.get("bio"),
        preferred_language=profile.get("preferred_language", "en"),
        timezone=profile.get("timezone", "Asia/Kolkata"),
        created_at=profile["created_at"],
        updated_at=profile["updated_at"],
    )


@router.get(
    "/me",
    response_model=ProfileResponse,
)
async def get_my_profile(
    current_user: dict[str, Any] = Depends(get_current_user),
):
    """Retrieve the authenticated user's profile."""

    user_id = str(current_user["_id"])

    profile = await profile_repository.get_by_user_id(user_id)

    if profile is None:
        profile = await profile_repository.create_profile(
            user_id=user_id,
        )

    return serialize_profile(profile)


@router.patch(
    "/me",
    response_model=ProfileResponse,
)
async def update_my_profile(
    payload: ProfileUpdateRequest,
    current_user: dict[str, Any] = Depends(get_current_user),
):
    """Update the authenticated user's profile."""

    user_id = str(current_user["_id"])

    updates = payload.model_dump(exclude_unset=True)

    if not updates:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="At least one profile field must be provided.",
        )

    updates["updated_at"] = datetime.now(timezone.utc)

    profile = await profile_repository.update_profile(
        user_id=user_id,
        updates=updates,
    )

    if profile is None:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Unable to update user profile.",
        )

    voice_context_cache.invalidate(user_id)
    return serialize_profile(profile)
