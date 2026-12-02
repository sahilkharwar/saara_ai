
import asyncio
import logging
from datetime import datetime, timedelta, timezone
from typing import Any
from uuid import uuid4

from bson import ObjectId

from app.core.config import settings
from app.db.factory import get_document_repository
from app.db.repositories import DocumentRepository

logger = logging.getLogger(__name__)

DAILY_VOICE_LIMIT_DETAIL = (
    "Your 4-hour daily chat limit with Saara has ended. "
    "Come back tomorrow to continue."
)


class ConversationRepository:
    """Database-independent repository for conversations and messages."""

    CONVERSATIONS_COLLECTION = "conversations"
    MESSAGES_COLLECTION = "messages"
    DAILY_VOICE_USAGE_COLLECTION = "daily_voice_usage"
    DAILY_VOICE_LIMIT_SECONDS = 4 * 60 * 60
    USAGE_HEARTBEAT_INTERVAL_SECONDS = 15
    USAGE_HEARTBEAT_GRACE_SECONDS = 45

    def __init__(
        self,
        document_repository: DocumentRepository | None = None,
        database_provider: str | None = None,
    ) -> None:
        self._document_repository = document_repository
        self.database_provider = (
            database_provider or settings.database_provider
        )
        self._usage_heartbeat_tasks: dict[str, asyncio.Task] = {}

    def _get_repository(self) -> DocumentRepository:
        if self._document_repository is not None:
            return self._document_repository

        return get_document_repository()

    def _id_filter(self, value: str) -> dict[str, Any] | None:
        if self.database_provider == "mongodb":
            if not ObjectId.is_valid(value):
                return None
            return {"_id": ObjectId(value)}

        return {"id": value}

    def _reference_id(self, value: str) -> Any:
        if self.database_provider == "mongodb":
            if not ObjectId.is_valid(value):
                raise ValueError("Invalid conversation ID.")
            return ObjectId(value)

        return value

    @staticmethod
    def _serialize(document: dict[str, Any]) -> dict[str, Any]:
        result = dict(document)

        identifier = result.pop("_id", result.get("id"))
        result["id"] = str(identifier)

        if result.get("conversation_id") is not None:
            result["conversation_id"] = str(result["conversation_id"])

        return result

    @staticmethod
    def _parse_utc_datetime(value: Any) -> datetime | None:
        if value is None:
            return None

        if isinstance(value, str):
            try:
                value = datetime.fromisoformat(value.replace("Z", "+00:00"))
            except ValueError as exc:
                raise RuntimeError(
                    "Stored voice usage timestamp is invalid."
                ) from exc

        if not isinstance(value, datetime):
            raise RuntimeError("Stored voice usage timestamp is invalid.")

        if value.tzinfo is None:
            value = value.replace(tzinfo=timezone.utc)

        return value.astimezone(timezone.utc)

    async def get_daily_usage_status(
        self,
        user_id: str,
        *,
        now: datetime | None = None,
    ) -> tuple[bool, int]:
        """Return whether the UTC daily voice quota is exhausted and time left."""
        current_time = now or datetime.now(timezone.utc)
        if current_time.tzinfo is None:
            current_time = current_time.replace(tzinfo=timezone.utc)
        current_time = current_time.astimezone(timezone.utc)
        usage_date = current_time.date().isoformat()
        previous_usage_date = (
            current_time.date() - timedelta(days=1)
        ).isoformat()
        day_start = datetime.combine(
            current_time.date(),
            datetime.min.time(),
            tzinfo=timezone.utc,
        )
        day_end = day_start + timedelta(days=1)

        repository = self._get_repository()
        intervals: list[tuple[datetime, datetime]] = []
        page_size = 100

        for interval_date in (usage_date, previous_usage_date):
            skip = 0
            while True:
                documents, total = await repository.find_many(
                    self.DAILY_VOICE_USAGE_COLLECTION,
                    {"user_id": user_id, "usage_date": interval_date},
                    skip=skip,
                    limit=page_size,
                    sort_by="started_at",
                )
                intervals.extend(
                    self._get_usage_interval(
                        document,
                        day_start=day_start,
                        day_end=day_end,
                        now=current_time,
                    )
                    for document in documents
                )
                skip += len(documents)

                if skip >= total:
                    break
                if not documents:
                    raise RuntimeError(
                        "Unable to load all daily voice usage records."
                    )

        valid_intervals = sorted(
            interval
            for interval in intervals
            if interval[1] > interval[0]
        )
        total_seconds = 0.0
        merged_start: datetime | None = None
        merged_end: datetime | None = None

        for interval_start, interval_end in valid_intervals:
            if merged_end is None or interval_start > merged_end:
                if merged_start is not None and merged_end is not None:
                    total_seconds += (merged_end - merged_start).total_seconds()
                merged_start = interval_start
                merged_end = interval_end
            elif interval_end > merged_end:
                merged_end = interval_end

        if merged_start is not None and merged_end is not None:
            total_seconds += (merged_end - merged_start).total_seconds()

        used_seconds = int(total_seconds)
        remaining_seconds = max(
            0,
            self.DAILY_VOICE_LIMIT_SECONDS - used_seconds,
        )
        return remaining_seconds == 0, remaining_seconds

    def _get_usage_interval(
        self,
        document: dict[str, Any],
        *,
        day_start: datetime,
        day_end: datetime,
        now: datetime,
    ) -> tuple[datetime, datetime]:
        started_at = self._parse_utc_datetime(document.get("started_at"))
        if started_at is None:
            raise RuntimeError("Stored voice usage start time is missing.")

        ended_at = self._parse_utc_datetime(document.get("ended_at"))
        if ended_at is None:
            last_heartbeat = self._parse_utc_datetime(
                document.get("last_heartbeat_at")
            ) or started_at
            ended_at = min(
                now,
                last_heartbeat
                + timedelta(seconds=self.USAGE_HEARTBEAT_GRACE_SECONDS),
            )

        return max(started_at, day_start), min(ended_at, day_end, now)

    async def start_daily_voice_session(
        self,
        user_id: str,
        conversation_id: str,
    ) -> str:
        """Start and heartbeat a persisted per-connection usage interval."""
        now = datetime.now(timezone.utc)
        session_id = uuid4().hex
        await self._get_repository().insert_one(
            self.DAILY_VOICE_USAGE_COLLECTION,
            {
                "user_id": user_id,
                "conversation_id": conversation_id,
                "session_id": session_id,
                "usage_date": now.date().isoformat(),
                "started_at": now,
                "last_heartbeat_at": now,
                "ended_at": None,
            },
        )

        heartbeat_task = asyncio.create_task(
            self._heartbeat_daily_voice_session(
                user_id=user_id,
                session_id=session_id,
            ),
            name=f"saara-voice-usage-{session_id}",
        )
        heartbeat_task.add_done_callback(
            self._log_usage_heartbeat_failure
        )
        self._usage_heartbeat_tasks[session_id] = heartbeat_task
        return session_id

    @staticmethod
    def _log_usage_heartbeat_failure(task: asyncio.Task) -> None:
        if task.cancelled():
            return

        error = task.exception()
        if error is not None:
            logger.error(
                "Daily voice usage heartbeat failed.",
                exc_info=(type(error), error, error.__traceback__),
            )

    async def _heartbeat_daily_voice_session(
        self,
        *,
        user_id: str,
        session_id: str,
    ) -> None:
        while True:
            await asyncio.sleep(self.USAGE_HEARTBEAT_INTERVAL_SECONDS)
            await self.heartbeat_daily_voice_session(
                user_id=user_id,
                session_id=session_id,
            )

    async def heartbeat_daily_voice_session(
        self,
        *,
        user_id: str,
        session_id: str,
        now: datetime | None = None,
    ) -> None:
        current_time = now or datetime.now(timezone.utc)
        if current_time.tzinfo is None:
            current_time = current_time.replace(tzinfo=timezone.utc)
        current_time = current_time.astimezone(timezone.utc)
        usage_date = current_time.date().isoformat()
        repository = self._get_repository()
        current_segment = await repository.get_one(
            self.DAILY_VOICE_USAGE_COLLECTION,
            {
                "user_id": user_id,
                "session_id": session_id,
                "usage_date": usage_date,
            },
        )

        if current_segment is not None:
            if current_segment.get("ended_at") is not None:
                return

            await repository.update_one(
                self.DAILY_VOICE_USAGE_COLLECTION,
                {
                    "user_id": user_id,
                    "session_id": session_id,
                    "usage_date": usage_date,
                },
                {"last_heartbeat_at": current_time},
            )
            return

        previous_date = (
            current_time.date() - timedelta(days=1)
        ).isoformat()
        previous_segment = await repository.get_one(
            self.DAILY_VOICE_USAGE_COLLECTION,
            {
                "user_id": user_id,
                "session_id": session_id,
                "usage_date": previous_date,
            },
        )
        midnight = datetime.combine(
            current_time.date(),
            datetime.min.time(),
            tzinfo=timezone.utc,
        )
        segment_start = current_time

        if (
            previous_segment is not None
            and previous_segment.get("ended_at") is None
        ):
            previous_heartbeat = self._parse_utc_datetime(
                previous_segment.get("last_heartbeat_at")
            )
            lease_end = (
                previous_heartbeat
                + timedelta(seconds=self.USAGE_HEARTBEAT_GRACE_SECONDS)
                if previous_heartbeat is not None
                else midnight
            )
            await repository.update_one(
                self.DAILY_VOICE_USAGE_COLLECTION,
                {
                    "user_id": user_id,
                    "session_id": session_id,
                    "usage_date": previous_date,
                },
                {"ended_at": min(midnight, lease_end)},
            )
            if lease_end >= midnight:
                segment_start = midnight

        await repository.insert_one(
            self.DAILY_VOICE_USAGE_COLLECTION,
            {
                "user_id": user_id,
                "conversation_id": (
                    previous_segment.get("conversation_id")
                    if previous_segment is not None
                    else None
                ),
                "session_id": session_id,
                "usage_date": usage_date,
                "started_at": segment_start,
                "last_heartbeat_at": current_time,
                "ended_at": None,
            },
        )

    async def end_daily_voice_session(
        self,
        *,
        user_id: str,
        session_id: str,
        now: datetime | None = None,
    ) -> None:
        heartbeat_task = self._usage_heartbeat_tasks.pop(session_id, None)
        if heartbeat_task is not None and not heartbeat_task.done():
            heartbeat_task.cancel()
            try:
                await heartbeat_task
            except asyncio.CancelledError:
                pass

        current_time = now or datetime.now(timezone.utc)
        if current_time.tzinfo is None:
            current_time = current_time.replace(tzinfo=timezone.utc)
        current_time = current_time.astimezone(timezone.utc)
        usage_date = current_time.date().isoformat()
        repository = self._get_repository()
        filters = {
            "user_id": user_id,
            "session_id": session_id,
            "usage_date": usage_date,
        }
        current_segment = await repository.get_one(
            self.DAILY_VOICE_USAGE_COLLECTION,
            filters,
        )

        if current_segment is not None:
            if current_segment.get("ended_at") is None:
                await repository.update_one(
                    self.DAILY_VOICE_USAGE_COLLECTION,
                    filters,
                    {
                        "ended_at": current_time,
                        "last_heartbeat_at": current_time,
                    },
                )
            return

        previous_date = (
            current_time.date() - timedelta(days=1)
        ).isoformat()
        previous_filters = {
            "user_id": user_id,
            "session_id": session_id,
            "usage_date": previous_date,
        }
        previous_segment = await repository.get_one(
            self.DAILY_VOICE_USAGE_COLLECTION,
            previous_filters,
        )

        if previous_segment is None or previous_segment.get("ended_at") is not None:
            raise RuntimeError("Daily voice usage session was not found.")

        midnight = datetime.combine(
            current_time.date(),
            datetime.min.time(),
            tzinfo=timezone.utc,
        )
        previous_heartbeat = self._parse_utc_datetime(
            previous_segment.get("last_heartbeat_at")
        )
        lease_end = (
            previous_heartbeat
            + timedelta(seconds=self.USAGE_HEARTBEAT_GRACE_SECONDS)
            if previous_heartbeat is not None
            else midnight
        )
        await repository.update_one(
            self.DAILY_VOICE_USAGE_COLLECTION,
            previous_filters,
            {"ended_at": min(midnight, lease_end)},
        )

        if lease_end >= midnight:
            await repository.insert_one(
                self.DAILY_VOICE_USAGE_COLLECTION,
                {
                    "user_id": user_id,
                    "conversation_id": previous_segment.get("conversation_id"),
                    "session_id": session_id,
                    "usage_date": usage_date,
                    "started_at": midnight,
                    "last_heartbeat_at": current_time,
                    "ended_at": current_time,
                },
            )

    async def create_conversation(
        self,
        user_id: str,
        title: str | None = None,
    ) -> dict[str, Any]:
        now = datetime.now(timezone.utc)

        document = {
            "user_id": user_id,
            "title": title or "New conversation",
            "created_at": now,
            "updated_at": now,
        }

        saved = await self._get_repository().insert_one(
            self.CONVERSATIONS_COLLECTION,
            document,
        )

        return self._serialize(saved)

    async def get_conversation(
        self,
        conversation_id: str,
        user_id: str,
    ) -> dict[str, Any] | None:
        filters = self._id_filter(conversation_id)

        if filters is None:
            return None

        filters["user_id"] = user_id

        document = await self._get_repository().get_one(
            self.CONVERSATIONS_COLLECTION,
            filters,
        )

        return self._serialize(document) if document else None

    async def list_conversations(
        self,
        user_id: str,
        skip: int = 0,
        limit: int = 20,
    ) -> tuple[list[dict[str, Any]], int]:
        documents, total = await self._get_repository().find_many(
            self.CONVERSATIONS_COLLECTION,
            {"user_id": user_id},
            skip=skip,
            limit=limit,
            sort_by="updated_at",
            descending=True,
        )

        return [self._serialize(item) for item in documents], total

    async def add_message(
        self,
        conversation_id: str,
        user_id: str,
        role: str,
        content: str,
    ) -> dict[str, Any] | None:
        if role not in {"user", "assistant"}:
            raise ValueError("Invalid message role.")

        conversation_filters = self._id_filter(conversation_id)

        if conversation_filters is None:
            return None

        conversation_filters["user_id"] = user_id

        repository = self._get_repository()

        conversation = await repository.get_one(
            self.CONVERSATIONS_COLLECTION,
            conversation_filters,
        )

        if conversation is None:
            return None

        now = datetime.now(timezone.utc)

        message = {
            "conversation_id": self._reference_id(conversation_id),
            "user_id": user_id,
            "role": role,
            "content": content,
            "created_at": now,
        }

        saved_message = await repository.insert_one(
            self.MESSAGES_COLLECTION,
            message,
        )

        await repository.update_one(
            self.CONVERSATIONS_COLLECTION,
            conversation_filters,
            {"updated_at": now},
        )

        return self._serialize(saved_message)

    async def get_messages(
        self,
        conversation_id: str,
        user_id: str,
        skip: int = 0,
        limit: int = 50,
    ) -> tuple[list[dict[str, Any]], int] | None:
        conversation_filters = self._id_filter(conversation_id)

        if conversation_filters is None:
            return None

        conversation_filters["user_id"] = user_id

        repository = self._get_repository()

        conversation = await repository.get_one(
            self.CONVERSATIONS_COLLECTION,
            conversation_filters,
        )

        if conversation is None:
            return None

        messages, total = await repository.find_many(
            self.MESSAGES_COLLECTION,
            {
                "conversation_id": self._reference_id(conversation_id),
                "user_id": user_id,
            },
            skip=skip,
            limit=limit,
            sort_by="created_at",
            descending=False,
        )

        return [self._serialize(item) for item in messages], total


conversation_repository = ConversationRepository()
