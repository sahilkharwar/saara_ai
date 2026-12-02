
from types import SimpleNamespace

import pytest

from app.services import voice_service


@pytest.mark.anyio
async def test_process_voice_turn_passes_user_memory(monkeypatch):
    captured = {}

    async def fake_transcribe_audio(**kwargs):
        return "Hello Saara"

    async def fake_memory_context(user_id):
        captured["user_id"] = user_id
        return "The user prefers concise explanations."

    async def fake_generate_reply(**kwargs):
        captured["memory_context"] = kwargs.get("memory_context", "")
        captured["response_language"] = kwargs.get("response_language")
        return "Hello! How can I help you?"

    async def fake_generate_response_audio(text, language=None):
        captured["tts_language"] = language
        return b"fake-wav-audio"

    monkeypatch.setattr(
        voice_service, "transcribe_audio", fake_transcribe_audio
    )
    monkeypatch.setattr(
        voice_service, "get_voice_memory_context", fake_memory_context
    )
    monkeypatch.setattr(
        voice_service, "generate_reply", fake_generate_reply
    )
    monkeypatch.setattr(
        voice_service, "generate_response_audio",
        fake_generate_response_audio,
    )
    monkeypatch.setattr(
        voice_service,
        "detect_conversation_mode",
        lambda transcript: SimpleNamespace(value="general"),
    )
    monkeypatch.setattr(
        voice_service, "get_safety_response", lambda mode: None
    )

    result = await voice_service.process_voice_turn(
        audio_data=b"fake-audio",
        filename="test.wav",
        content_type="audio/wav",
        conversation_history=[],
        user_id="user-123",
    )

    assert captured["user_id"] == "user-123"
    assert captured["memory_context"] == (
        "The user prefers concise explanations."
    )
    assert captured["response_language"] == "en"
    assert captured["tts_language"] == "en"
    assert result["reply"] == "Hello! How can I help you?"
    assert result["audio"] == b"fake-wav-audio"
