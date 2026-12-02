from datetime import datetime, timezone

import pytest

from app.api.v1 import memory as memory_api
from app.api.v1 import profile as profile_api
from app.schemas.profile import ProfileUpdateRequest
from app.services import voice_service
from app.services.voice_context_cache import (
    VOICE_CONTEXT_TTL_SECONDS,
    VoiceContextCache,
    voice_context_cache,
)


def test_cache_is_user_scoped_and_expires_after_the_ttl():
    current_time = [100.0]
    cache = VoiceContextCache(
        ttl_seconds=VOICE_CONTEXT_TTL_SECONDS,
        clock=lambda: current_time[0],
    )
    cache.set("user-a", "memory", "A's memory")
    cache.set("user-b", "memory", "B's memory")

    assert cache.get("user-a", "memory") == (True, "A's memory")
    assert cache.get("user-b", "memory") == (True, "B's memory")

    current_time[0] += VOICE_CONTEXT_TTL_SECONDS

    assert cache.get("user-a", "memory") == (False, "")
    assert cache.get("user-b", "memory") == (False, "")


def test_invalidation_clears_only_the_requested_user():
    cache = VoiceContextCache()
    cache.set("user-a", "memory", "A")
    cache.set("user-a", "identity", "A name")
    cache.set("user-b", "memory", "B")

    cache.invalidate("user-a", "memory")

    assert cache.get("user-a", "memory") == (False, "")
    assert cache.get("user-a", "identity") == (True, "A name")
    assert cache.get("user-b", "memory") == (True, "B")


@pytest.mark.anyio
async def test_voice_context_fetches_are_cached_and_user_isolated(monkeypatch):
    voice_context_cache.clear()
    calls = {"user-a": 0, "user-b": 0}
    contexts = {
        "user-a": "A's saved context",
        "user-b": "B's saved context",
    }

    async def get_context(user_id, limit):
        calls[user_id] += 1
        return contexts[user_id]

    monkeypatch.setattr(
        voice_service.memory_service,
        "build_consented_memory_context",
        get_context,
    )

    assert await voice_service.get_voice_memory_context("user-a") == (
        "A's saved context"
    )
    assert await voice_service.get_voice_memory_context("user-a") == (
        "A's saved context"
    )
    assert await voice_service.get_voice_memory_context("user-b") == (
        "B's saved context"
    )
    assert calls == {"user-a": 1, "user-b": 1}

    voice_context_cache.invalidate("user-a", "memory")
    contexts["user-a"] = "A's updated context"

    assert await voice_service.get_voice_memory_context("user-a") == (
        "A's updated context"
    )
    assert await voice_service.get_voice_memory_context("user-b") == (
        "B's saved context"
    )
    assert calls == {"user-a": 2, "user-b": 1}


@pytest.mark.anyio
async def test_identity_context_is_cached_and_invalidated_after_profile_update(
    monkeypatch,
):
    voice_context_cache.clear()
    users = {"user-a": {"display_name": "A"}}
    calls = 0

    async def get_user(user_id):
        nonlocal calls
        calls += 1
        return users.get(user_id)

    async def update_profile(user_id, updates):
        return {
            "_id": "profile-id",
            "user_id": user_id,
            "bio": updates.get("bio"),
            "preferred_language": "en",
            "timezone": "UTC",
            "created_at": datetime.now(timezone.utc),
            "updated_at": datetime.now(timezone.utc),
        }

    monkeypatch.setattr(voice_service.user_repository, "get_by_id", get_user)
    monkeypatch.setattr(
        profile_api.profile_repository,
        "update_profile",
        update_profile,
    )

    assert await voice_service.get_voice_identity_context("user-a") == (
        "Display name: A"
    )
    assert await voice_service.get_voice_identity_context("user-a") == (
        "Display name: A"
    )
    assert calls == 1

    users["user-a"] = {"display_name": "Updated A"}
    response = await profile_api.update_my_profile(
        ProfileUpdateRequest(bio="Updated"),
        current_user={"_id": "user-a"},
    )

    assert response.bio == "Updated"
    assert await voice_service.get_voice_identity_context("user-a") == (
        "Display name: Updated A"
    )
    assert calls == 2


@pytest.mark.anyio
async def test_consent_update_invalidates_cached_memory_context(monkeypatch):
    voice_context_cache.clear()
    voice_context_cache.set("user-a", "memory", "old saved context")

    class FakeDocumentRepository:
        async def get_one(self, collection, query):
            return {"granted": True}

        async def update_one(
            self,
            collection,
            query,
            updates,
            upsert=False,
        ):
            return updates

    monkeypatch.setattr(
        memory_api,
        "get_document_repository",
        FakeDocumentRepository,
    )

    response = await memory_api.update_memory_consent(
        memory_api.MemoryConsentRequest(granted=False),
        current_user={"_id": "user-a"},
    )

    assert response.granted is False
    assert voice_context_cache.get("user-a", "memory") == (False, "")
