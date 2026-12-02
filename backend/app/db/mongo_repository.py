
from typing import Any

from pymongo import ReturnDocument
from pymongo.asynchronous.collection import AsyncCollection

from app.db.mongodb import mongodb


class MongoDocumentRepository:
    """MongoDB implementation of the shared document repository contract."""

    def _collection(self, name: str) -> AsyncCollection:
        return mongodb.get_database()[name]

    async def get_one(
        self,
        collection: str,
        filters: dict[str, Any],
    ) -> dict[str, Any] | None:
        return await self._collection(collection).find_one(filters)

    async def insert_one(
        self,
        collection: str,
        document: dict[str, Any],
    ) -> dict[str, Any]:
        saved_document = dict(document)

        result = await self._collection(collection).insert_one(
            saved_document
        )

        saved_document["_id"] = result.inserted_id
        return saved_document

    async def update_one(
        self,
        collection: str,
        filters: dict[str, Any],
        updates: dict[str, Any],
        upsert: bool = False,
    ) -> dict[str, Any] | None:
        if not updates:
            return await self.get_one(collection, filters)

        return await self._collection(collection).find_one_and_update(
            filters,
            {"$set": updates},
            upsert=upsert,
            return_document=ReturnDocument.AFTER,
        )

    async def delete_one(
        self,
        collection: str,
        filters: dict[str, Any],
    ) -> bool:
        result = await self._collection(collection).delete_one(filters)
        return result.deleted_count > 0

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

        target = self._collection(collection)
        total = await target.count_documents(filters)

        cursor = target.find(filters)

        if sort_by:
            direction = -1 if descending else 1
            cursor = cursor.sort(sort_by, direction)

        cursor = cursor.skip(safe_skip).limit(safe_limit)

        documents = await cursor.to_list(length=safe_limit)

        return documents, total


mongo_document_repository = MongoDocumentRepository()
