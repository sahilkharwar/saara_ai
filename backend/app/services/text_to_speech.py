import asyncio
import io
import logging
import os
import re
import shutil
import subprocess
import time
import unicodedata
from pathlib import Path
from typing import Literal

import edge_tts
import httpx

from app.core.config import settings

logger = logging.getLogger(__name__)

DEFAULT_EDGE_VOICE = settings.edge_tts_hindi_voice
PRIMARY_HINDI_VOICE = settings.edge_tts_hindi_voice
FALLBACK_ENGLISH_VOICE = settings.edge_tts_english_voice

HINDI_VOICE_LOCALE = "hi-IN"
REQUIRED_VOICE_GENDER = "Female"

MAX_INPUT_LENGTH = 450
EDGE_TTS_TIMEOUT_SECONDS = 25
EDGE_TTS_MAX_CONCURRENCY = 3

CARTESIA_TTS_BYTES_URL = "https://api.cartesia.ai/tts/bytes"
CARTESIA_API_VERSION = "2026-08-14"

EDGE_RATE = "+0%"
EDGE_PITCH = "+0Hz"
EDGE_VOLUME = "+0%"

AUDIO_VOLUME = 1.15
AUDIO_PEAK_LIMIT = 0.95

_edge_tts_semaphore = asyncio.Semaphore(EDGE_TTS_MAX_CONCURRENCY)
_cartesia_client: httpx.AsyncClient | None = None


def _get_cartesia_client() -> httpx.AsyncClient:
    global _cartesia_client
    if _cartesia_client is None or _cartesia_client.is_closed:
        _cartesia_client = httpx.AsyncClient(
            timeout=httpx.Timeout(
                connect=4.0,
                read=settings.cartesia_timeout_seconds,
                write=4.0,
                pool=4.0,
            ),
            limits=httpx.Limits(max_connections=20, max_keepalive_connections=10),
        )
    return _cartesia_client


async def close_cartesia_client() -> None:
    global _cartesia_client
    if _cartesia_client is not None and not _cartesia_client.is_closed:
        await _cartesia_client.aclose()
    _cartesia_client = None


def _find_ffmpeg() -> str | None:
    candidates = [
        shutil.which("ffmpeg"),
        os.environ.get("FFMPEG_PATH"),
    ]
    winget_packages = (
        Path.home() / "AppData" / "Local" / "Microsoft" / "WinGet" / "Packages"
    )
    if winget_packages.is_dir():
        for package_dir in winget_packages.glob("Gyan.FFmpeg.Shared_*"):
            candidates.extend(
                str(path)
                for path in package_dir.glob("ffmpeg-*-full_build*/bin/ffmpeg.exe")
            )
    for candidate in candidates:
        if candidate and Path(candidate).is_file():
            return str(candidate)
    return None


FFMPEG_PATH = _find_ffmpeg()


def _get_ffmpeg_path() -> str:
    global FFMPEG_PATH
    if not FFMPEG_PATH or not os.path.isfile(FFMPEG_PATH):
        FFMPEG_PATH = _find_ffmpeg()
    if not FFMPEG_PATH or not os.path.isfile(FFMPEG_PATH):
        raise RuntimeError(
            "FFmpeg was not found. Install FFmpeg, add it to PATH, "
            "or set the FFMPEG_PATH environment variable."
        )
    return FFMPEG_PATH


HINGLISH_INDICATORS = {
    "aap", "aapka", "aapki", "aapko", "abhi", "acha", "achha",
    "aaj", "arre", "bahut", "batao", "bilkul", "bohot", "chahiye",
    "haan", "han", "ji", "namaskar", "namaste",
    "hai", "hain", "ho", "hona", "hoon", "hun", "kaisa", "kaisi",
    "kaise", "kar", "karna", "karo", "karu", "kya", "kyun", "main",
    "matlab", "mera", "mere", "meri", "mujhe", "mujhse", "nahi", "nahin",
    "pasand", "raha", "rahe", "rahi", "samajh", "sahi", "sunao",
    "suno", "theek", "thoda", "tum", "tumhara", "tumhari", "tumhe", "yaar",
    "yeh", "ye", "woh",
}
HINGLISH_STRONG_INDICATORS = {
    "aap", "aapka", "aapki", "aapko", "bahut", "bohot", "chahiye",
    "kyunki", "lagta", "lagti", "mera", "mere", "meri", "mujhe",
    "mujhse", "nahi", "nahin", "pasand", "raha", "rahi", "thoda",
    "tumhara", "tumhari", "tumhe", "yaar",
}


