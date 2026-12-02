
from datetime import datetime, timezone
from typing import Any

from app.db.factory import get_document_repository
from app.db.repositories import DocumentRepository


class CompanionRepository:
    """Database-independent repository for AI companions."""

    COLLECTION_NAME = "companions"

    def __init__(
        self,
        document_repository: DocumentRepository | None = None,
    ) -> None:
        self._document_repository = document_repository

    def _get_repository(self) -> DocumentRepository:
        if self._document_repository is not None:
            return self._document_repository

        return get_document_repository()

    @staticmethod
    def _normalize_companion(
        companion: dict[str, Any] | None,
    ) -> dict[str, Any] | None:
        if companion is None:
            return None

        result = dict(companion)

        if "id" in result and "_id" not in result:
            result["_id"] = result.pop("id")

        return result

    async def get_by_user_id(
        self,
        user_id: str,
    ) -> dict[str, Any] | None:
        result = await self._get_repository().get_one(
            self.COLLECTION_NAME,
            {"user_id": user_id},
        )

        return self._normalize_companion(result)

    async def create_companion(
        self,
        user_id: str,
        name: str = "VoiceSense",
        personality: str = "Friendly",
        communication_style: str = "Casual",
        preferred_language: str = "en",
        voice_id: str | None = None,
        avatar_id: str | None = None,
        custom_instructions: str | None = None,
    ) -> dict[str, Any]:
        now = datetime.now(timezone.utc)

        companion = {
            "user_id": user_id,
            "name": name,
            "personality": personality,
            "communication_style": communication_style,
            "preferred_language": preferred_language,
            "voice_id": voice_id,
            "avatar_id": avatar_id,
            "custom_instructions": custom_instructions,
            "created_at": now,
            "updated_at": now,
        }

        result = await self._get_repository().insert_one(
            self.COLLECTION_NAME,
            companion,
        )

        normalized = self._normalize_companion(result)

        if normalized is None:
            raise RuntimeError("Companion creation returned no record.")

        return normalized

    async def update_companion(
        self,
        user_id: str,
        updates: dict[str, Any],
    ) -> dict[str, Any] | None:
        if not updates:
            return await self.get_by_user_id(user_id)

        safe_updates = dict(updates)

        safe_updates.pop("user_id", None)
        safe_updates.pop("_id", None)
        safe_updates.pop("id", None)
        safe_updates.pop("created_at", None)

        safe_updates["updated_at"] = datetime.now(timezone.utc)

        result = await self._get_repository().update_one(
            self.COLLECTION_NAME,
            {"user_id": user_id},
            safe_updates,
            upsert=True,
        )

        return self._normalize_companion(result)


companion_repository = CompanionRepository()
