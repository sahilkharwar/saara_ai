
from supabase import AsyncClient, create_async_client

from app.core.config import settings
from app.db.base import DatabaseAdapter


class SupabaseDB(DatabaseAdapter):
    """Supabase PostgreSQL implementation of the database adapter."""

    def __init__(self) -> None:
        self.client: AsyncClient | None = None

    async def _connect_client(self) -> None:
        if not settings.supabase_url or not settings.supabase_service_role_key:
            raise RuntimeError(
                "SUPABASE_URL and SUPABASE_SERVICE_ROLE_KEY "
                "must be configured."
            )

        if self.client is not None:
            return

        self.client = await create_async_client(
            settings.supabase_url,
            settings.supabase_service_role_key,
        )

    async def connect(self) -> None:
        """Connect when Supabase is the selected application provider."""
        if settings.database_provider != "supabase":
            raise RuntimeError(
                "Supabase adapter cannot start when "
                f"'{settings.database_provider}' is selected."
            )

        await self._connect_client()
        print("Supabase client initialized.")

    async def connect_for_testing(self) -> None:
        """Connect independently without changing the active provider."""
        await self._connect_client()
        print("Supabase test client initialized.")

    async def initialize(self) -> None:
        """Initialize the adapter after establishing a connection."""
        if self.client is None:
            raise RuntimeError("Supabase client is not connected.")

        print("Supabase adapter initialized.")

    async def close(self) -> None:
        """Close the Supabase HTTP client safely."""
        if self.client is None:
            return

        client = self.client
        self.client = None

        try:
            await client.auth.close()
            print("Supabase client closed.")
        except Exception:
            self.client = client
            raise

    def get_client(self) -> AsyncClient:
        """Return the initialized Supabase client."""
        if self.client is None:
            raise RuntimeError("Supabase client is not connected.")

        return self.client


supabase = SupabaseDB()