_EXPLICIT_LANGUAGE_REQUESTS = {
    "en": re.compile(
        r"\b(?:speak|reply|answer|respond|talk|continue|keep|use|write)"
        r"(?:\s+me)?\s+(?:(?:speaking|talking)\s+)?"
        r"(?:only\s+)?(?:in\s+)?english\b"
        r"|\benglish\s+(?:only|please)\b"
        r"|\b(?:switch|change)(?:\s+the\s+language)?\s+to\s+english\b"
        r"|(?:अंग्रेज़ी|अंग्रेजी)\s+में\s+(?:बोलो|बात|जवाब|उत्तर|लिखो)",
        re.IGNORECASE,
    ),
    "hi": re.compile(
        r"\b(?:speak|reply|answer|respond|talk|continue|keep|use|write)"
        r"(?:\s+me)?\s+(?:(?:speaking|talking)\s+)?"
        r"(?:only\s+)?(?:in\s+)?hindi\b"
        r"|\bhindi\s+only\b"
        r"|\bhindi\s+please\b"
        r"|\b(?:switch|change)(?:\s+the\s+language)?\s+to\s+hindi\b"
        r"|\bhindi\s+mein\s+(?:bolo|baat\s+karo|jawab\s+do|likho)\b"
        r"|\b(?:use|write)\s+(?:in\s+)?devanagari\b"
        r"|हिंदी\s+में\s+(?:बोलो|बात|जवाब|उत्तर|लिखो)",
        re.IGNORECASE,
    ),
    "hinglish": re.compile(
        r"\b(?:speak|reply|answer|respond|talk|continue|keep|use|write)"
        r"(?:\s+me)?\s+(?:(?:speaking|talking)\s+)?"
        r"(?:only\s+)?(?:in\s+)?hinglish\b"
        r"|\bhinglish\s+please\b"
        r"|\b(?:switch|change)(?:\s+the\s+language)?\s+to\s+hinglish\b"
        r"|\bhinglish\s+mein\s+(?:bolo|baat\s+karo|jawab\s+do|likho)\b"
        r"|\b(?:use|write)\s+(?:in\s+)?roman\s+hindi\b"
        r"|हिंग्लिश\s+में\s+(?:बोलो|बात|जवाब|लिखो)"
        r"|रोमन\s+हिंदी\s+में\s+(?:बोलो|बात|जवाब|लिखो)",
        re.IGNORECASE,
    ),
}


def detect_explicit_language(text: str) -> str | None:
    if not text or not text.strip():
        return None
    requested_languages = [
        (match.start(), language)
        for language, pattern in _EXPLICIT_LANGUAGE_REQUESTS.items()
        if (match := pattern.search(text)) is not None
    ]
    if requested_languages:
        return max(requested_languages)[1]
    return None


def detect_language(text: str) -> str:
    if not text or not text.strip():
        return "en"

    requested_language = detect_explicit_language(text)
    if requested_language:
        return requested_language

    if re.search(r"[\u0900-\u097F]", text):
        return "hi"

    words = set(re.findall(r"[a-zA-Z]+", text.lower()))
    matches = words.intersection(HINGLISH_INDICATORS)
    if len(matches) >= 2 or words.intersection(HINGLISH_STRONG_INDICATORS):
        return "hinglish"
    if len(matches) == 1 and len(words) <= 10:
        return "hinglish"
    return "en"


async def get_female_hindi_voices(force_refresh: bool = False) -> list[str]:
    return [settings.edge_tts_hindi_voice]


def get_hindi_voice_candidates() -> list[str]:
    return [settings.edge_tts_hindi_voice]


_ALLOWED_PUNCTUATION = {
    ".", ",", "?", "!", ";", ":", "\u0964", "'", "\u2019"
}
_MARKDOWN_OR_HTML_HINT = re.compile(
    r"[`*_~<>|#\[\]]|https?://|www\.|\.{2,}|[\u2014\u2013]"
)


