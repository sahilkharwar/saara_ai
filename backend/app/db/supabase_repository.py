
from datetime import date, datetime
from decimal import Decimal
from typing import Any
from uuid import UUID

from bson import ObjectId

from app.db.supabase import supabase


class SupabaseDocumentRepository:
    """Supabase implementation of the shared document repository contract."""

    def _table(self, name: str):
        return supabase.get_client().table(name)

    @staticmethod
    def _to_json_compatible(value: Any) -> Any:
        """Convert Python and BSON values into JSON-compatible values."""

        if isinstance(value, datetime):
            return value.isoformat()

        if isinstance(value, date):
            return value.isoformat()

        if isinstance(value, (UUID, ObjectId)):
            return str(value)

        if isinstance(value, Decimal):
            return float(value)

        if isinstance(value, dict):
            return {
                key: SupabaseDocumentRepository._to_json_compatible(item)
                for key, item in value.items()
            }

        if isinstance(value, (list, tuple)):
            return [
                SupabaseDocumentRepository._to_json_compatible(item)
                for item in value
            ]

        return value

    @staticmethod
    def _apply_filters(query: Any, filters: dict[str, Any]) -> Any:
        for field, value in filters.items():
            if value is None:
                query = query.is_(field, "null")
            else:
                query = query.eq(
                    field,
                    SupabaseDocumentRepository._to_json_compatible(value),
                )

        return query

    async def get_one(
        self,
        collection: str,
        filters: dict[str, Any],
    ) -> dict[str, Any] | None:
        query = self._apply_filters(
            self._table(collection).select("*"),
            filters,
        )

        response = await query.limit(1).execute()

        return response.data[0] if response.data else None

    async def insert_one(
        self,
        collection: str,
        document: dict[str, Any],
    ) -> dict[str, Any]:
        payload = self._to_json_compatible(document)

        response = await (
            self._table(collection)
            .insert(payload)
            .execute()
        )

        if not response.data:
            raise RuntimeError("Supabase insert returned no record.")

        return response.data[0]

    async def update_one(
        self,
        collection: str,
        filters: dict[str, Any],
        updates: dict[str, Any],
        upsert: bool = False,
    ) -> dict[str, Any] | None:
        if not updates:
            return await self.get_one(collection, filters)

        safe_updates = self._to_json_compatible(updates)

        if upsert:
            existing = await self.get_one(collection, filters)

            payload = {
                **self._to_json_compatible(filters),
                **safe_updates,
            }

            if existing is not None and "id" in existing:
                payload["id"] = existing["id"]

            response = await (
                self._table(collection)
                .upsert(payload)
                .select("*")
                .execute()
            )
        else:
            query = self._apply_filters(
                self._table(collection).update(safe_updates),
                filters,
            )

            response = await query.select("*").execute()

        return response.data[0] if response.data else None

    async def delete_one(
        self,
        collection: str,
        filters: dict[str, Any],
    ) -> bool:
        query = self._apply_filters(
            self._table(collection).delete(),
            filters,
        )

        response = await query.execute()

        return bool(response.data)

    async def find_many(
        self,
        collection: str,
        filters: dict[str, Any],
        skip: int = 0,
        limit: int = 20,
        sort_by: str | None = None,
        descending: bool = False,
    ) -> tuple[list[dict[str, Any]], int]:
        safe_skip = max(skip, 0)
        safe_limit = min(max(limit, 1), 100)

        query = self._apply_filters(
            self._table(collection).select("*", count="exact"),
            filters,
        )

        if sort_by:
            query = query.order(sort_by, desc=descending)

        response = await query.range(
            safe_skip,
            safe_skip + safe_limit - 1,
        ).execute()

        return response.data or [], response.count or 0


supabase_document_repository = SupabaseDocumentRepository()
