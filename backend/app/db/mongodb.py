
from pymongo import AsyncMongoClient
from pymongo.asynchronous.database import AsyncDatabase

from app.core.config import settings
from app.db.base import DatabaseAdapter


class MongoDB(DatabaseAdapter):
    """MongoDB implementation of the database adapter."""

    client: AsyncMongoClient | None = None
    database: AsyncDatabase | None = None

    async def connect(self) -> None:
        if settings.database_provider != "mongodb":
            raise RuntimeError(
                "MongoDB adapter cannot start when "
                f"'{settings.database_provider}' is selected."
            )

        if not settings.mongodb_uri:
            raise RuntimeError(
                "MONGODB_URI must be configured when "
                "DATABASE_PROVIDER is mongodb."
            )

        self.client = AsyncMongoClient(
            settings.mongodb_uri,
            serverSelectionTimeoutMS=5000,
            connectTimeoutMS=10000,
        )

        self.database = self.client[settings.mongodb_database]

        try:
            await self.client.admin.command("ping")
        except Exception:
            await self.client.close()
            self.client = None
            self.database = None
            raise

        print("Connected to MongoDB Atlas successfully.")

    async def initialize(self) -> None:
        if self.database is None:
            raise RuntimeError("MongoDB has not been initialized.")

        from app.db.indexes import create_indexes

        await create_indexes()

    async def close(self) -> None:
        if self.client is not None:
            await self.client.close()
            self.client = None
            self.database = None
            print("MongoDB connection closed.")

    def get_database(self) -> AsyncDatabase:
        if self.database is None:
            raise RuntimeError("MongoDB has not been initialized.")

        return self.database


mongodb = MongoDB()