def prepare_speech_text(text: str) -> str:
    if not isinstance(text, str):
        raise ValueError("Speech text must be a string.")
    text = unicodedata.normalize("NFC", text)
    if _MARKDOWN_OR_HTML_HINT.search(text):
        text = re.sub(r"```[\s\S]*?```", " ", text).replace("```", " ")
        text = re.sub(r"`[^`]*`", " ", text)
        text = re.sub(r"(?:https?://|www\.)\S+", " ", text, flags=re.IGNORECASE)
        text = re.sub(r"\[([^\]]+)\]\([^)]+\)", r"\1", text)
        text = re.sub(r"<[^>]*>", " ", text)
        text = re.sub(r"^\s{0,3}#{1,6}\s*", "", text, flags=re.MULTILINE)
        text = re.sub(r"^\s*[-+*]\s+", "", text, flags=re.MULTILINE)
        text = re.sub(r"[*_~>|]+", " ", text)
        text = re.sub(r"\.{2,}|[\u2014\u2013]+", ", ", text)

    text = re.sub(r"(?i)\b(?:undefined|null|none|nan)\b", " ", text)
    if any(sym in text for sym in ("\u20b9", "$", "\u20ac", "\u00a3")):
        text = (
            text.replace("\u20b9", " \u0930\u0941\u092a\u092f\u0947 ")
            .replace("$", " dollars ")
            .replace("\u20ac", " euros ")
            .replace("\u00a3", " pounds ")
        )

    cleaned = []
    for char in text:
        category = unicodedata.category(char)
        if (
            category[0] in {"L", "M", "N"}
            or char.isspace()
            or char in _ALLOWED_PUNCTUATION
        ):
            cleaned.append(char)
        else:
            cleaned.append(" ")
    text = "".join(cleaned)
    text = re.sub(r"([,.!?;:\u0964])\1+", r"\1", text)
    text = re.sub(r"\s+", " ", text).strip()
    text = re.sub(r"\s+([,.!?;:\u0964])", r"\1", text)
    text = re.sub(r"([,.!?;:\u0964])(?=\S)", r"\1 ", text)
    text = re.sub(r"\s+", " ", text).strip()
    if not any(unicodedata.category(char)[0] in {"L", "N"} for char in text):
        raise ValueError("Speech text contains no speakable characters.")
    return text


def validate_wav(audio_data: bytes) -> bytes:
    if not audio_data or len(audio_data) < 44:
        raise RuntimeError("Generated audio is empty or incomplete.")
    if audio_data[:4] != b"RIFF" or audio_data != b"WAVE":
        raise RuntimeError("Generated audio has an invalid WAV header.")
    return audio_data


def _run_ffmpeg(audio_data: bytes) -> bytes:
    ffmpeg = _get_ffmpeg_path()
    audio_filter = f"volume={AUDIO_VOLUME},alimiter=limit={AUDIO_PEAK_LIMIT}"
    command = [
        ffmpeg, "-nostdin", "-hide_banner", "-loglevel", "error", "-y",
        "-i", "pipe:0", "-map_metadata", "-1", "-vn",
        "-af", audio_filter, "-acodec", "pcm_s16le",
        "-f", "wav", "pipe:1",
    ]
    process = subprocess.run(
        command,
        input=audio_data,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        timeout=30,
        check=False,
    )
    if process.returncode != 0:
        error = process.stderr.decode("utf-8", errors="replace")
        raise RuntimeError(f"FFmpeg audio processing failed: {error}")
    return validate_wav(process.stdout)


async def convert_mp3_to_wav(mp3_audio: bytes) -> bytes:
    if not mp3_audio:
        raise RuntimeError("Edge TTS returned empty audio.")
    return await asyncio.to_thread(_run_ffmpeg, mp3_audio)


def _resolve_cartesia_voice_and_language(
    selected_language: str,
    voice: str | None = None,
) -> tuple[str, str]:
    if selected_language not in {"en", "hi", "hinglish"}:
        selected_language = detect_language(selected_language)

    cartesia_language = "en" if selected_language == "en" else "hi"
    if selected_language == "en":
        configured_voice = settings.cartesia_english_voice_id
    else:
        configured_voice = settings.cartesia_hindi_voice_id

    if not configured_voice or not configured_voice.strip():
        language_name = "English" if selected_language == "en" else "Hindi"
        raise RuntimeError(
            f"The Cartesia {language_name} voice ID is not configured."
        )

    voice_id = configured_voice.strip()
    if voice is not None and voice.strip() and voice.strip() != voice_id:
        raise ValueError(
            "The requested Cartesia voice does not match the configured language voice."
        )
    return voice_id, cartesia_language


