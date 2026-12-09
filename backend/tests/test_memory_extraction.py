import json
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock

import pytest

import app.services.memory_extraction_service as extraction_module
from app.services.memory_service import MemoryService


class FakeMemoryRepository:
    def __init__(self, records_by_user):
        self.records_by_user = records_by_user

    async def list_memories(self, user_id, skip=0, limit=50):
        records = self.records_by_user.get(user_id, [])
        return records[skip:skip + limit], len(records)


@pytest.mark.anyio
@pytest.mark.parametrize("state_field,state", [
    ("consent_status", "proposed"),
    ("consent_status", "approved"),
    ("approval_status", "proposed"),
    ("approval_status", "approved"),
])
async def test_existing_pending_or_approved_memory_is_detected(
    state_field,
    state,
):
    repository = FakeMemoryRepository({
        "user-A": [{
            "content": "The user prefers concise explanations.",
            state_field: state,
        }]
    })
    service = MemoryService(repository=repository)

    result = await service.has_existing_memory(
        "user-A",
        "  THE USER!   PREFERS concise explanations?  ",
    )

    assert result is True


@pytest.mark.anyio
async def test_rejected_memory_can_be_proposed_again():
    repository = FakeMemoryRepository({
        "user-A": [{
            "content": "The user prefers concise explanations.",
            "consent_status": "rejected",
        }]
    })
    service = MemoryService(repository=repository)

    assert await service.has_existing_memory(
        "user-A",
        "The user prefers concise explanations.",
    ) is False


@pytest.mark.anyio
async def test_memory_duplicate_check_is_user_scoped():
    repository = FakeMemoryRepository({
        "user-A": [{
            "content": "The user prefers concise explanations.",
            "consent_status": "approved",
        }],
        "user-B": [],
    })
    service = MemoryService(repository=repository)

    assert await service.has_existing_memory(
        "user-A",
        "The user prefers concise explanations.",
    ) is True

    assert await service.has_existing_memory(
        "user-B",
        "The user prefers concise explanations.",
    ) is False


@pytest.mark.anyio
async def test_duplicate_check_paginates_all_active_memories():
    records = [
        {
            "content": f"Existing preference number {index}",
            "consent_status": "approved",
        }
        for index in range(105)
    ]
    repository = FakeMemoryRepository({"user-A": records})
    service = MemoryService(repository=repository)

    assert await service.has_existing_memory(
        "user-A",
        "Existing preference number 104",
    ) is True


@pytest.mark.anyio
async def test_automatic_memory_save_requires_consent():
    repository = SimpleNamespace(create_memory=AsyncMock())
    service = MemoryService(repository=repository)
    service.has_memory_consent = AsyncMock(return_value=False)

    with pytest.raises(PermissionError, match="Memory consent is required"):
        await service.save_extracted_memory(
            user_id="user-A",
            content="The user prefers concise explanations.",
        )

    repository.create_memory.assert_not_awaited()


@pytest.mark.anyio
async def test_extraction_skips_groq_without_memory_consent(monkeypatch):
    get_client = Mock()
    monkeypatch.setattr(extraction_module, "get_groq_client", get_client)
    monkeypatch.setattr(
        extraction_module.memory_service,
        "has_memory_consent",
        AsyncMock(return_value=False),
    )

    result = await extraction_module.memory_extraction_service.extract_and_save(
        user_id="user-A",
        conversation_history=[
            {
                "role": "user",
                "content": "Please remember that I prefer concise explanations.",
            }
        ],
    )

    assert result == []
    get_client.assert_not_called()


def _fake_groq_client(candidates=None, captured=None):
    candidate = {
        "content": "The user prefers concise explanations.",
        "category": "preference",
        "confidence": 0.95,
        "evidence": "I prefer concise explanations.",
    }
    if candidates is None:
        candidates = [candidate]

    class FakeCompletions:
        async def create(self, **kwargs):
            if captured is not None:
                captured.update(kwargs)
            return SimpleNamespace(
                choices=[
                    SimpleNamespace(
                        message=SimpleNamespace(content=json.dumps({
                            "memories": candidates,
                        }))
                    )
                ]
            )

    return SimpleNamespace(
        chat=SimpleNamespace(completions=FakeCompletions())
    )


@pytest.mark.anyio
async def test_extraction_skips_existing_memory_proposal(monkeypatch):
    monkeypatch.setattr(
        extraction_module,
        "get_groq_client",
        _fake_groq_client,
    )
    monkeypatch.setattr(
        extraction_module.memory_service,
        "has_memory_consent",
        AsyncMock(return_value=True),
    )
    monkeypatch.setattr(
        extraction_module.memory_service,
        "has_existing_memory",
        AsyncMock(return_value=True),
    )
    save = AsyncMock()
    monkeypatch.setattr(
        extraction_module.memory_service,
        "save_extracted_memory",
        save,
    )

    result = await extraction_module.memory_extraction_service.extract_and_save(
        user_id="user-A",
        conversation_history=[
            {
                "role": "user",
                "content": "I prefer concise explanations.",
            }
        ],
    )

    assert result == []
    save.assert_not_awaited()


