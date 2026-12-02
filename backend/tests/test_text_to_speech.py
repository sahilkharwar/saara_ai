import asyncio
import io
import wave

import pytest

from app.services import text_to_speech
from app.services.text_to_speech import prepare_speech_text, validate_wav


def test_validate_wav_accepts_valid_wav_audio():
    output = io.BytesIO()
    with wave.open(output, "wb") as wav_file:
        wav_file.setnchannels(1)
        wav_file.setsampwidth(2)
        wav_file.setframerate(16000)
        wav_file.writeframes(b"\x00\x00")

    audio = output.getvalue()
    assert validate_wav(audio) == audio


def test_validate_wav_rejects_invalid_wave_signature():
    with pytest.raises(RuntimeError, match="invalid WAV header"):
        validate_wav(b"RIFF" + b"\x00" * 4 + b"NOPE" + b"\x00" * 36)


def test_english_speech_prefers_english_voice(monkeypatch):
    selected_voices = []

    async def fake_synthesize(text, voice):
        selected_voices.append(voice)
        return b"mp3"

    async def fake_convert(_audio):
        return b"wav"

    monkeypatch.setattr(
        text_to_speech,
        "_synthesize_with_voice",
        fake_synthesize,
    )
    monkeypatch.setattr(
        text_to_speech,
        "convert_mp3_to_wav",
        fake_convert,
    )

    audio = asyncio.run(
        text_to_speech.generate_speech(
            "This reply should remain in English."
        )
    )

    assert selected_voices == [text_to_speech.FALLBACK_ENGLISH_VOICE]
    assert audio == b"wav"


def test_mp3_speech_skips_wav_conversion(monkeypatch):
    async def fake_synthesize(text, voice):
        assert voice == text_to_speech.PRIMARY_HINDI_VOICE
        return b"mp3-audio"

    async def fail_if_converted(_audio):
        raise AssertionError("Live MP3 output should skip WAV conversion.")

    monkeypatch.setattr(
        text_to_speech,
        "_synthesize_with_voice",
        fake_synthesize,
    )
    monkeypatch.setattr(
        text_to_speech,
        "convert_mp3_to_wav",
        fail_if_converted,
    )

    audio = asyncio.run(
        text_to_speech.generate_speech(
            "\u0928\u092e\u0938\u094d\u0924\u0947",
            language="hi",
            output_format="mp3",
        )
    )

    assert audio == b"mp3-audio"


def test_hindi_speech_does_not_fall_back_to_an_english_voice(monkeypatch):
    selected_voices = []

    async def failing_hindi_synthesis(text, voice):
        selected_voices.append(voice)
        raise RuntimeError("Hindi voice temporarily unavailable")

    monkeypatch.setattr(
        text_to_speech,
        "_synthesize_with_voice",
        failing_hindi_synthesis,
    )

    with pytest.raises(RuntimeError, match="All eligible TTS voices failed"):
        asyncio.run(
            text_to_speech.generate_speech(
                "\u0928\u092e\u0938\u094d\u0924\u0947",
                language="hi",
            )
        )

    assert selected_voices == [text_to_speech.PRIMARY_HINDI_VOICE]


def test_english_speech_does_not_fall_back_to_a_hindi_voice(monkeypatch):
    selected_voices = []

    async def failing_english_synthesis(text, voice):
        selected_voices.append(voice)
        raise RuntimeError("English voice temporarily unavailable")

    monkeypatch.setattr(
        text_to_speech,
        "_synthesize_with_voice",
        failing_english_synthesis,
    )

    with pytest.raises(RuntimeError, match="All eligible TTS voices failed"):
        asyncio.run(
            text_to_speech.generate_speech(
                "Hello there.",
                language="en",
            )
        )

    assert selected_voices == [text_to_speech.FALLBACK_ENGLISH_VOICE]


def test_detect_language_honors_explicit_request_for_hindi():
    assert text_to_speech.detect_language("Please speak in Hindi.") == "hi"
    assert text_to_speech.detect_language("Aap kaise ho?") == "hinglish"
    assert text_to_speech.detect_language("Please speak in English.") == "en"


def test_prepare_speech_text_preserves_devanagari_and_removes_emoji():
    assert prepare_speech_text("नमस्ते 👋 दुनिया!") == "नमस्ते दुनिया!"


def test_prepare_speech_text_rejects_non_speakable_fragments():
    with pytest.raises(ValueError, match="no speakable characters"):
        prepare_speech_text("👋 ✨")