def _resolve_edge_voice(
    selected_language: str,
    voice: str | None = None,
) -> str:
    if selected_language not in {"en", "hi", "hinglish"}:
        selected_language = detect_language(selected_language)

    if selected_language == "en":
        configured_voice = settings.edge_tts_english_voice
        expected_locale = "en-"
    else:
        configured_voice = settings.edge_tts_hindi_voice
        expected_locale = "hi-"

    selected_voice = configured_voice.strip()
    if not selected_voice.startswith(expected_locale):
        raise RuntimeError(
            "The configured Edge TTS voice does not match the response language."
        )
    if voice is not None and voice.strip() and voice.strip() != selected_voice:
        raise ValueError(
            "The requested Edge TTS voice is not configured."
        )
    return selected_voice


async def generate_cartesia_speech(
    text: str,
    voice: str | None = None,
    language: str | None = None,
    output_format: Literal["wav", "mp3"] = "wav",
) -> bytes:
    if output_format not in {"wav", "mp3"}:
        raise ValueError("Unsupported TTS output format.")

    api_key = (settings.cartesia_api_key or "").strip().strip('"').strip("'")
    if not api_key:
        raise RuntimeError("Cartesia API key is not configured.")

    selected_language = (
        language
        if language in {"en", "hi", "hinglish"}
        else detect_language(text)
    )
    voice_id, cartesia_language = _resolve_cartesia_voice_and_language(
        selected_language=selected_language,
        voice=voice,
    )
    model_id = settings.cartesia_model.strip()
    if not model_id:
        raise RuntimeError("The Cartesia TTS model is not configured.")

    if output_format == "mp3":
        fmt_payload: dict[str, object] = {
            "container": "mp3",
            "sample_rate": 44100,
            "bit_rate": 128000,
        }
    else:
        fmt_payload = {
            "container": "wav",
            "encoding": "pcm_s16le",
            "sample_rate": 44100,
        }

    payload = {
        "model_id": model_id,
        "transcript": text,
        "voice": {
            "mode": "id",
            "id": voice_id,
        },
        "language": cartesia_language,
        "output_format": fmt_payload,
    }

    headers = {
        "X-API-Key": api_key,
        "Authorization": f"Bearer {api_key}",
        "Cartesia-Version": CARTESIA_API_VERSION,
        "Content-Type": "application/json",
    }

    client = _get_cartesia_client()
    response = await client.post(
        CARTESIA_TTS_BYTES_URL,
        json=payload,
        headers=headers,
    )
    if response.status_code >= 400:
        detail = response.text[:240]
        raise RuntimeError(
            f"Cartesia TTS HTTP {response.status_code}: {detail}"
        )

    audio = response.content
    if not audio:
        raise RuntimeError("Cartesia TTS returned empty audio.")
    if output_format == "wav":
        return validate_wav(audio)
    return audio


async def _synthesize_with_voice(text: str, voice: str) -> bytes:
    async with _edge_tts_semaphore:
        communicator = edge_tts.Communicate(
            text=text, voice=voice, rate=EDGE_RATE,
            volume=EDGE_VOLUME, pitch=EDGE_PITCH,
        )
        audio_stream = io.BytesIO()
        async with asyncio.timeout(EDGE_TTS_TIMEOUT_SECONDS):
            async for chunk in communicator.stream():
                if chunk.get("type") == "audio":
                    audio_stream.write(chunk["data"])
        audio = audio_stream.getvalue()
        if not audio:
            raise RuntimeError(f"Edge TTS returned empty audio for {voice}.")
        return audio


