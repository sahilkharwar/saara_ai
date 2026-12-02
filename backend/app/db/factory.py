
from app.core.config import settings
from app.db.base import DatabaseAdapter
from app.db.repositories import DocumentRepository


def get_database_adapter() -> DatabaseAdapter:
    """Return the selected database lifecycle adapter."""

    if settings.database_provider == "mongodb":
        from app.db.mongodb import mongodb

        return mongodb

    if settings.database_provider == "supabase":
        from app.db.supabase import supabase

        return supabase

    raise RuntimeError(
        f"Unsupported database provider: {settings.database_provider}"
    )


def get_document_repository() -> DocumentRepository:
    """Return the selected database CRUD repository."""

    if settings.database_provider == "mongodb":
        from app.db.mongo_repository import mongo_document_repository

        return mongo_document_repository

    if settings.database_provider == "supabase":
        from app.db.supabase_repository import supabase_document_repository

        return supabase_document_repository

    raise RuntimeError(
        f"Unsupported database provider: {settings.database_provider}"
    )
