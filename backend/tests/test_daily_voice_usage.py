from datetime import datetime, timedelta, timezone

import pytest

from app.repositories.conversation_repository import ConversationRepository


class InMemoryUsageRepository:
    def __init__(self, documents):
        self.documents = documents

    async def find_many(
        self,
        collection,
        filters,
        skip=0,
        limit=20,
        sort_by=None,
        descending=False,
    ):
        assert collection == "daily_voice_usage"
        matching = [
            document
            for document in self.documents
            if all(document.get(key) == value for key, value in filters.items())
        ]
        return matching[skip : skip + limit], len(matching)


def interval(user_id, conversation_id, started_at, ended_at):
    return {
        "user_id": user_id,
        "conversation_id": conversation_id,
        "usage_date": "2026-04-22",
        "started_at": started_at,
        "last_heartbeat_at": ended_at,
        "ended_at": ended_at,
    }


@pytest.mark.anyio
async def test_daily_usage_boundary_at_exactly_four_hours():
    now = datetime(2026, 4, 22, 12, 0, tzinfo=timezone.utc)
    repository = ConversationRepository(
        document_repository=InMemoryUsageRepository(
            [
                interval(
                    "user-1",
                    "conversation-1",
                    now - timedelta(seconds=14400),
                    now,
                )
            ]
        ),
        database_provider="supabase",
    )

    assert await repository.get_daily_usage_status("user-1", now=now) == (
        True,
        0,
    )


@pytest.mark.anyio
async def test_daily_usage_below_four_hour_limit_keeps_one_second():
    now = datetime(2026, 4, 22, 12, 0, tzinfo=timezone.utc)
    repository = ConversationRepository(
        document_repository=InMemoryUsageRepository(
            [
                interval(
                    "user-1",
                    "conversation-1",
                    now - timedelta(seconds=14399),
                    now,
                )
            ]
        ),
        database_provider="supabase",
    )

    assert await repository.get_daily_usage_status("user-1", now=now) == (
        False,
        1,
    )


@pytest.mark.anyio
async def test_daily_usage_accumulates_across_conversations():
    now = datetime(2026, 4, 22, 12, 0, tzinfo=timezone.utc)
    repository = ConversationRepository(
        document_repository=InMemoryUsageRepository(
            [
                interval(
                    "user-1",
                    "conversation-1",
                    now - timedelta(seconds=2000),
                    now - timedelta(seconds=1000),
                ),
                interval(
                    "user-1",
                    "conversation-2",
                    now - timedelta(seconds=1000),
                    now,
                ),
            ]
        ),
        database_provider="supabase",
    )

    assert await repository.get_daily_usage_status("user-1", now=now) == (
        False,
        12400,
    )


@pytest.mark.anyio
async def test_overlapping_connections_are_counted_only_once():
    now = datetime(2026, 4, 22, 12, 0, tzinfo=timezone.utc)
    repository = ConversationRepository(
        document_repository=InMemoryUsageRepository(
            [
                interval(
                    "user-1",
                    "conversation-1",
                    now - timedelta(seconds=2000),
                    now - timedelta(seconds=1000),
                ),
                interval(
                    "user-1",
                    "conversation-2",
                    now - timedelta(seconds=1500),
                    now - timedelta(seconds=500),
                ),
            ]
        ),
        database_provider="supabase",
    )

    assert await repository.get_daily_usage_status("user-1", now=now) == (
        False,
        12900,
    )


@pytest.mark.anyio
async def test_daily_usage_is_scoped_to_user_id():
    now = datetime(2026, 4, 22, 12, 0, tzinfo=timezone.utc)
    repository = ConversationRepository(
        document_repository=InMemoryUsageRepository(
            [
                interval(
                    "user-1",
                    "conversation-1",
                    now - timedelta(seconds=14400),
                    now,
                )
            ]
        ),
        database_provider="supabase",
    )

    assert await repository.get_daily_usage_status("user-2", now=now) == (
        False,
        14400,
    )


@pytest.mark.anyio
async def test_usage_from_active_session_is_counted_across_utc_midnight():
    now = datetime(2026, 4, 22, 0, 0, 10, tzinfo=timezone.utc)
    previous_day = {
        "user_id": "user-1",
        "conversation_id": "conversation-1",
        "usage_date": "2026-04-21",
        "started_at": datetime(2026, 4, 21, 23, 0, tzinfo=timezone.utc),
        "last_heartbeat_at": datetime(
            2026, 4, 22, 0, 0, 5, tzinfo=timezone.utc
        ),
        "ended_at": None,
    }
    repository = ConversationRepository(
        document_repository=InMemoryUsageRepository([previous_day]),
        database_provider="supabase",
    )

    assert await repository.get_daily_usage_status("user-1", now=now) == (
        False,
        14390,
    )
