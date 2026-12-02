
from datetime import datetime, timezone
from typing import Any

from bson import ObjectId
from pymongo.errors import DuplicateKeyError

from app.core.config import settings
from app.db.factory import get_document_repository
from app.db.repositories import DocumentRepository


class UserRepository:
    """Database-independent repository for Saara users."""

    COLLECTION_NAME = "users"

    def __init__(
        self,
        document_repository: DocumentRepository | None = None,
        database_provider: str | None = None,
    ) -> None:
        # Optional injection allows independent database testing.
        self._document_repository = document_repository
        self.database_provider = (
            database_provider or settings.database_provider
        )

    def _get_repository(self) -> DocumentRepository:
        if self._document_repository is not None:
            return self._document_repository

        return get_document_repository()

    @staticmethod
    def _normalize_user(
        user: dict[str, Any] | None,
    ) -> dict[str, Any] | None:
        if user is None:
            return None

        result = dict(user)

        # Preserve the existing authentication contract.
        if "id" in result and "_id" not in result:
            result["_id"] = result.pop("id")

        return result

    def _user_id_filter(
        self,
        user_id: str,
    ) -> dict[str, Any] | None:
        if self.database_provider == "mongodb":
            if not ObjectId.is_valid(user_id):
                return None

            return {"_id": ObjectId(user_id)}

        return {"id": user_id}

    async def create_user(
        self,
        email: str,
        display_name: str,
        password_hash: str,
    ) -> dict[str, Any]:
        now = datetime.now(timezone.utc)

        user_document = {
            "email": email.strip().lower(),
            "display_name": display_name.strip(),
            "password_hash": password_hash,
            "is_active": True,
            "created_at": now,
            "updated_at": now,
        }

        try:
            result = await self._get_repository().insert_one(
                self.COLLECTION_NAME,
                user_document,
            )

        except Exception as exc:
            if (
                isinstance(exc, DuplicateKeyError)
                or getattr(exc, "code", None) == "23505"
            ):
                raise ValueError(
                    "An account with this email already exists."
                ) from exc

            raise

        normalized = self._normalize_user(result)

        if normalized is None:
            raise RuntimeError("User creation returned no record.")

        return normalized

    async def get_by_email(
        self,
        email: str,
    ) -> dict[str, Any] | None:
        result = await self._get_repository().get_one(
            self.COLLECTION_NAME,
            {"email": email.strip().lower()},
        )

        return self._normalize_user(result)

    async def get_by_id(
        self,
        user_id: str,
    ) -> dict[str, Any] | None:
        filters = self._user_id_filter(user_id)

        if filters is None:
            return None

        result = await self._get_repository().get_one(
            self.COLLECTION_NAME,
            filters,
        )

        return self._normalize_user(result)

    async def update_last_login(self, user_id: str) -> None:
        filters = self._user_id_filter(user_id)

        if filters is None:
            return

        await self._get_repository().update_one(
            self.COLLECTION_NAME,
            filters,
            {"last_login_at": datetime.now(timezone.utc)},
        )


user_repository = UserRepository()