async def generate_edge_speech(
    text: str,
    voice: str | None = None,
    language: str | None = None,
    output_format: Literal["wav", "mp3"] = "wav",
) -> bytes:
    if output_format not in {"wav", "mp3"}:
        raise ValueError("Unsupported TTS output format.")

    selected_language = (
        language
        if language in {"en", "hi", "hinglish"}
        else detect_language(text)
    )
    if selected_language == "en":
        expected_locale = "en-"
    else:
        expected_locale = "hi-"

    selected_voice = _resolve_edge_voice(selected_language, voice)
    if not selected_voice.startswith(expected_locale):
        raise ValueError(
            "The selected TTS voice does not match the requested language."
        )

    failures: list[str] = []
    t0 = time.perf_counter()
    try:
        mp3_audio = await _synthesize_with_voice(
            text=text,
            voice=selected_voice,
        )
        edge_ms = (time.perf_counter() - t0) * 1000.0
        if output_format == "mp3":
            logger.info(
                "Edge TTS synthesized segment. language=%s voice=%s chars=%d format=mp3 edge_ms=%.1f",
                selected_language,
                selected_voice,
                len(text),
                edge_ms,
            )
            return mp3_audio

        t_ff = time.perf_counter()
        wav_audio = await convert_mp3_to_wav(mp3_audio)
        ffmpeg_ms = (time.perf_counter() - t_ff) * 1000.0
        total_ms = (time.perf_counter() - t0) * 1000.0
        logger.info(
            "Edge TTS synthesized segment. language=%s voice=%s chars=%d format=wav edge_ms=%.1f ffmpeg_ms=%.1f total_ms=%.1f",
            selected_language,
            selected_voice,
            len(text),
            edge_ms,
            ffmpeg_ms,
            total_ms,
        )
        return wav_audio
    except asyncio.CancelledError:
        raise
    except Exception as error:
        failures.append(f"{selected_voice}: {type(error).__name__}: {error}")
        logger.warning(
            "TTS voice failed. Voice=%s, Error=%s",
            selected_voice,
            error,
        )
    raise RuntimeError("All eligible TTS voices failed. " + " | ".join(failures))


async def close_groq_client() -> None:
    await close_cartesia_client()


async def generate_speech(
    text: str,
    voice: str | None = None,
    language: str | None = None,
    output_format: Literal["wav", "mp3"] = "wav",
) -> bytes:
    if not isinstance(text, str) or not text.strip():
        raise ValueError("Speech text cannot be empty.")
    text = prepare_speech_text(text)
    if len(text) > MAX_INPUT_LENGTH:
        raise ValueError(f"Speech text exceeds the {MAX_INPUT_LENGTH}-character limit.")
    selected_language = (
        language.strip().lower()
        if isinstance(language, str) and language.strip()
        else detect_language(text)
    )
    if selected_language not in {"en", "hi", "hinglish"}:
        selected_language = detect_language(text)

    provider = (
        os.getenv("TTS_PROVIDER")
        or getattr(settings, "tts_provider", None)
        or "edge"
    ).strip().lower()

    if provider == "edge":
        resolved_voice = _resolve_edge_voice(selected_language)
        if voice and voice.strip() == resolved_voice:
            resolved_voice = _resolve_edge_voice(selected_language, voice)
        return await generate_edge_speech(
            text=text,
            voice=resolved_voice,
            language=selected_language,
            output_format=output_format,
        )

    if provider == "cartesia":
        if not (settings.cartesia_api_key or "").strip():
            raise RuntimeError("Cartesia API key is not configured.")
        _resolve_cartesia_voice_and_language(selected_language, voice)
        try:
            return await generate_cartesia_speech(
                text=text,
                voice=voice,
                language=selected_language,
                output_format=output_format,
            )
        except asyncio.CancelledError:
            raise
        except Exception as error:
            if not settings.cartesia_fallback_enabled:
                logger.error(
                    "Cartesia primary TTS failed; fallback is disabled. "
                    "model=%s language=%s error_type=%s",
                    settings.cartesia_model,
                    selected_language,
                    type(error).__name__,
                )
                raise
            edge_voice = _resolve_edge_voice(selected_language)
            logger.warning(
                "Cartesia primary TTS failed; using explicitly enabled "
                "Edge fallback. language=%s voice=%s error_type=%s",
                selected_language,
                edge_voice,
                type(error).__name__,
            )
            return await generate_edge_speech(
                text=text,
                voice=edge_voice,
                language=selected_language,
                output_format=output_format,
            )

    raise ValueError(f"Unsupported TTS provider: {provider}")