
from datetime import timedelta
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, status

from app.api.dependencies.auth import get_current_user
from app.core.config import settings
from app.core.security import (
    create_access_token,
    hash_password,
    verify_password,
)
from app.repositories.user_repository import user_repository
from app.schemas.auth import (
    AuthTokenResponse,
    UserLoginRequest,
    UserRegisterRequest,
    UserResponse,
)


router = APIRouter(prefix="/auth", tags=["Authentication"])


def serialize_user(user: dict[str, Any]) -> UserResponse:
    """Convert a MongoDB user document into a safe API response."""
    return UserResponse(
        id=str(user["_id"]),
        email=user["email"],
        display_name=user["display_name"],
        is_active=user["is_active"],
        created_at=user["created_at"],
    )


def build_auth_response(user: dict[str, Any]) -> AuthTokenResponse:
    """Generate a JWT and construct the authentication response."""
    token = create_access_token(
        subject=str(user["_id"]),
        expires_delta=timedelta(
            minutes=settings.access_token_expire_minutes
        ),
    )

    return AuthTokenResponse(
        access_token=token,
        expires_in=settings.access_token_expire_minutes * 60,
        user=serialize_user(user),
    )


@router.post(
    "/register",
    response_model=AuthTokenResponse,
    status_code=status.HTTP_201_CREATED,
)
async def register(payload: UserRegisterRequest):
    """Register a new VoiceSense AI user."""

    existing_user = await user_repository.get_by_email(str(payload.email))

    if existing_user is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="An account with this email already exists.",
        )

    password_hash = hash_password(payload.password)

    try:
        user = await user_repository.create_user(
            email=str(payload.email),
            display_name=payload.display_name,
            password_hash=password_hash,
        )
    except ValueError:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="An account with this email already exists.",
        )

    return build_auth_response(user)


@router.post(
    "/login",
    response_model=AuthTokenResponse,
)
async def login(payload: UserLoginRequest):
    """Authenticate an existing user."""

    user = await user_repository.get_by_email(str(payload.email))

    if user is None or not verify_password(
        payload.password,
        user.get("password_hash", ""),
    ):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid email or password.",
            headers={"WWW-Authenticate": "Bearer"},
        )

    if not user.get("is_active", False):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="This account is inactive.",
        )

    await user_repository.update_last_login(str(user["_id"]))

    return build_auth_response(user)


@router.get(
    "/me",
    response_model=UserResponse,
)
async def get_me(
    current_user: dict[str, Any] = Depends(get_current_user),
):
    """Return the currently authenticated user's profile."""

    return serialize_user(current_user)