@pytest.mark.anyio
async def test_extraction_uses_only_two_recent_user_messages(monkeypatch):
    captured = {}
    monkeypatch.setattr(
        extraction_module,
        "get_groq_client",
        lambda: _fake_groq_client(captured=captured),
    )
    monkeypatch.setattr(
        extraction_module.memory_service,
        "has_memory_consent",
        AsyncMock(return_value=True),
    )
    monkeypatch.setattr(
        extraction_module.memory_service,
        "has_existing_memory",
        AsyncMock(return_value=True),
    )

    await extraction_module.memory_extraction_service.extract_and_save(
        user_id="user-A",
        conversation_history=[
            {"role": "user", "content": "An old durable fact."},
            {"role": "assistant", "content": "Assistant text is not evidence."},
            {"role": "user", "content": "A recent durable fact."},
            {"role": "user", "content": "I prefer concise explanations."},
        ],
    )

    extraction_input = captured["messages"][1]["content"]
    assert "An old durable fact." not in extraction_input
    assert "Assistant text is not evidence." not in extraction_input
    assert "A recent durable fact." in extraction_input
    assert "I prefer concise explanations." in extraction_input
    assert captured["max_completion_tokens"] == 192


@pytest.mark.anyio
async def test_extraction_saves_preference_without_save_command(monkeypatch):
    captured = {}
    monkeypatch.setattr(
        extraction_module,
        "get_groq_client",
        lambda: _fake_groq_client(captured=captured),
    )
    monkeypatch.setattr(
        extraction_module.memory_service,
        "has_memory_consent",
        AsyncMock(return_value=True),
    )
    monkeypatch.setattr(
        extraction_module.memory_service,
        "has_existing_memory",
        AsyncMock(return_value=False),
    )

    expected = {
        "id": "proposal-1",
        "content": "The user prefers concise explanations.",
    }
    save = AsyncMock(return_value=expected)
    monkeypatch.setattr(
        extraction_module.memory_service,
        "save_extracted_memory",
        save,
    )

    result = await extraction_module.memory_extraction_service.extract_and_save(
        user_id="user-A",
        conversation_history=[
            {
                "role": "user",
                "content": "I prefer concise explanations.",
            }
        ],
    )

    assert result == [expected]
    extraction_prompt = captured["messages"][0]["content"]
    extraction_input = captured["messages"][1]["content"]
    assert "Do this automatically" in extraction_prompt
    assert "meaningful personal events" in extraction_prompt
    assert "Skip small talk, trivia, noise, guesses" in extraction_prompt
    assert (
        "A request to remember does not grant consent"
        in " ".join(extraction_prompt.split())
    )
    assert "I prefer concise explanations." in extraction_input
    save.assert_awaited_once()
    assert save.await_args.kwargs["evidence"]["capture_method"] == (
        "automatic_extraction"
    )


@pytest.mark.anyio
async def test_extraction_skips_disallowed_candidate_category(monkeypatch):
    candidate = {
        "content": "The user follows the news.",
        "category": "work",
        "confidence": 0.9,
    }
    monkeypatch.setattr(
        extraction_module,
        "get_groq_client",
        lambda: _fake_groq_client([candidate]),
    )
    monkeypatch.setattr(
        extraction_module.memory_service,
        "has_memory_consent",
        AsyncMock(return_value=True),
    )
    save = AsyncMock(return_value={"id": "memory-1"})
    monkeypatch.setattr(
        extraction_module.memory_service,
        "save_extracted_memory",
        save,
    )

    result = await extraction_module.memory_extraction_service.extract_and_save(
        user_id="user-A",
        conversation_history=[{"role": "user", "content": "I follow the news."}],
    )

    assert result == []
    save.assert_not_awaited()


@pytest.mark.anyio
async def test_extraction_skips_punctuation_and_case_duplicate_candidates(
    monkeypatch,
):
    candidates = [
        {
            "content": "I prefer concise explanations.",
            "category": "preference",
            "confidence": 0.95,
        },
        {
            "content": "I PREFER concise explanations!",
            "category": "preference",
            "confidence": 0.9,
        },
    ]
    monkeypatch.setattr(
        extraction_module,
        "get_groq_client",
        lambda: _fake_groq_client(candidates),
    )
    monkeypatch.setattr(
        extraction_module.memory_service,
        "has_memory_consent",
        AsyncMock(return_value=True),
    )
    monkeypatch.setattr(
        extraction_module.memory_service,
        "has_existing_memory",
        AsyncMock(return_value=False),
    )
    save = AsyncMock(return_value={"id": "memory-1"})
    monkeypatch.setattr(
        extraction_module.memory_service,
        "save_extracted_memory",
        save,
    )

    result = await extraction_module.memory_extraction_service.extract_and_save(
        user_id="user-A",
        conversation_history=[{"role": "user", "content": "I prefer concise explanations."}],
    )

    assert result == [{"id": "memory-1"}]
    save.assert_awaited_once()
