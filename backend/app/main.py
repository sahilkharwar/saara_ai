
import json
import logging
import time
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api.v1.router import api_router
from app.core.config import settings
from app.db.factory import get_database_adapter
from app.middleware.rate_limit import RateLimitMiddleware
from app.services.acoustic_emotion_service import warmup_audio_decoder
from app.services.groq_service import close_groq_client as close_chat_groq_client
from app.services.speech_to_text import close_groq_client as close_stt_groq_client
from app.services.text_to_speech import close_cartesia_client

# Allow multipart boundaries and metadata in addition to the audio file.
MULTIPART_OVERHEAD_BYTES = 1024 * 1024
logger = logging.getLogger(__name__)


class VoiceUploadSizeLimitMiddleware:
    """Limit the complete HTTP voice-upload request body."""

    def __init__(self, app, max_body_size: int):
        self.app = app
        self.max_body_size = max_body_size

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        path = scope.get("path", "")
        method = scope.get("method", "").upper()

        is_voice_upload = (
            method == "POST"
            and path.startswith("/api/v1/voice/")
            and path != "/api/v1/voice/session-ticket"
        )

        if not is_voice_upload:
            await self.app(scope, receive, send)
            return

        upload_started = time.perf_counter()
        headers = dict(scope.get("headers", []))
        content_length = headers.get(b"content-length")

        if content_length:
            try:
                declared_size = int(content_length)
            except ValueError:
                await self._reject(send)
                return

            if declared_size < 0 or declared_size > self.max_body_size:
                await self._reject(send)
                return

        body_parts = []
        total_size = 0

        while True:
            message = await receive()

            if message["type"] == "http.disconnect":
                return

            if message["type"] != "http.request":
                continue

            chunk = message.get("body", b"")
            total_size += len(chunk)

            if total_size > self.max_body_size:
                await self._reject(send)
                return

            body_parts.append(chunk)

            if not message.get("more_body", False):
                break

        body = b"".join(body_parts)
        logger.info(
            "Saara voice upload completed: transport=http "
            "duration_ms=%.2f request_bytes=%d",
            (time.perf_counter() - upload_started) * 1000,
            total_size,
        )
        body_sent = False

        async def receive_body():
            nonlocal body_sent

            if not body_sent:
                body_sent = True

                return {
                    "type": "http.request",
                    "body": body,
                    "more_body": False,
                }

            return await receive()

        await self.app(scope, receive_body, send)

    async def _reject(self, send):
        payload = json.dumps({
            "detail": (
                "Voice upload request exceeds the maximum "
                f"{self.max_body_size // (1024 * 1024)} MB request-body allowance."
            )
        }).encode("utf-8")

        await send({
            "type": "http.response.start",
            "status": 413,
            "headers": [
                (b"content-type", b"application/json"),
                (b"content-length", str(len(payload)).encode("ascii")),
            ],
        })

        await send({
            "type": "http.response.body",
            "body": payload,
            "more_body": False,
        })


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Manage database and speech-to-text client lifecycles."""

    database = get_database_adapter()
    app.state.database = database

    await database.connect()

    try:
        await database.initialize()
        warmup_started = time.perf_counter()
        warmup_audio_decoder()
        logger.info(
            "Saara audio decoder warmup completed: duration_ms=%.2f",
            (time.perf_counter() - warmup_started) * 1000,
        )
        yield
    finally:
        try:
            try:
                await close_stt_groq_client()
            finally:
                try:
                    await close_chat_groq_client()
                finally:
                    await close_cartesia_client()
        finally:
            await database.close()


app = FastAPI(
    title=settings.app_name,
    version=settings.app_version,
    description="Multilingual personal AI companion API",
    lifespan=lifespan,
)

app.add_middleware(
    VoiceUploadSizeLimitMiddleware,
    max_body_size=(
        settings.max_audio_size_bytes + MULTIPART_OVERHEAD_BYTES
    ),
)

app.add_middleware(
    RateLimitMiddleware,
    default_limit=settings.rate_limit_default_per_minute,
    auth_limit=settings.rate_limit_auth_per_minute,
    voice_limit=settings.rate_limit_voice_per_minute,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(
    api_router,
    prefix="/api/v1",
)


@app.get("/", tags=["Root"])
async def root():
    return {
        "message": "Welcome to VoiceSense AI",
        "version": settings.app_version,
        "status": "running",
    }


@app.get("/health", tags=["Health"])
async def root_health():
    return {
        "status": "ok",
        "service": settings.app_name,
    }
