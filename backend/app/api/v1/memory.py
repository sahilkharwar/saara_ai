
from datetime import datetime, timezone
from typing import Any, Literal

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, Field

from app.api.dependencies.auth import get_current_user
from app.db.factory import get_document_repository
from app.repositories.memory_repository import memory_repository
from app.services.memory_service import memory_service
from app.services.voice_context_cache import voice_context_cache

router = APIRouter(prefix="/memory", tags=["Saara Memory"])

CONSENT_COLLECTION = "consent_records"
MEMORY_PURPOSE = "long_term_memory"

MemoryCategory = Literal[
    "personal",
    "preference",
    "goal",
    "work",
    "education",
    "general",
]


class MemoryCreateRequest(BaseModel):
    content: str = Field(min_length=1, max_length=1000)
    category: MemoryCategory = "general"


class MemoryUpdateRequest(BaseModel):
    content: str | None = Field(default=None, min_length=1, max_length=1000)
    category: MemoryCategory | None = None


class MemoryConsentRequest(BaseModel):
    granted: bool


class MemoryReviewRequest(BaseModel):
    decision: Literal["approved", "rejected"]


class MemoryResponse(BaseModel):
    id: str
    content: str
    category: str
    created_at: datetime
    updated_at: datetime


class MemoryListResponse(BaseModel):
    memories: list[MemoryResponse]
    total: int


class MemoryConsentResponse(BaseModel):
    granted: bool
    decided: bool
    updated_at: datetime


def serialize_memory(memory: dict[str, Any]) -> MemoryResponse:
    """Serialize the normalized repository document."""
    memory_id = memory.get("id")

    if memory_id is None:
        memory_id = memory.get("_id")

    if memory_id is None:
        raise ValueError("Memory document is missing its ID.")

    return MemoryResponse(
        id=str(memory_id),
        content=memory["content"],
        category=memory.get("category", "general"),
        created_at=memory["created_at"],
        updated_at=memory["updated_at"],
    )


async def get_memory_consent_record(
    user_id: str,
) -> dict[str, Any] | None:
    return await get_document_repository().get_one(
        CONSENT_COLLECTION,
        {
            "user_id": str(user_id),
            "purpose": MEMORY_PURPOSE,
        },
    )


async def has_memory_consent(user_id: str) -> bool:
    record = await get_memory_consent_record(user_id)

    return bool(
        record
        and (
            record.get("granted") is True
            or record.get("status") == "granted"
        )
    )


@router.put("/consent", response_model=MemoryConsentResponse)
async def update_memory_consent(
    payload: MemoryConsentRequest,
    current_user: dict[str, Any] = Depends(get_current_user),
):
    user_id = str(current_user["_id"])
    now = datetime.now(timezone.utc)

    repository = get_document_repository()

    existing_record = await repository.get_one(
        CONSENT_COLLECTION,
        {
            "user_id": user_id,
            "purpose": MEMORY_PURPOSE,
        },
    )

    consent_data = {
        "user_id": user_id,
        "consent_type": "long_term_memory",
        "purpose": MEMORY_PURPOSE,
        "status": "granted" if payload.granted else "revoked",
        "policy_version": "1.0",
        "granted": payload.granted,
        "consented_at": (
            now
            if payload.granted
            else (
                existing_record.get("consented_at")
                if existing_record
                else None
            )
        ),
        "revoked_at": None if payload.granted else now,
        "metadata": (
            existing_record.get("metadata", {})
            if existing_record
            else {}
        ),
        "updated_at": now,
    }

    await repository.update_one(
        CONSENT_COLLECTION,
        {
            "user_id": user_id,
            "purpose": MEMORY_PURPOSE,
        },
        consent_data,
        upsert=True,
    )
    voice_context_cache.invalidate(user_id, "memory")

    return MemoryConsentResponse(
        granted=payload.granted,
        decided=True,
        updated_at=now,
    )


