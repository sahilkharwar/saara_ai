import asyncio
import io
import logging
import os
import re
import shutil
import subprocess
import tempfile
import unicodedata
from pathlib import Path
from typing import Literal

import edge_tts

logger = logging.getLogger(__name__)

DEFAULT_EDGE_VOICE = "hi-IN-SwaraNeural"
PRIMARY_HINDI_VOICE = "hi-IN-SwaraNeural"
FALLBACK_ENGLISH_VOICE = "en-US-JennyNeural"

HINDI_VOICE_LOCALE = "hi-IN"
REQUIRED_VOICE_GENDER = "Female"

MAX_INPUT_LENGTH = 450
EDGE_TTS_TIMEOUT_SECONDS = 25

EDGE_RATE = "+0%"
EDGE_PITCH = "+0Hz"
EDGE_VOLUME = "+0%"

AUDIO_VOLUME = 1.15
AUDIO_PEAK_LIMIT = 0.95

_edge_tts_lock = asyncio.Lock()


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
    "hai", "hain", "ho", "hona", "hoon", "hun", "kaisa", "kaisi",
    "kaise", "kar", "karna", "karo", "karu", "kya", "kyun", "main",
    "matlab", "mera", "mere", "meri", "mujhe", "nahi", "nahin",
    "pasand", "raha", "rahe", "rahi", "samajh", "sahi", "sunao",
    "suno", "theek", "tum", "tumhara", "tumhari", "tumhe", "yaar",
    "yeh", "ye", "woh",
}


_EXPLICIT_LANGUAGE_REQUESTS = {
    "en": re.compile(
        r"\b(?:speak|reply|answer|respond|talk|continue|keep|use|write)"
        r"(?:\s+me)?\s+(?:only\s+)?(?:in\s+)?english\b"
        r"|\benglish\s+only\b",
        re.IGNORECASE,
    ),
    "hi": re.compile(
        r"\b(?:speak|reply|answer|respond|talk|continue|keep|use|write)"
        r"(?:\s+me)?\s+(?:only\s+)?(?:in\s+)?hindi\b"
        r"|\bhindi\s+only\b"
        r"|\b(?:use|write)\s+(?:in\s+)?devanagari\b",
        re.IGNORECASE,
    ),
    "hinglish": re.compile(
        r"\b(?:speak|reply|answer|respond|talk|continue|keep|use|write)"
        r"(?:\s+me)?\s+(?:only\s+)?(?:in\s+)?hinglish\b"
        r"|\b(?:use|write)\s+(?:in\s+)?roman\s+hindi\b",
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
    matches = len(words.intersection(HINGLISH_INDICATORS))
    if matches >= 2:
        return "hinglish"
    if matches == 1 and len(words) <= 10:
        return "hinglish"
    return "en"


async def get_female_hindi_voices(force_refresh: bool = False) -> list[str]:
    return [PRIMARY_HINDI_VOICE]


def get_hindi_voice_candidates() -> list[str]:
    return [PRIMARY_HINDI_VOICE]


_ALLOWED_PUNCTUATION = {
    ".", ",", "?", "!", ";", ":", "\u0964", "'", "\u2019"
}


def prepare_speech_text(text: str) -> str:
    if not isinstance(text, str):
        raise ValueError("Speech text must be a string.")
    text = unicodedata.normalize("NFC", text)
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
    if audio_data[:4] != b"RIFF" or audio_data[8:12] != b"WAVE":
        raise RuntimeError("Generated audio has an invalid WAV header.")
    return audio_data


def _run_ffmpeg(audio_data: bytes) -> bytes:
    ffmpeg = _get_ffmpeg_path()
    audio_filter = f"volume={AUDIO_VOLUME},alimiter=limit={AUDIO_PEAK_LIMIT}"
    with tempfile.TemporaryDirectory(prefix="saara_tts_") as tmp_dir:
        out_wav = Path(tmp_dir) / "out.wav"
        command = [
            ffmpeg, "-hide_banner", "-loglevel", "error", "-y",
            "-i", "pipe:0", "-map_metadata", "-1", "-vn",
            "-af", audio_filter, "-acodec", "pcm_s16le",
            str(out_wav),
        ]
        process = subprocess.run(
            command, input=audio_data, stdout=subprocess.PIPE,
            stderr=subprocess.PIPE, timeout=30, check=False,
        )
        if process.returncode != 0:
            error = process.stderr.decode("utf-8", errors="replace")
            raise RuntimeError(f"FFmpeg audio processing failed: {error}")
        return validate_wav(out_wav.read_bytes())


async def convert_mp3_to_wav(mp3_audio: bytes) -> bytes:
    if not mp3_audio:
        raise RuntimeError("Edge TTS returned empty audio.")
    return await asyncio.to_thread(_run_ffmpeg, mp3_audio)


async def _synthesize_with_voice(text: str, voice: str) -> bytes:
    async with _edge_tts_lock:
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
        default_voice = FALLBACK_ENGLISH_VOICE
        expected_locale = "en-"
    else:
        default_voice = PRIMARY_HINDI_VOICE
        expected_locale = "hi-"

    selected_voice = voice or default_voice
    if not selected_voice.startswith(expected_locale):
        raise ValueError(
            "The selected TTS voice does not match the requested language."
        )

    failures: list[str] = []
    try:
        mp3_audio = await _synthesize_with_voice(
            text=text,
            voice=selected_voice,
        )
        if output_format == "mp3":
            return mp3_audio
        return await convert_mp3_to_wav(mp3_audio)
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
    return None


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
    return await generate_edge_speech(
        text=text,
        voice=voice,
        language=selected_language,
        output_format=output_format,
    )