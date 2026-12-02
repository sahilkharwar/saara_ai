
import pytest

from app.services import voice_service


@pytest.fixture
def mock_stream_dependencies(monkeypatch):
    captured = {}

    async def fake_transcribe_audio(**kwargs):
        return "Hello Saara"

    async def fake_get_vocal_delivery_cues(audio_data):
        return {
            "cue": "elevated_variation",
            "confidence": "moderate",
            "debug_detail": "must not be emitted",
        }

    async def fake_generate_reply_stream(**kwargs):
        captured["response_language"] = kwargs.get("response_language")
        yield "Hello there. "
        yield "How can I help you today?"

    async def fake_generate_speech(
        text,
        language=None,
        output_format="wav",
    ):
        captured["tts_language"] = language
        captured["output_format"] = output_format
        return b"fake-wav-audio-" + text.encode("utf-8")

    monkeypatch.setattr(
        voice_service,
        "transcribe_audio",
        fake_transcribe_audio,
    )
    monkeypatch.setattr(
        voice_service,
        "get_vocal_delivery_cues",
        fake_get_vocal_delivery_cues,
    )

    monkeypatch.setattr(
        voice_service,
        "generate_reply_stream",
        fake_generate_reply_stream,
    )

    monkeypatch.setattr(
        voice_service,
        "generate_speech",
        fake_generate_speech,
    )

    monkeypatch.setattr(
        voice_service,
        "get_safety_response",
        lambda mode: None,
    )
    return captured


def test_response_language_respects_latest_explicit_preference():
    history = [
        {
            "role": "user",
            "content": "Please speak only in English.",
        }
    ]

    assert (
        voice_service.resolve_response_language(
            "Mujhe coffee chahiye.",
            history,
        )
        == "en"
    )
    assert (
        voice_service.resolve_response_language(
            "Please speak in Hindi.",
            history,
        )
        == "hi"
    )
    assert (
        voice_service.resolve_response_language(
            "\u0928\u092e\u0938\u094d\u0924\u0947",
            [],
        )
        == "hi"
    )


@pytest.mark.anyio
async def test_stream_voice_turn_emits_metadata_audio_and_complete(
    mock_stream_dependencies,
):
    events = []

    async for event in voice_service.stream_voice_turn(
        audio_data=b"fake-input-audio",
        filename="test.wav",
        content_type="audio/wav",
        conversation_history=[],
    ):
        events.append(event)

    assert events[0]["type"] == "metadata"
    assert events[0]["transcript"] == "Hello Saara"
    assert "mode" in events[0]
    assert events[0]["vocal_cue"] == {
        "cue": "elevated_variation",
        "confidence": "moderate",
    }

    audio_events = [
        event for event in events
        if event["type"] == "audio"
    ]

    assert len(audio_events) >= 1

    for index, event in enumerate(audio_events):
        assert event["sequence"] == index
        assert isinstance(event["audio"], bytes)
        assert event["audio"]

    assert events[-1]["type"] == "complete"
    assert events[-1]["reply"] == (
        "Hello there. How can I help you today?"
    )
    assert events[-1]["audio_available"] is True
    assert events[-1]["audio_failures"] == 0
    assert events[-1]["audio_format"] == "wav"


@pytest.mark.anyio
async def test_stream_voice_turn_preserves_reply_when_tts_fails(
    mock_stream_dependencies,
    monkeypatch,
):
    async def failing_generate_speech(
        text,
        language=None,
        output_format="wav",
    ):
        raise RuntimeError("Edge temporarily unavailable")

    monkeypatch.setattr(
        voice_service,
        "generate_speech",
        failing_generate_speech,
    )

    events = []

    async for event in voice_service.stream_voice_turn(
        audio_data=b"fake-input-audio",
        filename="test.wav",
        content_type="audio/wav",
        conversation_history=[],
    ):
        events.append(event)

    assert [event for event in events if event["type"] == "audio"] == []
    assert events[-1]["type"] == "complete"
    assert events[-1]["reply"] == "Hello there. How can I help you today?"
    assert events[-1]["audio_available"] is False
    assert events[-1]["audio_failures"] == 2


@pytest.mark.anyio
async def test_stream_voice_turn_keeps_hindi_language_for_reply_and_tts(
    mock_stream_dependencies,
    monkeypatch,
):
    async def fake_hindi_transcription(**kwargs):
        return "\u0928\u092e\u0938\u094d\u0924\u0947"

    monkeypatch.setattr(
        voice_service,
        "transcribe_audio",
        fake_hindi_transcription,
    )

    async for _ in voice_service.stream_voice_turn(
        audio_data=b"fake-input-audio",
        filename="test.wav",
        content_type="audio/wav",
        conversation_history=[],
        audio_output_format="mp3",
    ):
        pass

    assert mock_stream_dependencies["response_language"] == "hi"
    assert mock_stream_dependencies["tts_language"] == "hi"
    assert mock_stream_dependencies["output_format"] == "mp3"


@pytest.mark.anyio
async def test_stream_voice_turn_rejects_empty_audio():
    with pytest.raises(ValueError, match="Incoming audio is empty"):
        async for _ in voice_service.stream_voice_turn(
            audio_data=b"",
            filename="test.wav",
            content_type="audio/wav",
        ):
            pass


@pytest.mark.anyio
async def test_stream_voice_turn_rejects_empty_transcription(
    monkeypatch,
):
    async def fake_transcribe_audio(**kwargs):
        return ""

    monkeypatch.setattr(
        voice_service,
        "transcribe_audio",
        fake_transcribe_audio,
    )

    with pytest.raises(ValueError, match="empty transcript"):
        async for _ in voice_service.stream_voice_turn(
            audio_data=b"fake-input-audio",
            filename="test.wav",
            content_type="audio/wav",
        ):
            pass


@pytest.mark.anyio
async def test_stream_voice_turn_propagates_generation_error(
    monkeypatch,
):
    async def fake_transcribe_audio(**kwargs):
        return "Hello Saara"

    async def failing_reply_stream(**kwargs):
        raise RuntimeError("Groq connection failed")
        yield

    monkeypatch.setattr(
        voice_service,
        "transcribe_audio",
        fake_transcribe_audio,
    )

    monkeypatch.setattr(
        voice_service,
        "generate_reply_stream",
        failing_reply_stream,
    )

    monkeypatch.setattr(
        voice_service,
        "get_safety_response",
        lambda mode: None,
    )

    with pytest.raises(RuntimeError, match="Groq connection failed"):
        async for _ in voice_service.stream_voice_turn(
            audio_data=b"fake-input-audio",
            filename="test.wav",
            content_type="audio/wav",
        ):
            pass