@router.get("/consent", response_model=MemoryConsentResponse)
async def get_memory_consent(
    current_user: dict[str, Any] = Depends(get_current_user),
):
    user_id = str(current_user["_id"])
    record = await get_memory_consent_record(user_id)

    is_granted = bool(
        record
        and (
            record.get("granted") is True
            or record.get("status") == "granted"
        )
    )

    return MemoryConsentResponse(
        granted=is_granted,
        decided=record is not None,
        updated_at=(
            record["updated_at"]
            if record and record.get("updated_at")
            else datetime.now(timezone.utc)
        ),
    )


@router.post(
    "",
    response_model=MemoryResponse,
    status_code=status.HTTP_201_CREATED,
)
async def create_memory(
    payload: MemoryCreateRequest,
    current_user: dict[str, Any] = Depends(get_current_user),
):
    user_id = str(current_user["_id"])

    if not await has_memory_consent(user_id):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Enable long-term memory consent before saving memories.",
        )

    try:
        memory = await memory_service.save_memory(
            user_id=user_id,
            content=payload.content,
            category=payload.category,
            consent=True,
        )
        return serialize_memory(memory)

    except PermissionError as error:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=str(error),
        ) from error

    except ValueError as error:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(error),
        ) from error


@router.get("", response_model=MemoryListResponse)
async def list_memories(
    current_user: dict[str, Any] = Depends(get_current_user),
):
    user_id = str(current_user["_id"])

    # Users can review and delete existing memories even after
    # revoking consent. Prompt retrieval remains consent-gated.
    memories, total = await memory_repository.list_memories(
        user_id=user_id,
        skip=0,
        limit=50,
    )

    return MemoryListResponse(
        memories=[serialize_memory(memory) for memory in memories],
        total=total,
    )


@router.get("/proposed", response_model=MemoryListResponse)
async def list_proposed_memories(
    current_user: dict[str, Any] = Depends(get_current_user),
):
    """List pending memory proposals belonging to the authenticated user."""
    user_id = str(current_user["_id"])

    memories, total = await memory_service.get_proposed_memories(
        user_id=user_id,
        limit=50,
    )

    return MemoryListResponse(
        memories=[serialize_memory(memory) for memory in memories],
        total=total,
    )


@router.post(
    "/proposed/{memory_id}/review",
    response_model=MemoryResponse,
)
async def review_proposed_memory(
    memory_id: str,
    payload: MemoryReviewRequest,
    current_user: dict[str, Any] = Depends(get_current_user),
):
    """Approve or reject an owned pending memory proposal."""
    user_id = str(current_user["_id"])

    try:
        memory = await memory_service.review_proposed_memory(
            user_id=user_id,
            memory_id=memory_id,
            decision=payload.decision,
        )

    except PermissionError as error:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=str(error),
        ) from error

    except ValueError as error:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(error),
        ) from error

    if memory is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Pending memory proposal not found.",
        )

    return serialize_memory(memory)


@router.put("/{memory_id}", response_model=MemoryResponse)
async def update_memory(
    memory_id: str,
    payload: MemoryUpdateRequest,
    current_user: dict[str, Any] = Depends(get_current_user),
):
    user_id = str(current_user["_id"])

    updates = payload.model_dump(
        exclude_unset=True,
        exclude_none=True,
    )

    if not updates:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Provide at least one memory field to update.",
        )

    try:
        memory = await memory_repository.update_memory(
            user_id=user_id,
            memory_id=memory_id,
            updates=updates,
        )

    except ValueError as error:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(error),
        ) from error

    if memory is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Memory not found.",
        )
    voice_context_cache.invalidate(user_id, "memory")

    return serialize_memory(memory)


@router.delete("/{memory_id}")
async def delete_memory(
    memory_id: str,
    current_user: dict[str, Any] = Depends(get_current_user),
):
    user_id = str(current_user["_id"])

    deleted = await memory_service.delete_memory(
        user_id=user_id,
        memory_id=memory_id,
    )

    if not deleted:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Memory not found.",
        )

    return {"message": "Memory deleted successfully."}
