
from typing import Protocol, runtime_checkable


@runtime_checkable
class DatabaseAdapter(Protocol):
    """
    Database-independent contract for Saara database adapters.

    Every supported database backend must implement these lifecycle
    operations. Repository-specific operations will remain behind
    their respective repository interfaces.
    """

    async def connect(self) -> None:
        """Establish the database connection and verify availability."""
        ...

    async def initialize(self) -> None:
        """Initialize database structures, constraints, and indexes."""
        ...

    async def close(self) -> None:
        """Release database resources gracefully."""
        ...
