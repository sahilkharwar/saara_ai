import unicodedata
from typing import Any

from app.db.factory import get_document_repository
from app.repositories.memory_repository import memory_repository
from app.services.voice_context_cache import voice_context_cache


class MemoryService:
    """Consent-aware persistent memory operations for Saara."""

    MAX_MEMORY_LENGTH = 1000

    ALLOWED_CATEGORIES = {
        "personal",
        "preference",
        "goal",
        "work",
        "education",
        "general",
    }

    CONSENT_COLLECTION = "consent_records"
    MEMORY_PURPOSE = "long_term_memory"

    def __init__(self, repository=None):
        self.repository = repository or memory_repository

    async def has_memory_consent(self, user_id: str) -> bool:
        """Check persisted long-term memory consent."""
        record = await get_document_repository().get_one(
            self.CONSENT_COLLECTION,
            {
                "user_id": str(user_id),
                "purpose": self.MEMORY_PURPOSE,
            },
        )

        return bool(
            record
            and (
                record.get("granted") is True
                or record.get("status") == "granted"
            )
        )

    def _validate_content(self, content: str) -> str:
        content = content.strip()

        if not content:
            raise ValueError("Memory content cannot be empty.")

        if len(content) > self.MAX_MEMORY_LENGTH:
            raise ValueError("Memory exceeds the maximum length.")

        return content

    def _normalize_category(self, category: str) -> str:
        return (
            category
            if category in self.ALLOWED_CATEGORIES
            else "general"
        )

    async def save_memory(
        self,
        user_id: str,
        content: str,
        category: str = "general",
        consent: bool = False,
    ) -> dict[str, Any]:
        """Save an explicitly provided and approved memory."""
        if not await self.has_memory_consent(user_id):
            raise PermissionError("Memory consent is required.")

        content = self._validate_content(content)
        category = self._normalize_category(category)

        memory = await self.repository.create_memory(
            user_id=user_id,
            content=content,
            category=category,
            source="user",
        )
        voice_context_cache.invalidate(user_id, "memory")
        return memory

    async def save_extracted_memory(
        self,
        user_id: str,
        content: str,
        category: str = "general",
        evidence: Any = None,
        confidence: float | None = None,
    ) -> dict[str, Any]:
        """Persist automatically extracted details after explicit consent."""
        if not await self.has_memory_consent(user_id):
            raise PermissionError("Memory consent is required.")

        content = self._validate_content(content)
        category = self._normalize_category(category)

        if confidence is not None and not 0 <= confidence <= 1:
            raise ValueError("Confidence must be between 0 and 1.")

        evidence_data = dict(evidence or {})
        evidence_data["source"] = "conversation"
        evidence_data["capture_method"] = "automatic_extraction"

        memory = await self.repository.create_memory(
            user_id=user_id,
            content=content,
            category=category,
            source="conversation",
            evidence=evidence_data,
            confidence=confidence,
        )
        voice_context_cache.invalidate(user_id, "memory")
        return memory

    async def propose_memory(
        self,
        user_id: str,
        content: str,
        category: str = "general",
        source: str = "conversation",
        evidence: Any = None,
        confidence: float | None = None,
    ) -> dict[str, Any]:
        """Create a proposed memory that requires user approval."""
        if not await self.has_memory_consent(user_id):
            raise PermissionError("Memory consent is required.")

        content = self._validate_content(content)
        category = self._normalize_category(category)

        if confidence is not None and not 0 <= confidence <= 1:
            raise ValueError("Confidence must be between 0 and 1.")

        return await self.repository.create_proposed_memory(
            user_id=user_id,
            content=content,
            category=category,
            source=source,
            evidence=evidence,
            confidence=confidence,
        )

    async def get_memories(
        self,
        user_id: str,
        limit: int = 10,
    ):
        """Retrieve approved memories only."""
        return await self.repository.search_memories(
            user_id=user_id,
            limit=min(max(limit, 1), 30),
        )

    async def get_proposed_memories(
        self,
        user_id: str,
        limit: int = 50,
    ):
        """Retrieve pending memories belonging to this user."""
        return await self.repository.list_proposed_memories(
            user_id=user_id,
            limit=min(max(limit, 1), 100),
        )

    @staticmethod
    def normalize_memory_content(content: str) -> str:
        """Normalize content for conservative exact duplicate detection."""
        normalized = unicodedata.normalize("NFKC", content).casefold()
        normalized = "".join(
            character
            if unicodedata.category(character)[0] in {"L", "M", "N"}
            else " "
            for character in normalized
        )
        return " ".join(normalized.split())

    async def has_existing_memory(
        self,
        user_id: str,
        content: str,
    ) -> bool:
        """Check active approved/pending memories for this user's duplicate."""
        normalized = self.normalize_memory_content(content)
        if not normalized:
            return False

        # Paginate so older memories are not missed when a user has many.
        page_size = 100
        skip = 0

        while True:
            memories, total = await self.repository.list_memories(
                user_id=user_id,
                skip=skip,
                limit=page_size,
            )

            for memory in memories:
                approval_state = (
                    memory.get("consent_status")
                    or memory.get("approval_status")
                )

                # Rejected proposals may be reconsidered later.
                if approval_state in {"rejected", "revoked"}:
                    continue

                existing_content = memory.get("content")
                if not isinstance(existing_content, str):
                    continue

                if self.normalize_memory_content(existing_content) == normalized:
                    return True

            if not memories or skip + len(memories) >= total:
                break

            skip += len(memories)

        return False

    async def review_proposed_memory(
        self,
        user_id: str,
        memory_id: str,
        decision: str,
    ):
        """Approve or reject a proposed memory."""
        decision = decision.strip().lower()

        if decision not in {"approved", "rejected"}:
            raise ValueError(
                "Decision must be 'approved' or 'rejected'."
            )

        # A user may reject a proposal after revoking consent,
        # but cannot approve new persistent memories without consent.
        if decision == "approved":
            if not await self.has_memory_consent(user_id):
                raise PermissionError("Memory consent is required.")

        memory = await self.repository.review_memory(
            user_id=user_id,
            memory_id=memory_id,
            decision=decision,
        )
        if memory is not None:
            voice_context_cache.invalidate(user_id, "memory")
        return memory

    async def build_memory_context(
        self,
        user_id: str,
        limit: int = 10,
    ) -> str:
        """Build the prompt context from approved memories."""
        memories = await self.get_memories(user_id, limit)

        if not memories:
            return ""

        lines = [
            "Relevant information explicitly saved by the user:"
        ]

        for memory in memories:
            content = str(memory.get("content", "")).strip()

            if content:
                lines.append(f"- {content}")

        return "\n".join(lines)

    async def build_consented_memory_context(
        self,
        user_id: str,
        limit: int = 10,
    ) -> str:
        """Never inject persistent memories without active consent."""
        if not await self.has_memory_consent(user_id):
            return ""

        return await self.build_memory_context(
            user_id=user_id,
            limit=limit,
        )

    async def delete_memory(
        self,
        user_id: str,
        memory_id: str,
    ) -> bool:
        deleted = await self.repository.delete_memory(
            user_id=user_id,
            memory_id=memory_id,
        )
        if deleted:
            voice_context_cache.invalidate(user_id, "memory")
        return deleted


memory_service = MemoryService()