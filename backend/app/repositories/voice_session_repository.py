
from datetime import datetime
from typing import Any

from app.core.config import settings
from app.db.supabase import supabase


class VoiceSessionRepository:
    """Repository for secure, single-use voice session tickets."""

    TABLE = "voice_session_tickets"
    CONSUME_FUNCTION = "consume_voice_session_ticket"

    def _get_client(self):
        if settings.database_provider != "supabase":
            raise RuntimeError(
                "Voice sessions require Supabase PostgreSQL."
            )

        return supabase.get_client()

    async def create_ticket(
        self,
        token_hash: str,
        user_id: str,
        conversation_id: str,
        expires_at: datetime,
    ) -> dict[str, Any]:
        """Store a hashed, conversation-bound session ticket."""

        if len(token_hash) != 64:
            raise ValueError("Invalid voice session token hash.")

        payload = {
            "token_hash": token_hash,
            "user_id": user_id,
            "conversation_id": conversation_id,
            "expires_at": expires_at.isoformat(),
        }

        response = await (
            self._get_client()
            .table(self.TABLE)
            .insert(payload)
            .execute()
        )

        if not response.data:
            raise RuntimeError(
                "Voice session ticket creation failed."
            )

        return response.data[0]

    async def consume_ticket(
        self,
        token_hash: str,
    ) -> dict[str, str] | None:
        """Atomically consume a valid, unused ticket."""

        if len(token_hash) != 64:
            return None

        response = await self._get_client().rpc(
            self.CONSUME_FUNCTION,
            {"p_token_hash": token_hash},
        ).execute()

        rows = response.data or []

        if not rows:
            return None

        if len(rows) != 1:
            raise RuntimeError(
                "Unexpected voice ticket consumption result."
            )

        return {
            "user_id": str(rows[0]["user_id"]),
            "conversation_id": str(rows[0]["conversation_id"]),
        }


voice_session_repository = VoiceSessionRepository()
