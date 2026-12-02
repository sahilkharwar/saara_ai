"""Plan or safely archive duplicate user memories."""

import argparse
import asyncio
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any

from app.core.config import settings
from app.db.factory import get_database_adapter, get_document_repository
from app.repositories.memory_repository import memory_repository
from app.services.memory_service import memory_service

PAGE_SIZE = 100


@dataclass(frozen=True)
class DuplicateArchive:
    user_id: str
    memory_id: str
    canonical_id: str
    content_field: str
    content: str


def _record_content(
    record: dict[str, Any],
    database_provider: str,
) -> tuple[str, str] | None:
    fields = (
        ("content",)
        if database_provider == "mongodb"
        else ("user_meaning", "event_summary")
    )
    for field in fields:
        content = record.get(field)
        if isinstance(content, str) and content.strip():
            return field, content
    return None


def _created_at(record: dict[str, Any]) -> datetime:
    for field in ("created_at", "first_seen", "updated_at", "last_seen"):
        value = record.get(field)
        if isinstance(value, datetime):
            timestamp = value
        elif isinstance(value, str):
            try:
                timestamp = datetime.fromisoformat(
                    value.replace("Z", "+00:00")
                )
            except ValueError:
                continue
        else:
            continue

        if timestamp.tzinfo is None:
            timestamp = timestamp.replace(tzinfo=timezone.utc)
        return timestamp.astimezone(timezone.utc)

    return datetime.max.replace(tzinfo=timezone.utc)


def _is_approved(record: dict[str, Any]) -> bool:
    return (
        record.get("approved") is True
        or record.get("approval_status") == "approved"
        or record.get("consent_status") == "approved"
    )


def plan_duplicate_archives(
    records: list[dict[str, Any]],
    database_provider: str,
) -> list[DuplicateArchive]:
    """Choose one canonical record per user and normalized content."""
    grouped: dict[tuple[str, str], list[dict[str, Any]]] = {}
    record_values: dict[int, tuple[str, str, str]] = {}

    for record in records:
        user_id = record.get("user_id")
        identifier = record.get("id") or record.get("_id")
        content_entry = _record_content(record, database_provider)
        if not isinstance(user_id, str) or not user_id or identifier is None:
            continue
        if content_entry is None:
            continue

        content_field, content = content_entry
        normalized = memory_service.normalize_memory_content(content)
        if not normalized:
            continue

        key = (user_id, normalized)
        grouped.setdefault(key, []).append(record)
        record_values[id(record)] = (
            content_field,
            content,
            str(identifier),
        )

    archive_plan: list[DuplicateArchive] = []
    for (user_id, _), duplicates in grouped.items():
        if len(duplicates) < 2:
            continue

        canonical = min(
            duplicates,
            key=lambda record: (
                0 if _is_approved(record) else 1,
                _created_at(record),
                record_values[id(record)][2],
            ),
        )
        canonical_id = record_values[id(canonical)][2]

        for duplicate in duplicates:
            if duplicate is canonical:
                continue
            content_field, content, memory_id = record_values[id(duplicate)]
            archive_plan.append(
                DuplicateArchive(
                    user_id=user_id,
                    memory_id=memory_id,
                    canonical_id=canonical_id,
                    content_field=content_field,
                    content=content,
                )
            )

    return archive_plan


async def _load_active_memories(repository, database_provider: str):
    if database_provider == "mongodb":
        filters = {"is_active": True}
    elif database_provider == "supabase":
        filters = {"status": "active"}
    else:
        raise RuntimeError(
            f"Unsupported database provider: {database_provider}"
        )
    sort_by = "_id" if database_provider == "mongodb" else "id"

    records = []
    skip = 0
    while True:
        page, total = await repository.find_many(
            "memories",
            filters,
            skip=skip,
            limit=PAGE_SIZE,
            sort_by=sort_by,
            descending=False,
        )
        if not page:
            break
        records.extend(page)
        skip += len(page)
        if skip >= total:
            break

    return records


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description=(
            "Find duplicate active memories; default behavior is read-only."
        )
    )
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument(
        "--dry-run",
        action="store_true",
        help="Report duplicate counts without changing records (default).",
    )
    mode.add_argument(
        "--apply",
        action="store_true",
        help="Archive duplicate rows; records are retained, not deleted.",
    )
    return parser


async def run_deduplication(apply: bool = False) -> dict[str, int]:
    adapter = get_database_adapter()
    await adapter.connect()
    try:
        await adapter.initialize()
        document_repository = get_document_repository()
        records = await _load_active_memories(
            document_repository,
            settings.database_provider,
        )
        plan = plan_duplicate_archives(
            records,
            settings.database_provider,
        )

        archived = 0
        skipped = 0
        if apply:
            for entry in plan:
                result = await memory_repository.archive_duplicate(
                    user_id=entry.user_id,
                    memory_id=entry.memory_id,
                    expected_content=entry.content,
                    content_field=entry.content_field,
                )
                if result:
                    archived += 1
                else:
                    skipped += 1

        group_count = len({
            (entry.user_id, entry.canonical_id)
            for entry in plan
        })
        print(f"Mode: {'apply' if apply else 'dry-run'}")
        print(f"Active memory rows scanned: {len(records)}")
        print(f"Duplicate groups: {group_count}")
        print(f"Duplicate rows identified: {len(plan)}")
        if apply:
            print(f"Duplicate rows archived: {archived}")
            print(f"Rows skipped because they changed or were inactive: {skipped}")
        return {
            "scanned": len(records),
            "groups": group_count,
            "duplicates": len(plan),
            "archived": archived,
            "skipped": skipped,
        }
    finally:
        await adapter.close()


def main() -> None:
    args = _build_parser().parse_args()
    asyncio.run(run_deduplication(apply=args.apply))


if __name__ == "__main__":
    main()
