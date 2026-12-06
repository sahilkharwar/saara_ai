from datetime import datetime, timezone

import pytest
from bson import ObjectId

from app.repositories.memory_repository import MemoryRepository
from scripts.deduplicate_memories import (
    _build_parser,
    _load_active_memories,
    plan_duplicate_archives,
)


def test_deduplication_prefers_oldest_approved_memory_per_user():
    records = [
        {
            "id": "unapproved-old",
            "user_id": "user-a",
            "content": "I like tea.",
            "approved": False,
            "created_at": "2025-01-01T00:00:00Z",
        },
        {
            "id": "approved-old",
            "user_id": "user-a",
            "content": "I like tea!",
            "approved": True,
            "created_at": "2025-02-01T00:00:00Z",
        },
        {
            "id": "approved-new",
            "user_id": "user-a",
            "content": " I LIKE   tea ",
            "consent_status": "approved",
            "created_at": "2025-03-01T00:00:00Z",
        },
        {
            "id": "other-user",
            "user_id": "user-b",
            "content": "I like tea.",
            "approved": True,
            "created_at": "2024-01-01T00:00:00Z",
        },
    ]

    plan = plan_duplicate_archives(records, "mongodb")

    assert {
        (entry.user_id, entry.memory_id, entry.canonical_id)
        for entry in plan
    } == {
        ("user-a", "unapproved-old", "approved-old"),
        ("user-a", "approved-new", "approved-old"),
    }


def test_deduplication_without_approved_record_keeps_oldest():
    records = [
        {
            "id": "newer",
            "user_id": "user-a",
            "user_meaning": "Saara helps me plan.",
            "created_at": "2025-02-01T00:00:00Z",
        },
        {
            "id": "older",
            "user_id": "user-a",
            "event_summary": "Saara helps me plan!",
            "created_at": "2025-01-01T00:00:00Z",
        },
    ]

    plan = plan_duplicate_archives(records, "supabase")

    assert len(plan) == 1
    assert plan[0].memory_id == "newer"
    assert plan[0].canonical_id == "older"
    assert plan[0].content_field == "user_meaning"


def test_deduplication_cli_defaults_to_read_only():
    args = _build_parser().parse_args([])

    assert args.apply is False


@pytest.mark.anyio
async def test_active_memory_loader_uses_unique_key_for_pagination():
    class FakeDocumentRepository:
        def __init__(self):
            self.sort_by = None

        async def find_many(
            self,
            collection,
            filters,
            skip=0,
            limit=20,
            sort_by=None,
            descending=False,
        ):
            self.sort_by = sort_by
            return ([{"id": "one"}], 1)

    document_repository = FakeDocumentRepository()
    result = await _load_active_memories(document_repository, "supabase")

    assert result == [{"id": "one"}]
    assert document_repository.sort_by == "id"


@pytest.mark.anyio
async def test_archive_duplicate_retains_record_and_guards_expected_content():
    class FakeDocumentRepository:
        def __init__(self):
            self.call = None

        async def update_one(self, collection, filters, updates, upsert=False):
            self.call = (collection, filters, updates)
            return {"id": filters["id"]}

    document_repository = FakeDocumentRepository()
    repository = MemoryRepository(
        document_repository=document_repository,
        database_provider="supabase",
    )

    archived = await repository.archive_duplicate(
        user_id="user-a",
        memory_id="duplicate-id",
        expected_content="Same fact!",
        content_field="event_summary",
    )

    assert archived is True
    collection, filters, updates = document_repository.call
    assert collection == "memories"
    assert filters == {
        "id": "duplicate-id",
        "user_id": "user-a",
        "status": "active",
        "event_summary": "Same fact!",
    }
    assert updates["status"] == "superseded"
    assert updates["visibility"] is False
    assert isinstance(updates["updated_at"], datetime)
    assert updates["updated_at"].tzinfo == timezone.utc


@pytest.mark.anyio
async def test_mongodb_duplicate_archiving_marks_record_inactive():
    class FakeDocumentRepository:
        def __init__(self):
            self.call = None

        async def update_one(self, collection, filters, updates, upsert=False):
            self.call = (collection, filters, updates)
            return {"_id": filters["_id"]}

    memory_id = ObjectId()
    document_repository = FakeDocumentRepository()
    repository = MemoryRepository(
        document_repository=document_repository,
        database_provider="mongodb",
    )

    archived = await repository.archive_duplicate(
        user_id="user-a",
        memory_id=str(memory_id),
        expected_content="Same fact!",
        content_field="content",
    )

    assert archived is True
    collection, filters, updates = document_repository.call
    assert collection == "memories"
    assert filters == {
        "_id": memory_id,
        "user_id": "user-a",
        "is_active": True,
        "content": "Same fact!",
    }
    assert updates["is_active"] is False


@pytest.mark.anyio
async def test_automatically_extracted_memory_is_saved_as_approved():
    class FakeDocumentRepository:
        def __init__(self):
            self.document = None

        async def insert_one(self, collection, document):
            self.document = (collection, document)
            return {"id": "memory-1", **document}

    document_repository = FakeDocumentRepository()
    repository = MemoryRepository(
        document_repository=document_repository,
        database_provider="supabase",
    )

    memory = await repository.create_memory(
        user_id="user-a",
        content="The user prefers concise explanations.",
        category="preference",
        source="conversation",
        evidence={
            "source": "conversation",
            "capture_method": "automatic_extraction",
        },
        confidence=0.95,
    )

    collection, document = document_repository.document
    assert collection == "memories"
    assert document["consent_status"] == "approved"
    assert document["approved"] is True
    assert document["status"] == "active"
    assert document["evidence"]["capture_method"] == "automatic_extraction"
    assert document["confidence"] == 0.95
    assert memory["id"] == "memory-1"
