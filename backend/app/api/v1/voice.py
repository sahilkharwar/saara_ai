
import base64
import io
import json
import logging
import time
from urllib.parse import quote

from fastapi import (
    APIRouter,
    Depends,
    File,
    HTTPException,
    UploadFile,
    status,
)
from fastapi.responses import StreamingResponse

from app.api.dependencies.auth import get_current_user
from app.repositories.conversation_repository import (
    DAILY_VOICE_LIMIT_DETAIL,
    conversation_repository,
)
from app.services.voice_service import process_voice_turn, stream_voice_turn

logger = logging.getLogger(__name__)

router = APIRouter(
    prefix="/voice",
    tags=["Voice"],
)

MAX_AUDIO_SIZE = 15 * 1024 * 1024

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
}


def normalize_audio_content_type(content_type: str | None) -> str:
    """Remove optional codec parameters from the uploaded MIME type."""
    if not content_type:
        return ""

    return content_type.split(";", 1)[0].strip().lower()


async def ensure_daily_voice_available(user_id: str) -> int:
    is_limit_reached, remaining_seconds = (
        await conversation_repository.get_daily_usage_status(user_id)
    )
    if is_limit_reached:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=DAILY_VOICE_LIMIT_DETAIL,
        )
    return remaining_seconds


@router.post(
    "/{conversation_id}",
    summary="Send voice message to Saara",
    responses={
        200: {
            "description": "Generated Saara speech in WAV format."
        }
    },
)
async def send_voice_message(
    conversation_id: str,
    audio: UploadFile = File(...),
    current_user: dict = Depends(get_current_user),
):
    """Receive voice, process it through Saara and return spoken audio."""

    user_id = current_user.get("_id")

    if user_id is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid authenticated user.",
        )

    user_id = str(user_id)
    content_type = normalize_audio_content_type(audio.content_type)

    if content_type not in SUPPORTED_AUDIO_TYPES:
        raise HTTPException(
            status_code=status.HTTP_415_UNSUPPORTED_MEDIA_TYPE,
            detail=f"Unsupported audio format: {audio.content_type}",
        )

    audio_data = await audio.read(MAX_AUDIO_SIZE + 1)

    if not audio_data:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Audio recording is empty.",
        )

    if len(audio_data) > MAX_AUDIO_SIZE:
        raise HTTPException(
            status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
            detail="Audio recording exceeds the 15 MB limit.",
        )

    history_result = await conversation_repository.get_messages(
        conversation_id=conversation_id,
        user_id=user_id,
        skip=0,
        limit=50,
    )

    if history_result is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Conversation not found.",
        )

    messages, _ = history_result

    conversation_history = [
        {
            "role": message["role"],
            "content": message["content"],
        }
        for message in messages
        if message.get("role") in {"user", "assistant"}
    ]

    usage_session_id: str | None = None

    try:
        await ensure_daily_voice_available(user_id)
        usage_session_id = (
            await conversation_repository.start_daily_voice_session(
                user_id=user_id,
                conversation_id=conversation_id,
            )
        )
        await ensure_daily_voice_available(user_id)

        result = await process_voice_turn(
            audio_data=audio_data,
            filename=audio.filename or "recording.wav",
            content_type=content_type,
            conversation_history=conversation_history,
            user_id=user_id,
        )

        user_message = await conversation_repository.add_message(
            conversation_id=conversation_id,
            user_id=user_id,
            role="user",
            content=result["transcript"],
        )

        if user_message is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Conversation not found.",
            )

        assistant_message = await conversation_repository.add_message(
            conversation_id=conversation_id,
            user_id=user_id,
            role="assistant",
            content=result["reply"],
        )

        if assistant_message is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Conversation not found.",
            )

        logger.info(
            "Voice interaction completed for conversation %s",
            conversation_id,
        )

        await conversation_repository.end_daily_voice_session(
            user_id=user_id,
            session_id=usage_session_id,
        )
        usage_session_id = None
        _, remaining_seconds = (
            await conversation_repository.get_daily_usage_status(user_id)
        )

        headers = {
            "X-Conversation-Id": conversation_id,
            "X-Transcript": quote(result["transcript"]),
            "X-Saara-Reply": quote(result["reply"]),
            "X-Saara-Mode": result["mode"],
            "X-Remaining-Seconds": str(remaining_seconds),
            "Content-Disposition": 'inline; filename="saara_response.wav"',
            "Cache-Control": "no-store",
            "Access-Control-Expose-Headers": (
                "X-Conversation-Id, X-Transcript, "
                "X-Saara-Reply, X-Saara-Mode, X-Remaining-Seconds"
            ),
        }

        return StreamingResponse(
            io.BytesIO(result["audio"]),
            media_type="audio/wav",
            headers=headers,
        )

    except HTTPException:
        raise

    except Exception:
        logger.exception("Saara voice processing failed.")

        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Saara voice service is temporarily unavailable.",
        )

    finally:
        if usage_session_id is not None:
            await conversation_repository.end_daily_voice_session(
                user_id=user_id,
                session_id=usage_session_id,
            )
        await audio.close()


