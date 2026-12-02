from __future__ import annotations

import time
from collections.abc import Callable
from threading import RLock

VOICE_CONTEXT_TTL_SECONDS = 60.0


class VoiceContextCache:
    """Thread-safe, user-scoped TTL cache for small voice prompt contexts."""

    def __init__(
        self,
        ttl_seconds: float = VOICE_CONTEXT_TTL_SECONDS,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        if ttl_seconds <= 0:
            raise ValueError("Voice context cache TTL must be positive.")
        self._ttl_seconds = ttl_seconds
        self._clock = clock
        self._entries: dict[tuple[str, str], tuple[float, str]] = {}
        self._lock = RLock()

    def get(
        self,
        user_id: str,
        context_kind: str,
    ) -> tuple[bool, str]:
        key = (str(user_id), context_kind)
        now = self._clock()
        with self._lock:
            entry = self._entries.get(key)
            if entry is None:
                return False, ""
            expires_at, value = entry
            if expires_at <= now:
                del self._entries[key]
                return False, ""
            return True, value

    def set(
        self,
        user_id: str,
        context_kind: str,
        value: str,
    ) -> None:
        key = (str(user_id), context_kind)
        now = self._clock()
        expires_at = now + self._ttl_seconds
        with self._lock:
            expired_keys = [
                entry_key
                for entry_key, (entry_expiration, _) in self._entries.items()
                if entry_expiration <= now
            ]
            for entry_key in expired_keys:
                del self._entries[entry_key]
            self._entries[key] = (expires_at, value)

    def invalidate(
        self,
        user_id: str,
        context_kind: str | None = None,
    ) -> None:
        normalized_user_id = str(user_id)
        with self._lock:
            keys = [
                key
                for key in self._entries
                if key[0] == normalized_user_id
                and (context_kind is None or key[1] == context_kind)
            ]
            for key in keys:
                del self._entries[key]

    def clear(self) -> None:
        with self._lock:
            self._entries.clear()


voice_context_cache = VoiceContextCache()
