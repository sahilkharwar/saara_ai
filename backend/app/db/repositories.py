
from typing import Any, Protocol, runtime_checkable


@runtime_checkable
class DocumentRepository(Protocol):
    """Database-independent contract for document operations."""

    async def get_one(
        self,
        collection: str,
        filters: dict[str, Any],
    ) -> dict[str, Any] | None:
        ...

    async def insert_one(
        self,
        collection: str,
        document: dict[str, Any],
    ) -> dict[str, Any]:
        ...

    async def update_one(
        self,
        collection: str,
        filters: dict[str, Any],
        updates: dict[str, Any],
        upsert: bool = False,
    ) -> dict[str, Any] | None:
        ...

    async def delete_one(
        self,
        collection: str,
        filters: dict[str, Any],
    ) -> bool:
        ...

    async def find_many(
        self,
        collection: str,
        filters: dict[str, Any],
        skip: int = 0,
        limit: int = 20,
        sort_by: str | None = None,
        descending: bool = False,
    ) -> tuple[list[dict[str, Any]], int]:
        ...
