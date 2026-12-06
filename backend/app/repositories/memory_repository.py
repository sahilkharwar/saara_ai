from datetime import datetime, timezone
from typing import Any

from bson import ObjectId

from app.core.config import settings
from app.db.factory import get_document_repository
from app.db.repositories import DocumentRepository


class MemoryRepository:
    """Database-independent repository for user memories.

    MongoDB keeps the original simple memory document shape.
    Supabase maps the public memory API onto the existing structured
    memories table.
    """

    COLLECTION_NAME = "memories"
    SUPABASE_APPROVAL_STATES = {"proposed", "approved", "rejected", "revoked"}
    SUPABASE_MEMORY_STATUSES = {
        "active", "superseded", "expired", "deleted", "disputed"
    }

    def __init__(
        self,
        document_repository: DocumentRepository | None = None,
        database_provider: str | None = None,
    ) -> None:
        self._document_repository = document_repository
        self.database_provider = (
            database_provider or settings.database_provider
        )

    def _get_repository(self) -> DocumentRepository:
        if self._document_repository is not None:
            return self._document_repository
        return get_document_repository()

    def _id_filter(self, value: str) -> dict[str, Any] | None:
        """Build a database-specific ID filter."""
        if self.database_provider == "mongodb":
            if not ObjectId.is_valid(value):
                return None
            return {"_id": ObjectId(value)}
        return {"id": value}

    def _serialize(self, document: dict[str, Any]) -> dict[str, Any]:
        """Normalize IDs and expose a consistent API memory shape."""
        result = dict(document)

        identifier = result.pop("_id", None)
        if identifier is None:
            identifier = result.get("id")
        if identifier is None:
            raise ValueError("Memory document is missing its ID.")

        result["id"] = str(identifier)

        if self.database_provider != "mongodb":
            result["content"] = (
                result.get("user_meaning")
                or result.get("event_summary")
                or ""
            )
            result["category"] = result.get("memory_type") or "general"
            result["updated_at"] = (
                result.get("updated_at")
                or result.get("last_seen")
                or result.get("created_at")
            )
            result["source"] = (
                (result.get("evidence") or {}).get("source", "conversation")
                if isinstance(result.get("evidence"), dict)
                else "conversation"
            )

        return result

    def _active_filters(self, user_id: str) -> dict[str, Any]:
        if self.database_provider == "mongodb":
            return {"user_id": str(user_id), "is_active": True}

        # Only approved memories may enter the assistant's prompt context.
        return {
            "user_id": str(user_id),
            "consent_status": "approved",
            "approved": True,
            "status": "active",
            "visibility": False,
        }

    async def create_memory(
        self,
        user_id: str,
        content: str,
        category: str = "general",
        source: str = "user",
        evidence: dict[str, Any] | None = None,
        confidence: float | None = None,
    ) -> dict[str, Any]:
        """Create an approved memory after the required consent check."""
        if confidence is not None and not 0 <= confidence <= 1:
            raise ValueError("Memory confidence must be between 0 and 1.")

        return await self._create(
            user_id=user_id,
            content=content,
            category=category,
            source=source,
            approval_state="approved",
            evidence=evidence,
            confidence=confidence,
        )

    async def create_proposed_memory(
        self,
        user_id: str,
        content: str,
        category: str = "general",
        source: str = "conversation",
        evidence: dict[str, Any] | None = None,
        confidence: float | None = None,
    ) -> dict[str, Any]:
        """Create a candidate memory that cannot be retrieved until approved."""
        if confidence is not None and not 0 <= confidence <= 1:
            raise ValueError("Memory confidence must be between 0 and 1.")

        return await self._create(
            user_id=user_id,
            content=content,
            category=category,
            source=source,
            approval_state="proposed",
            evidence=evidence,
            confidence=confidence,
        )

    async def _create(
        self,
        user_id: str,
        content: str,
        category: str,
        source: str,
        approval_state: str,
        evidence: dict[str, Any] | None = None,
        confidence: float | None = None,
    ) -> dict[str, Any]:
        now = datetime.now(timezone.utc)
        content = content.strip()
        if not content:
            raise ValueError("Memory content cannot be empty.")

        if approval_state not in self.SUPABASE_APPROVAL_STATES:
            raise ValueError("Unsupported memory approval state.")

        if self.database_provider == "mongodb":
            document = {
                "user_id": str(user_id),
                "content": content,
                "category": category,
                "source": source,
                "approval_status": approval_state,
                "approved": approval_state == "approved",
                "is_active": True,
                "created_at": now,
                "updated_at": now,
            }
        else:
            evidence_data = dict(evidence or {})
            evidence_data.setdefault("source", source)
            evidence_data.setdefault(
                "capture_method",
                "explicit_user_save"
                if approval_state == "approved"
                else "automatic_extraction",
            )

            document = {
                "user_id": str(user_id),
                "memory_type": category,
                "event_summary": content,
                "user_meaning": content,
                "consent_status": approval_state,
                "approved": approval_state == "approved",
                "visibility": False,
                "status": "active",
                "evidence": evidence_data,
                "first_seen": now,
                "last_seen": now,
                "valid_from": now,
                "created_at": now,
                "updated_at": now,
            }
            if approval_state == "approved":
                document["last_confirmed"] = now
            if confidence is not None:
                document["confidence"] = confidence

        saved = await self._get_repository().insert_one(
            self.COLLECTION_NAME,
            document,
        )
        return self._serialize(saved)

    async def get_memory(
        self,
        user_id: str,
        memory_id: str,
    ) -> dict[str, Any] | None:
        filters = self._id_filter(memory_id)
        if filters is None:
            return None
        filters.update(self._active_filters(user_id))
        document = await self._get_repository().get_one(
            self.COLLECTION_NAME,
            filters,
        )
        return self._serialize(document) if document else None

    async def list_memories(
        self,
        user_id: str,
        skip: int = 0,
        limit: int = 50,
    ) -> tuple[list[dict[str, Any]], int]:
        # Return active records for the owner's review UI, including proposed
        # and rejected candidates. This method is not used for prompt retrieval.
        filters = (
            {"user_id": str(user_id), "is_active": True}
            if self.database_provider == "mongodb"
            else {"user_id": str(user_id), "status": "active"}
        )

        documents, total = await self._get_repository().find_many(
            self.COLLECTION_NAME,
            filters,
            skip=skip,
            limit=limit,
            sort_by="updated_at",
            descending=True,
        )
        return [self._serialize(doc) for doc in documents], total

    async def list_proposed_memories(
        self,
        user_id: str,
        skip: int = 0,
        limit: int = 50,
    ) -> tuple[list[dict[str, Any]], int]:
        filters = (
            {
                "user_id": str(user_id),
                "is_active": True,
                "approval_status": "proposed",
            }
            if self.database_provider == "mongodb"
            else {
                "user_id": str(user_id),
                "status": "active",
                "consent_status": "proposed",
                "approved": False,
            }
        )
        documents, total = await self._get_repository().find_many(
            self.COLLECTION_NAME,
            filters,
            skip=skip,
            limit=limit,
            sort_by="updated_at",
            descending=True,
        )
        return [self._serialize(doc) for doc in documents], total

    async def review_memory(
        self,
        user_id: str,
        memory_id: str,
        decision: str,
    ) -> dict[str, Any] | None:
        """Approve or reject an owned proposed memory."""
        if decision not in {"approved", "rejected"}:
            raise ValueError("Decision must be 'approved' or 'rejected'.")

        filters = self._id_filter(memory_id)
        if filters is None:
            return None

        now = datetime.now(timezone.utc)
        if self.database_provider == "mongodb":
            filters.update({
                "user_id": str(user_id),
                "is_active": True,
                "approval_status": "proposed",
            })
            updates = {
                "approval_status": decision,
                "approved": decision == "approved",
                "updated_at": now,
            }
        else:
            filters.update({
                "user_id": str(user_id),
                "status": "active",
                "consent_status": "proposed",
                "approved": False,
            })
            updates = {
                "consent_status": decision,
                "approved": decision == "approved",
                "updated_at": now,
            }
            if decision == "approved":
                updates["last_confirmed"] = now

        updated = await self._get_repository().update_one(
            self.COLLECTION_NAME,
            filters,
            updates,
        )
        return self._serialize(updated) if updated else None

    async def search_memories(
        self,
        user_id: str,
        categories: list[str] | None = None,
        limit: int = 10,
    ) -> list[dict[str, Any]]:
        filters = self._active_filters(user_id)

        if categories:
            if self.database_provider == "mongodb":
                filters["category"] = {"$in": categories}
            elif len(categories) == 1:
                filters["memory_type"] = categories[0]
            else:
                documents, _ = await self._get_repository().find_many(
                    self.COLLECTION_NAME,
                    self._active_filters(user_id),
                    skip=0,
                    limit=min(max(limit * 5, 50), 500),
                    sort_by="updated_at",
                    descending=True,
                )
                serialized = [self._serialize(doc) for doc in documents]
                return [
                    item for item in serialized
                    if item.get("category") in categories
                ][:limit]

        documents, _ = await self._get_repository().find_many(
            self.COLLECTION_NAME,
            filters,
            skip=0,
            limit=limit,
            sort_by="updated_at",
            descending=True,
        )
        return [self._serialize(doc) for doc in documents]

    async def update_memory(
        self,
        user_id: str,
        memory_id: str,
        updates: dict[str, Any],
    ) -> dict[str, Any] | None:
        filters = self._id_filter(memory_id)
        if filters is None:
            return None

        if self.database_provider == "mongodb":
            allowed_updates = {
                key: value for key, value in updates.items()
                if key in {"content", "category"}
            }
        else:
            allowed_updates = {}
            if "content" in updates:
                content = str(updates["content"]).strip()
                if not content:
                    raise ValueError("Memory content cannot be empty.")
                allowed_updates["user_meaning"] = content
                allowed_updates["event_summary"] = content
            if "category" in updates:
                allowed_updates["memory_type"] = updates["category"]

        if "content" in updates and self.database_provider == "mongodb":
            content = str(updates["content"]).strip()
            if not content:
                raise ValueError("Memory content cannot be empty.")
            allowed_updates["content"] = content

        if not allowed_updates:
            return await self.get_memory(user_id, memory_id)

        allowed_updates["updated_at"] = datetime.now(timezone.utc)
        filters.update(
            self._active_filters(user_id)
            if self.database_provider == "mongodb"
            else {"user_id": str(user_id), "status": "active"}
        )
        updated = await self._get_repository().update_one(
            self.COLLECTION_NAME,
            filters,
            allowed_updates,
        )
        return self._serialize(updated) if updated else None

    async def delete_memory(
        self,
        user_id: str,
        memory_id: str,
    ) -> bool:
        filters = self._id_filter(memory_id)
        if filters is None:
            return False

        filters.update(
            {"user_id": str(user_id), "is_active": True}
            if self.database_provider == "mongodb"
            else {"user_id": str(user_id), "status": "active"}
        )

        if self.database_provider == "mongodb":
            return await self._get_repository().delete_one(
                self.COLLECTION_NAME,
                filters,
            )

        deleted = await self._get_repository().update_one(
            self.COLLECTION_NAME,
            filters,
            {
                "status": "deleted",
                "consent_status": "revoked",
                "approved": False,
                "visibility": False,
                "updated_at": datetime.now(timezone.utc),
            },
        )
        return bool(deleted)

    async def archive_duplicate(
        self,
        user_id: str,
        memory_id: str,
        expected_content: str,
        content_field: str,
    ) -> bool:
        """Safely archive an active duplicate without deleting its record."""
        filters = self._id_filter(memory_id)
        if filters is None:
            return False

        if self.database_provider == "mongodb":
            if content_field != "content":
                raise ValueError("Invalid MongoDB memory content field.")
            filters.update({
                "user_id": str(user_id),
                "is_active": True,
                "content": expected_content,
            })
            updates = {
                "is_active": False,
                "updated_at": datetime.now(timezone.utc),
            }
        else:
            if content_field not in {"user_meaning", "event_summary"}:
                raise ValueError("Invalid Supabase memory content field.")
            filters.update({
                "user_id": str(user_id),
                "status": "active",
                content_field: expected_content,
            })
            updates = {
                "status": "superseded",
                "visibility": False,
                "updated_at": datetime.now(timezone.utc),
            }

        archived = await self._get_repository().update_one(
            self.COLLECTION_NAME,
            filters,
            updates,
        )
        return bool(archived)


memory_repository = MemoryRepository()
