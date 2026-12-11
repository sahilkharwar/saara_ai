import asyncio
import contextlib
import hashlib
import json
import logging
import math
import ssl
import time
from pathlib import PurePath

import httpx
from fastapi import APIRouter, WebSocket, WebSocketDisconnect

from app.core.config import settings
from app.repositories.conversation_repository import (
    DAILY_VOICE_LIMIT_DETAIL,
    conversation_repository,
)
from app.repositories.voice_session_repository import voice_session_repository
from app.services.acoustic_emotion_service import sanitize_vocal_cue
from app.services.speech_to_text import (
    SUPPORTED_AUDIO_TYPES,
    normalize_audio_type,
)
from app.services.voice_context_cache import voice_context_cache
from app.services.voice_service import stream_voice_turn

logger = logging.getLogger(__name__)

router = APIRouter(tags=["Live Voice"])

MAX_AUDIO_BYTES = settings.max_audio_size_bytes
MAX_AUDIO_CHUNKS = 2000
MAX_CONTROL_MESSAGE_BYTES = 16 * 1024
AUTH_TIMEOUT_SECONDS = 10
AUDIO_TIMEOUT_SECONDS = 60
USAGE_STATUS_REFRESH_SECONDS = 15
MAX_FILENAME_LENGTH = 100

DEFAULT_FILENAME = "recording.webm"
DEFAULT_CONTENT_TYPE = "audio/webm"

ALLOWED_EXTENSIONS = {
    ".mp3",
    ".mpeg",
    ".mp4",
    ".m4a",
    ".wav",
    ".webm",
    ".ogg",
    ".flac",
    ".aac",
}

_background_tasks: set[asyncio.Task] = set()


def _fire_and_forget(coro, *, name: str) -> None:
    task = asyncio.create_task(coro, name=name)
    _background_tasks.add(task)

    def _done(done_task: asyncio.Task) -> None:
        _background_tasks.discard(done_task)
        if done_task.cancelled():
            return
        exc = done_task.exception()
        if exc is not None:
            logger.error(
                "Live voice background task failed: task=%s",
                name,
                exc_info=(type(exc), exc, exc.__traceback__),
            )

    task.add_done_callback(_done)


async def _warm_context_cache(user_id: str) -> None:
    """Warm memory and identity caches in the background on session start."""
    with contextlib.suppress(Exception):
        from app.services.voice_service import (
            get_voice_identity_context,
            get_voice_memory_context,
        )

        await asyncio.gather(
            get_voice_memory_context(user_id),
            get_voice_identity_context(user_id),
        )


