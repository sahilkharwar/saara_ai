import pytest

from app.services import voice_service


@pytest.fixture
def mock_voice_pipeline(monkeypatch):
    captured = {}

    # Keep the real helper so its exception-handling behavior can be tested.
    captured["real_memory_helper"] = voice_service.get_voice_memory_context

    async def fake_transcribe_audio(**kwargs):
        return "Hello Mizu"

    async def fake_generate_reply(**kwargs):
        captured["memory_context"] = kwargs.get("memory_context", "")
        return "Hello! How can I help you?"

    async def fake_generate_reply_stream(**kwargs):
        captured["memory_context"] = kwargs.get("memory_context", "")
        yield "Hello! "
        yield "How can I help you?"

    async def fake_generate_speech(
        text,
        language=None,
        output_format="wav",
    ):
        return b"fake-audio"

    async def fake_memory_context(user_id, limit=10):
        captured["user_id"] = user_id
        return captured.get("mock_memory", "")

    monkeypatch.setattr(
        voice_service, "transcribe_audio", fake_transcribe_audio
    )
    monkeypatch.setattr(
        voice_service, "generate_reply", fake_generate_reply
    )
    monkeypatch.setattr(
        voice_service, "generate_reply_stream",
        fake_generate_reply_stream,
    )
    monkeypatch.setattr(
        voice_service, "generate_speech", fake_generate_speech
    )
    monkeypatch.setattr(
        voice_service,
        "get_safety_response",
        lambda mode, response_language=None: None,
    )
    monkeypatch.setattr(
        voice_service, "get_voice_memory_context", fake_memory_context
    )

    return captured


@pytest.mark.anyio
async def test_stream_voice_turn_passes_user_memory(
    mock_voice_pipeline,
):
    mock_voice_pipeline["mock_memory"] = (
        "The user prefers concise explanations."
    )

    events = []

    async for event in voice_service.stream_voice_turn(
        audio_data=b"fake-audio",
        filename="test.wav",
        content_type="audio/wav",
        conversation_history=[],
        user_id="user-123",
    ):
        events.append(event)

    assert mock_voice_pipeline["user_id"] == "user-123"
    assert (
        mock_voice_pipeline["memory_context"]
        == "The user prefers concise explanations."
    )
    assert events[-1]["type"] == "complete"


@pytest.mark.anyio
async def test_stream_voice_turn_without_memory(
    mock_voice_pipeline,
):
    mock_voice_pipeline["mock_memory"] = ""

    async for _ in voice_service.stream_voice_turn(
        audio_data=b"fake-audio",
        filename="test.wav",
        content_type="audio/wav",
        conversation_history=[],
        user_id="user-456",
    ):
        pass

    assert mock_voice_pipeline["user_id"] == "user-456"
    assert mock_voice_pipeline["memory_context"] == ""


@pytest.mark.anyio
async def test_stream_voice_turn_does_not_share_user_memory(
    mock_voice_pipeline,
):
    user_memories = {
        "user-A": "User A likes Python.",
        "user-B": "User B prefers Java.",
    }

    async def isolated_memory_context(user_id, limit=10):
        return user_memories.get(user_id, "")

    from unittest.mock import patch

    with patch.object(
        voice_service,
        "get_voice_memory_context",
        isolated_memory_context,
    ):
        for user_id, expected_memory in user_memories.items():
            async for _ in voice_service.stream_voice_turn(
                audio_data=b"fake-audio",
                filename="test.wav",
                content_type="audio/wav",
                conversation_history=[],
                user_id=user_id,
            ):
                pass

            assert (
                mock_voice_pipeline["memory_context"]
                == expected_memory
            )


@pytest.mark.anyio
async def test_memory_retrieval_failure_does_not_break_voice(
    mock_voice_pipeline,
    monkeypatch,
):
    async def failing_memory_retrieval(user_id, limit=10):
        raise RuntimeError("Memory database unavailable")

    # Restore the real helper; make its underlying memory lookup fail.
    monkeypatch.setattr(
        voice_service,
        "get_voice_memory_context",
        mock_voice_pipeline["real_memory_helper"],
    )
    monkeypatch.setattr(
        voice_service.memory_service,
        "build_consented_memory_context",
        failing_memory_retrieval,
    )

    events = []

    async for event in voice_service.stream_voice_turn(
        audio_data=b"fake-audio",
        filename="test.wav",
        content_type="audio/wav",
        conversation_history=[],
        user_id="user-789",
    ):
        events.append(event)

    assert mock_voice_pipeline["memory_context"] == ""
    assert events[-1]["type"] == "complete"
    assert events[-1]["reply"] == "Hello! How can I help you?"
