
from datetime import datetime, timezone
from typing import Any

from app.db.factory import get_document_repository
from app.db.repositories import DocumentRepository


class ProfileRepository:
    """Database-independent repository for user profiles."""

    COLLECTION_NAME = "user_profiles"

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
    def _normalize_profile(
        profile: dict[str, Any] | None,
    ) -> dict[str, Any] | None:
        if profile is None:
            return None

        result = dict(profile)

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

        return self._normalize_profile(result)

    async def create_profile(
        self,
        user_id: str,
        bio: str | None = None,
        preferred_language: str = "en",
        timezone_name: str = "Asia/Kolkata",
    ) -> dict[str, Any]:
        now = datetime.now(timezone.utc)

        profile = {
            "user_id": user_id,
            "bio": bio,
            "preferred_language": preferred_language,
            "timezone": timezone_name,
            "created_at": now,
            "updated_at": now,
        }

        result = await self._get_repository().insert_one(
            self.COLLECTION_NAME,
            profile,
        )

        normalized = self._normalize_profile(result)

        if normalized is None:
            raise RuntimeError("Profile creation returned no record.")

        return normalized

    async def update_profile(
        self,
        user_id: str,
        updates: dict[str, Any],
    ) -> dict[str, Any] | None:
        if not updates:
            return await self.get_by_user_id(user_id)

        safe_updates = dict(updates)
        safe_updates["updated_at"] = datetime.now(timezone.utc)

        result = await self._get_repository().update_one(
            self.COLLECTION_NAME,
            {"user_id": user_id},
            safe_updates,
            upsert=True,
        )

        return self._normalize_profile(result)


profile_repository = ProfileRepository()