@router.websocket("/voice/live")
async def live_voice(websocket: WebSocket):
    origin = websocket.headers.get("origin")
    if origin is not None and origin not in settings.cors_origins:
        logger.warning("Live voice: WebSocket origin rejected.")
        await websocket.close(code=1008)
        return

    await websocket.accept()
    logger.info("Live voice: WebSocket accepted; awaiting authentication.")

    processing_task: asyncio.Task | None = None
    usage_session_id: str | None = None
    user_id: str | None = None

    try:
        # 1. Authenticate using the single-use session ticket.
        try:
            auth_frame = await asyncio.wait_for(
                websocket.receive(),
                timeout=AUTH_TIMEOUT_SECONDS,
            )
        except asyncio.TimeoutError:
            await websocket.close(code=4401)
            return

        if auth_frame.get("type") == "websocket.disconnect":
            return

        auth_text = auth_frame.get("text")
        if not isinstance(auth_text, str):
            await websocket.close(code=4401)
            return
        if len(auth_text.encode("utf-8")) > MAX_CONTROL_MESSAGE_BYTES:
            await websocket.close(code=1009)
            return
        try:
            auth_message = json.loads(auth_text)
        except json.JSONDecodeError:
            await websocket.close(code=4401)
            return

        logger.info(
            "Live voice: authentication frame received; type=%s ticket_present=%s",
            auth_message.get("type") if isinstance(auth_message, dict) else "invalid",
            bool(auth_message.get("ticket")) if isinstance(auth_message, dict) else False,
        )

        if not isinstance(auth_message, dict):
            await websocket.close(code=4401)
            return

        if auth_message.get("type") != "authenticate":
            await websocket.close(code=4401)
            return

        ticket = auth_message.get("ticket")

        if not isinstance(ticket, str) or not ticket.strip():
            await websocket.close(code=4401)
            return

        token_hash = hashlib.sha256(
            ticket.encode("utf-8")
        ).hexdigest()

        session = await voice_session_repository.consume_ticket(token_hash)
        logger.info("Live voice: ticket valid=%s.", session is not None)

        if session is None:
            await websocket.close(code=4401)
            return

        user_id = session["user_id"]
        conversation_id = session["conversation_id"]

        # 2. Verify conversation ownership and daily quota concurrently.
        conversation, (is_limit_reached, remaining_seconds) = (
            await asyncio.gather(
                conversation_repository.get_conversation(
                    conversation_id=conversation_id,
                    user_id=user_id,
                ),
                conversation_repository.get_daily_usage_status(user_id),
            )
        )

        logger.info(
            "Live voice: conversation ownership verified=%s.",
            conversation is not None,
        )

        if conversation is None:
            await websocket.close(code=4403)
            return

        if is_limit_reached:
            await websocket.send_json({
                "type": "session_expired",
                "detail": DAILY_VOICE_LIMIT_DETAIL,
                "remaining_seconds": 0,
            })
            await websocket.close(code=4403)
            return

        usage_session_id = (
            await conversation_repository.start_daily_voice_session(
                user_id=user_id,
                conversation_id=conversation_id,
            )
        )

        # Warm memory/identity cache in the background right after session starts.
        _fire_and_forget(
            _warm_context_cache(user_id),
            name="mizu-warm-voice-cache",
        )

        await websocket.send_json({
            "type": "session_ready",
            "conversation_id": conversation_id,
            "remaining_seconds": remaining_seconds,
        })
        logger.info("Live voice: session_ready sent.")
        event_loop = asyncio.get_running_loop()
        quota_deadline = event_loop.time() + remaining_seconds
        next_usage_status_refresh = (
            event_loop.time() + USAGE_STATUS_REFRESH_SECONDS
        )

        # 3. Receive audio and control events.
        audio_chunks: list[bytes] = []
        total_bytes = 0
        chunk_count = 0
        filename = DEFAULT_FILENAME
        content_type = DEFAULT_CONTENT_TYPE
        audio_started = False
        audio_upload_started_at: float | None = None
        page_context: dict[str, object] | None = None

        async def process_audio_turn(
            audio_data: bytes,
            turn_filename: str,
            turn_content_type: str,
            turn_page_context: dict[str, object] | None,
        ):
            """
            Run the progressive voice pipeline.

            Transcript metadata, MP3 segments and final response are
            forwarded as soon as the service yields each event.
            """
            nonlocal processing_task
            try:
                # Fetch recent messages with a small limit for low-latency turns.
                history_result = await conversation_repository.get_messages(
                    conversation_id=conversation_id,
                    user_id=user_id,
                    skip=0,
                    limit=12,
                )

                if (
                    not isinstance(history_result, tuple)
                    or len(history_result) != 2
                    or history_result[0] is None
                ):
                    raise RuntimeError(
                        "Unable to retrieve conversation history."
                    )

                messages, _ = history_result

                history = [
                    {
                        "role": item["role"],
                        "content": item["content"],
                    }
                    for item in messages
                    if isinstance(item, dict)
                    and item.get("role") in ("user", "assistant")
                    and item.get("content")
                ]

                transcript: str | None = None
                turn_completed = False

                # Consume the progressive pipeline.
                async for event in stream_voice_turn(
                    audio_data=audio_data,
                    filename=turn_filename,
                    content_type=turn_content_type,
                    conversation_history=history,
                    user_id=user_id,
                    page_context=turn_page_context,
                    audio_output_format="mp3",
                ):
                    if not isinstance(event, dict):
                        raise RuntimeError(
                            "Voice service returned an invalid event."
                        )

                    event_type = event.get("type")

                    # The service has finished transcription.
                    if event_type == "metadata":
                        event_transcript = event.get("transcript")
                        mode = event.get("mode")

                        if (
                            not isinstance(event_transcript, str)
                            or not event_transcript.strip()
                        ):
                            raise RuntimeError(
                                "Voice service returned an empty transcript."
                            )

                        transcript = event_transcript

                        message: dict[str, object] = {
                            "type": "transcript",
                            "text": transcript,
                            "mode": mode,
                        }
                        vocal_cue = sanitize_vocal_cue(
                            event.get("vocal_cue")
                        )
                        if vocal_cue is not None:
                            message["vocal_cue"] = vocal_cue
                        await websocket.send_json(message)

                    # Forward each independently playable MP3 segment.
                    elif event_type == "audio":
                        audio_segment = event.get("audio")

                        if (
                            not isinstance(audio_segment, bytes)
                            or not audio_segment
                        ):
                            raise RuntimeError(
                                "Voice service returned an invalid audio segment."
                            )

                        await websocket.send_bytes(audio_segment)

                    # Send response immediately and persist turns in background.
                    elif event_type == "complete":
                        reply = event.get("reply")
                        mode = event.get("mode")

                        if not isinstance(transcript, str):
                            raise RuntimeError(
                                "Voice service completed without transcript metadata."
                            )

                        if not isinstance(reply, str) or not reply.strip():
                            raise RuntimeError(
                                "Voice service returned an empty response."
                            )

                        current_task = asyncio.current_task()

                        if current_task and current_task.cancelling():
                            return

                        _fire_and_forget(
                            conversation_repository.add_message(
                                conversation_id=conversation_id,
                                user_id=user_id,
                                role="user",
                                content=transcript,
                            ),
                            name="mizu-live-save-user",
                        )
                        _fire_and_forget(
                            conversation_repository.add_message(
                                conversation_id=conversation_id,
                                user_id=user_id,
                                role="assistant",
                                content=reply,
                            ),
                            name="mizu-live-save-assistant",
                        )

                        await websocket.send_json({
                            "type": "response",
                            "text": reply,
                            "mode": mode,
                            "audio_format": event.get("audio_format", "mp3"),
                            "audio_available": event.get(
                                "audio_available",
                                False,
                            ),
                            "audio_failures": event.get(
                                "audio_failures",
                                0,
                            ),
                        })

                        remaining_seconds = max(
                            0,
                            math.ceil(quota_deadline - event_loop.time()),
                        )
                        is_limit_reached = remaining_seconds == 0
                        await websocket.send_json({
                            "type": "turn_complete",
                            "remaining_seconds": remaining_seconds,
                        })

                        turn_completed = True
                        if is_limit_reached:
                            await websocket.send_json({
                                "type": "session_expired",
                                "detail": DAILY_VOICE_LIMIT_DETAIL,
                                "remaining_seconds": 0,
                            })
                            await websocket.close(code=4403)
                        break

                    else:
                        raise RuntimeError(
                            f"Unsupported voice service event: {event_type}"
                        )

                if not turn_completed:
                    raise RuntimeError(
                        "Voice service ended without completing the turn."
                    )

            except asyncio.CancelledError:
                logger.info(
                    "Voice processing cancelled for conversation %s",
                    conversation_id,
                )
                raise

            except ValueError as exc:
                try:
                    await websocket.send_json({
                        "type": "error",
                        "detail": str(exc),
                    })
                except Exception:
                    pass

            except Exception as error:
                if getattr(error, "status_code", None) == 429:
                    logger.warning(
                        "Live voice turn was rate-limited by Groq; "
                        "returning a retry-later response."
                    )
                    error_detail = (
                        "Mizu is busy right now. Please try again shortly."
                    )
                else:
                    logger.exception("Live voice turn failed.")
                    error_detail = "Mizu could not process this voice turn."
                try:
                    await websocket.send_json({
                        "type": "error",
                        "detail": error_detail,
                    })
                except Exception:
                    pass
            finally:
                if processing_task is asyncio.current_task():
                    processing_task = None

        while True:
            # Clear a completed task before accepting another recording.
            if processing_task is not None and processing_task.done():
                processing_task = None

            current_time = event_loop.time()
            remaining_seconds = max(
                0,
                math.ceil(quota_deadline - current_time),
            )
            if (
                current_time >= next_usage_status_refresh
                or remaining_seconds == 0
            ):
                is_limit_reached, remaining_seconds = (
                    await conversation_repository.get_daily_usage_status(
                        user_id
                    )
                )
                quota_deadline = event_loop.time() + remaining_seconds
                next_usage_status_refresh = (
                    event_loop.time() + USAGE_STATUS_REFRESH_SECONDS
                )
                if is_limit_reached:
                    if (
                        processing_task is not None
                        and not processing_task.done()
                    ):
                        processing_task.cancel()
                    await websocket.send_json({
                        "type": "session_expired",
                        "detail": DAILY_VOICE_LIMIT_DETAIL,
                        "remaining_seconds": 0,
                    })
                    await websocket.close(code=4403)
                    return

            remaining_seconds = max(
                0,
                math.ceil(quota_deadline - event_loop.time()),
            )

            quota_timeout = remaining_seconds <= AUDIO_TIMEOUT_SECONDS
            try:
                message = await asyncio.wait_for(
                    websocket.receive(),
                    timeout=min(AUDIO_TIMEOUT_SECONDS, max(1, remaining_seconds)),
                )
            except asyncio.TimeoutError:
                is_limit_reached, rem_after = (
                    await conversation_repository.get_daily_usage_status(
                        user_id
                    )
                )
                quota_deadline = event_loop.time() + rem_after
                next_usage_status_refresh = (
                    event_loop.time() + USAGE_STATUS_REFRESH_SECONDS
                )
                if is_limit_reached:
                    await websocket.send_json({
                        "type": "session_expired",
                        "detail": DAILY_VOICE_LIMIT_DETAIL,
                        "remaining_seconds": 0,
                    })
                    await websocket.close(code=4403)
                elif quota_timeout:
                    continue
                else:
                    await websocket.send_json({
                        "type": "error",
                        "detail": "Audio upload timed out.",
                    })
                    await websocket.close(code=1008)
                return

            if message.get("bytes") is not None and chunk_count == 0:
                logger.info("Live voice: first binary audio frame received.")
            elif message.get("text") is not None:
                logger.info("Live voice: text control frame received.")

            if message["type"] == "websocket.disconnect":
                return

            # Binary audio data.
            if message.get("bytes") is not None:
                if processing_task is not None:
                    await websocket.send_json({
                        "type": "error",
                        "detail": "Mizu is still processing the previous turn.",
                    })
                    continue

                if not audio_started:
                    await websocket.send_json({
                        "type": "error",
                        "detail": "Send start_audio before audio data.",
                    })
                    continue

                chunk = message["bytes"]

                if not chunk:
                    continue

                next_total_bytes = total_bytes + len(chunk)
                next_chunk_count = chunk_count + 1

                if next_total_bytes > MAX_AUDIO_BYTES:
                    await websocket.send_json({
                        "type": "error",
                        "detail": (
                            f"Audio exceeds the "
                            f"{MAX_AUDIO_BYTES // (1024 * 1024)} MB limit."
                        ),
                    })
                    await websocket.close(code=1009)
                    return

                if next_chunk_count > MAX_AUDIO_CHUNKS:
                    await websocket.send_json({
                        "type": "error",
                        "detail": "Audio exceeds the permitted chunk limit.",
                    })
                    await websocket.close(code=1009)
                    return

                total_bytes = next_total_bytes
                chunk_count = next_chunk_count
                audio_chunks.append(chunk)
                continue

            # JSON control events.
            if message.get("text") is None:
                continue

            control_text = message["text"]
            if len(control_text.encode("utf-8")) > MAX_CONTROL_MESSAGE_BYTES:
                await websocket.send_json({
                    "type": "error",
                    "detail": "Control message exceeds the permitted size.",
                })
                await websocket.close(code=1009)
                return

            try:
                event = json.loads(control_text)
            except (ValueError, TypeError):
                await websocket.send_json({
                    "type": "error",
                    "detail": "Invalid JSON control message.",
                })
                continue

            if not isinstance(event, dict):
                await websocket.send_json({
                    "type": "error",
                    "detail": "Control message must be a JSON object.",
                })
                continue

            event_type = event.get("type")

            # Interrupt thinking, generation or speech synthesis.
            if event_type == "interrupt":
                if processing_task is not None and not processing_task.done():
                    processing_task.cancel()

                    try:
                        await processing_task
                    except asyncio.CancelledError:
                        pass

                    processing_task = None

                    await websocket.send_json({
                        "type": "interrupted",
                    })
                else:
                    await websocket.send_json({
                        "type": "interrupt_acknowledged",
                    })

                continue

            if event_type == "start_audio":
                if processing_task is not None:
                    await websocket.send_json({
                        "type": "error",
                        "detail": "Mizu is still processing the previous turn.",
                    })
                    continue

                if audio_started:
                    await websocket.send_json({
                        "type": "error",
                        "detail": "An audio turn is already in progress.",
                    })
                    continue

                raw_filename = event.get(
                    "filename",
                    DEFAULT_FILENAME,
                )
                raw_content_type = event.get(
                    "content_type",
                    DEFAULT_CONTENT_TYPE,
                )

                if (
                    not isinstance(raw_filename, str)
                    or not isinstance(raw_content_type, str)
                ):
                    await websocket.send_json({
                        "type": "error",
                        "detail": "Invalid audio metadata.",
                    })
                    continue

                safe_filename = PurePath(
                    raw_filename.replace("\\", "/")
                ).name

                if (
                    not safe_filename
                    or len(safe_filename) > MAX_FILENAME_LENGTH
                    or PurePath(safe_filename).suffix.lower()
                    not in ALLOWED_EXTENSIONS
                ):
                    await websocket.send_json({
                        "type": "error",
                        "detail": "Unsupported audio filename.",
                    })
                    continue

                normalized_type = normalize_audio_type(
                    raw_content_type,
                    safe_filename,
                )

                if normalized_type not in SUPPORTED_AUDIO_TYPES:
                    await websocket.send_json({
                        "type": "error",
                        "detail": "Unsupported audio format.",
                    })
                    continue

                filename = safe_filename
                content_type = normalized_type
                raw_page_context = event.get("page_context")
                page_context = (
                    raw_page_context
                    if isinstance(raw_page_context, dict)
                    else None
                )
                audio_chunks = []
                total_bytes = 0
                chunk_count = 0
                audio_started = True
                audio_upload_started_at = time.perf_counter()

                await websocket.send_json({
                    "type": "audio_started",
                })

            elif event_type == "end_audio":
                if not audio_started:
                    await websocket.send_json({
                        "type": "error",
                        "detail": "No audio turn has been started.",
                    })
                    continue

                remaining_seconds = max(
                    0,
                    math.ceil(quota_deadline - event_loop.time()),
                )
                if remaining_seconds == 0:
                    await websocket.send_json({
                        "type": "session_expired",
                        "detail": DAILY_VOICE_LIMIT_DETAIL,
                        "remaining_seconds": 0,
                    })
                    await websocket.close(code=4403)
                    return

                audio_started = False
                validation_started = time.perf_counter()

                if not audio_chunks or total_bytes == 0:
                    audio_chunks = []
                    total_bytes = 0
                    chunk_count = 0

                    await websocket.send_json({
                        "type": "error",
                        "detail": "No audio was received.",
                    })
                    continue

                audio_data = b"".join(audio_chunks)

                if len(audio_data) != total_bytes:
                    await websocket.send_json({
                        "type": "error",
                        "detail": "Audio assembly size validation failed.",
                    })
                    continue

                if len(audio_data) > MAX_AUDIO_BYTES:
                    await websocket.send_json({
                        "type": "error",
                        "detail": "Audio exceeds the permitted size limit.",
                    })
                    await websocket.close(code=1009)
                    return

                logger.info(
                    "Mizu voice stage completed: stage=audio_upload_validation "
                    "transport=websocket upload_duration_ms=%.2f "
                    "validation_duration_ms=%.2f audio_bytes=%d chunks=%d",
                    (
                        time.perf_counter() - audio_upload_started_at
                    ) * 1000
                    if audio_upload_started_at is not None
                    else 0.0,
                    (time.perf_counter() - validation_started) * 1000,
                    len(audio_data),
                    chunk_count,
                )
                audio_upload_started_at = None

                # Release the upload buffer before processing.
                audio_chunks = []
                total_bytes = 0
                chunk_count = 0

                await websocket.send_json({
                    "type": "processing",
                })

                # Processing runs independently, allowing the receive
                # loop to handle an interrupt event immediately.
                processing_task = asyncio.create_task(
                    process_audio_turn(
                        audio_data,
                        filename,
                        content_type,
                        page_context,
                    )
                )

            elif event_type == "close":
                if processing_task is not None and not processing_task.done():
                    processing_task.cancel()

                    try:
                        await processing_task
                    except asyncio.CancelledError:
                        pass

                await websocket.close(code=1000)
                return

            else:
                await websocket.send_json({
                    "type": "error",
                    "detail": "Unsupported voice event.",
                })

    except WebSocketDisconnect:
        logger.info("Live voice client disconnected.")

    except asyncio.CancelledError:
        raise

    except Exception:
        logger.exception("Live voice session failed.")

        try:
            await websocket.close(code=1011)
        except RuntimeError:
            pass

    finally:
        if processing_task is not None and not processing_task.done():
            processing_task.cancel()

            try:
                await processing_task
            except asyncio.CancelledError:
                pass
            except Exception:
                pass

        if usage_session_id is not None and user_id is not None:
            try:
                await conversation_repository.end_daily_voice_session(
                    user_id=user_id,
                    session_id=usage_session_id,
                )
            except (
                ssl.SSLError,
                httpx.TransportError,
                ConnectionError,
                TimeoutError,
            ):
                logger.warning(
                    "Transient error ending the live voice usage session; "
                    "retrying cleanup once.",
                    exc_info=True,
                )
                with contextlib.suppress(Exception):
                    await conversation_repository.end_daily_voice_session(
                        user_id=user_id,
                        session_id=usage_session_id,
                    )
            except Exception:
                logger.exception(
                    "Live voice usage-session cleanup failed; "
                    "WebSocket teardown continues."
                )