@router.post(
    "/{conversation_id}/stream",
    summary="Stream Saara voice response progressively",
)
async def stream_voice_message(
    conversation_id: str,
    audio: UploadFile = File(...),
    current_user: dict = Depends(get_current_user),
):
    """Stream NDJSON metadata and independently playable WAV segments."""

    user_id = current_user.get("_id")

    if user_id is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid authenticated user.",
        )

    user_id = str(user_id)
    filename = audio.filename or "recording.wav"
    content_type = normalize_audio_content_type(audio.content_type)
    upload_validation_started = time.perf_counter()

    if content_type not in SUPPORTED_AUDIO_TYPES:
        await audio.close()

        raise HTTPException(
            status_code=status.HTTP_415_UNSUPPORTED_MEDIA_TYPE,
            detail=f"Unsupported audio format: {audio.content_type}",
        )

    try:
        audio_data = await audio.read(MAX_AUDIO_SIZE + 1)
    finally:
        await audio.close()

    if not audio_data:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Audio recording is empty.",
        )

    if len(audio_data) > MAX_AUDIO_SIZE:
        raise HTTPException(
            status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
            detail="Audio recording exceeds the 15 MB limit.",
        )

    logger.info(
        "Saara voice stage completed: stage=audio_upload_validation "
        "transport=http_stream duration_ms=%.2f audio_bytes=%d",
        (time.perf_counter() - upload_validation_started) * 1000,
        len(audio_data),
    )

    history_result = await conversation_repository.get_messages(
        conversation_id=conversation_id,
        user_id=user_id,
        skip=0,
        limit=50,
    )

    if history_result is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Conversation not found.",
        )

    messages, _ = history_result

    history = [
        {
            "role": item["role"],
            "content": item["content"],
        }
        for item in messages
        if item.get("role") in {"user", "assistant"}
        and item.get("content")
    ]

    await ensure_daily_voice_available(user_id)

    async def event_stream():
        transcript_saved = False
        usage_session_id: str | None = None

        try:
            await ensure_daily_voice_available(user_id)
            usage_session_id = (
                await conversation_repository.start_daily_voice_session(
                    user_id=user_id,
                    conversation_id=conversation_id,
                )
            )
            try:
                await ensure_daily_voice_available(user_id)
            except HTTPException:
                await conversation_repository.end_daily_voice_session(
                    user_id=user_id,
                    session_id=usage_session_id,
                )
                usage_session_id = None
                raise

            async for event in stream_voice_turn(
                audio_data=audio_data,
                filename=filename,
                content_type=content_type,
                conversation_history=history,
                user_id=user_id,
            ):
                event_type = event.get("type")

                if event_type == "metadata":
                    saved = await conversation_repository.add_message(
                        conversation_id=conversation_id,
                        user_id=user_id,
                        role="user",
                        content=event["transcript"],
                    )

                    if saved is None:
                        raise RuntimeError(
                            "Unable to persist user transcript."
                        )

                    transcript_saved = True

                elif event_type == "complete":
                    saved = await conversation_repository.add_message(
                        conversation_id=conversation_id,
                        user_id=user_id,
                        role="assistant",
                        content=event["reply"],
                    )

                    if saved is None:
                        raise RuntimeError(
                            "Unable to persist assistant response."
                        )
                    if usage_session_id is None:
                        raise RuntimeError(
                            "Daily voice usage session was not started."
                        )
                    await conversation_repository.end_daily_voice_session(
                        user_id=user_id,
                        session_id=usage_session_id,
                    )
                    usage_session_id = None
                    _, remaining_seconds = (
                        await conversation_repository.get_daily_usage_status(
                            user_id
                        )
                    )
                    event = {
                        **event,
                        "remaining_seconds": remaining_seconds,
                    }

                elif event_type == "audio":
                    event = {
                        **event,
                        "audio": base64.b64encode(
                            event["audio"]
                        ).decode("ascii"),
                    }

                yield (
                    json.dumps(
                        event,
                        ensure_ascii=False,
                        separators=(",", ":"),
                    )
                    + "\n"
                ).encode("utf-8")

        except HTTPException as exc:
            yield (
                json.dumps(
                    {
                        "type": "error",
                        "message": str(exc.detail),
                        "transcript_saved": transcript_saved,
                    },
                    separators=(",", ":"),
                )
                + "\n"
            ).encode("utf-8")

        except Exception:
            logger.exception(
                "Saara progressive voice processing failed."
            )

            error_event = {
                "type": "error",
                "message": (
                    "Saara could not complete the voice response."
                ),
                "transcript_saved": transcript_saved,
            }

            yield (
                json.dumps(
                    error_event,
                    separators=(",", ":"),
                )
                + "\n"
            ).encode("utf-8")

        finally:
            if usage_session_id is not None:
                await conversation_repository.end_daily_voice_session(
                    user_id=user_id,
                    session_id=usage_session_id,
                )

    return StreamingResponse(
        event_stream(),
        media_type="application/x-ndjson",
        headers={
            "Cache-Control": "no-store",
            "X-Accel-Buffering": "no",
        },
    )
