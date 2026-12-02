
import logging
import time
from io import BytesIO
from pathlib import Path

from groq import AsyncGroq

from app.core.config import settings


logger = logging.getLogger(__name__)


# ---------------------------------------------------------
# CONFIGURATION
# ---------------------------------------------------------

WHISPER_MODEL = "whisper-large-v3-turbo"

SUPPORTED_AUDIO_TYPES = {
    "audio/mpeg",
    "audio/mp3",
    "audio/mp4",
    "audio/m4a",
    "audio/wav",
    "audio/x-wav",
    "audio/webm",
    "audio/ogg",
    "audio/flac",
    "audio/aac",
}

MIME_ALIASES = {
    "audio/mp3": "audio/mpeg",
    "audio/x-mp3": "audio/mpeg",
    "audio/x-wav": "audio/wav",
    "audio/wave": "audio/wav",
    "audio/m4a": "audio/mp4",
    "audio/x-m4a": "audio/mp4",
    "video/webm": "audio/webm",
    "video/mp4": "audio/mp4",
}


# ---------------------------------------------------------
# REUSABLE GROQ CLIENT
# ---------------------------------------------------------

_groq_client: AsyncGroq | None = None


def get_groq_client() -> AsyncGroq:
    """Return one reusable asynchronous Groq client."""

    global _groq_client

    if not settings.groq_api_key:
        raise RuntimeError("Groq API key is not configured.")

    if _groq_client is None:
        _groq_client = AsyncGroq(
            api_key=settings.groq_api_key,
        )

        logger.info("Whisper Groq client initialized.")

    return _groq_client


async def close_groq_client() -> None:
    """Close the reusable Groq client during application shutdown."""

    global _groq_client

    if _groq_client is not None:
        await _groq_client.close()
        _groq_client = None

        logger.info("Whisper Groq client closed.")


# ---------------------------------------------------------
# AUDIO TYPE NORMALIZATION
# ---------------------------------------------------------

def normalize_audio_type(
    content_type: str | None,
    filename: str | None = None,
) -> str:
    """Normalize MIME types received from different browsers."""

    mime_type = (
        (content_type or "")
        .split(";", 1)[0]
        .strip()
        .lower()
    )

    mime_type = MIME_ALIASES.get(mime_type, mime_type)

    if mime_type in {"", "application/octet-stream"}:
        extension = Path(filename or "").suffix.lower()

        extension_map = {
            ".mp3": "audio/mpeg",
            ".mpeg": "audio/mpeg",
            ".mp4": "audio/mp4",
            ".m4a": "audio/mp4",
            ".wav": "audio/wav",
            ".webm": "audio/webm",
            ".ogg": "audio/ogg",
            ".flac": "audio/flac",
            ".aac": "audio/aac",
        }

        mime_type = extension_map.get(extension, "")

    return mime_type


# ---------------------------------------------------------
# SPEECH-TO-TEXT
# ---------------------------------------------------------

async def transcribe_audio(
    audio_data: bytes,
    filename: str,
    content_type: str,
) -> str:
    """
    Transcribe audio using Groq Whisper.

    Supports automatic language detection, including:
    - English
    - Hindi
    - Hinglish and mixed-language speech
    - Other languages supported by Whisper

    No language is forced.

    The reusable client maintains its HTTP connection pool
    between transcription requests.
    """

    started_at = time.perf_counter()

    if not audio_data:
        raise ValueError("Audio data cannot be empty.")

    normalized_type = normalize_audio_type(
        content_type,
        filename,
    )

    if normalized_type not in SUPPORTED_AUDIO_TYPES:
        raise ValueError(
            f"Unsupported audio format: "
            f"{normalized_type or content_type}"
        )

    client = get_groq_client()

    try:
        audio_file = BytesIO(audio_data)
        audio_file.name = filename

        transcription = await client.audio.transcriptions.create(
            file=(
                filename,
                audio_file,
                normalized_type,
            ),
            model=WHISPER_MODEL,
            response_format="json",
            temperature=0.0,
        )

        text = (transcription.text or "").strip()

        if not text:
            raise ValueError(
                "No speech could be detected in the audio."
            )

        elapsed_ms = (
            time.perf_counter() - started_at
        ) * 1000

        logger.info(
            "Saara transcription completed: "
            "model=%s duration_ms=%.2f audio_bytes=%d",
            WHISPER_MODEL,
            elapsed_ms,
            len(audio_data),
        )

        return text

    except Exception:
        logger.exception(
            "Saara transcription failed: model=%s",
            WHISPER_MODEL,
        )
        raise
