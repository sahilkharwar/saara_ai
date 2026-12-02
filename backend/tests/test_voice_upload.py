
from unittest.mock import AsyncMock

from fastapi.testclient import TestClient

from app.api.dependencies.auth import get_current_user
from app.api.v1 import voice
from app.core.config import settings
from app.main import app

MAX_AUDIO_SIZE = settings.max_audio_size_bytes
MAX_REQUEST_SIZE = MAX_AUDIO_SIZE + 1024 * 1024

TEST_AUDIO_LIMIT = 1024


async def mock_authenticated_user() -> dict:
    return {
        "_id": "test-user-id",
        "is_active": True,
    }


def override_authentication() -> None:
    app.dependency_overrides[get_current_user] = mock_authenticated_user


def clear_authentication_override() -> None:
    app.dependency_overrides.pop(get_current_user, None)


def test_voice_upload_request_body_over_limit_returns_413() -> None:
    client = TestClient(app)

    response = client.post(
        "/api/v1/voice/test-conversation",
        headers={"Content-Length": str(MAX_REQUEST_SIZE + 1)},
    )

    assert response.status_code == 413
    assert "request-body allowance" in response.json()["detail"]


def test_voice_upload_request_body_within_limit_reaches_endpoint() -> None:
    client = TestClient(app)

    response = client.post(
        "/api/v1/voice/test-conversation",
        headers={"Content-Length": str(MAX_REQUEST_SIZE)},
    )

    assert response.status_code != 413


def test_audio_at_configured_test_limit_is_accepted(monkeypatch) -> None:
    override_authentication()

    try:
        monkeypatch.setattr(voice, "MAX_AUDIO_SIZE", TEST_AUDIO_LIMIT)

        monkeypatch.setattr(
            voice.conversation_repository,
            "get_messages",
            AsyncMock(return_value=([], 0)),
        )

        monkeypatch.setattr(
            voice.conversation_repository,
            "add_message",
            AsyncMock(return_value={"id": "test-message"}),
        )

        monkeypatch.setattr(
            voice.conversation_repository,
            "get_daily_usage_status",
            AsyncMock(return_value=(False, 14400)),
        )
        monkeypatch.setattr(
            voice.conversation_repository,
            "start_daily_voice_session",
            AsyncMock(return_value="test-usage-session"),
        )
        monkeypatch.setattr(
            voice.conversation_repository,
            "end_daily_voice_session",
            AsyncMock(),
        )

        monkeypatch.setattr(
            voice,
            "process_voice_turn",
            AsyncMock(return_value={
                "transcript": "Test audio",
                "reply": "Hello",
                "mode": "PRACTICAL_SUPPORT",
                "audio": b"fake-wav-audio",
            }),
        )

        client = TestClient(app)

        response = client.post(
            "/api/v1/voice/test-conversation",
            files={
                "audio": (
                    "recording.wav",
                    b"a" * TEST_AUDIO_LIMIT,
                    "audio/wav",
                )
            },
        )

        assert response.status_code == 200
        assert response.headers["content-type"] == "audio/wav"

    finally:
        clear_authentication_override()


def test_daily_voice_limit_rejects_rest_upload(monkeypatch) -> None:
    override_authentication()

    try:
        monkeypatch.setattr(
            voice.conversation_repository,
            "get_messages",
            AsyncMock(return_value=([], 0)),
        )
        daily_usage = AsyncMock(return_value=(True, 0))
        start_usage = AsyncMock(return_value="test-usage-session")
        monkeypatch.setattr(
            voice.conversation_repository,
            "get_daily_usage_status",
            daily_usage,
        )
        monkeypatch.setattr(
            voice.conversation_repository,
            "start_daily_voice_session",
            start_usage,
        )

        response = TestClient(app).post(
            "/api/v1/voice/test-conversation",
            files={
                "audio": (
                    "recording.wav",
                    b"fake-audio",
                    "audio/wav",
                )
            },
        )

        assert response.status_code == 403
        assert "Come back tomorrow" in response.json()["detail"]
        start_usage.assert_not_awaited()
    finally:
        clear_authentication_override()


def test_audio_one_byte_over_configured_test_limit_returns_413(monkeypatch) -> None:
    override_authentication()

    try:
        monkeypatch.setattr(voice, "MAX_AUDIO_SIZE", TEST_AUDIO_LIMIT)

        client = TestClient(app)

        response = client.post(
            "/api/v1/voice/test-conversation",
            files={
                "audio": (
                    "recording.wav",
                    b"a" * (TEST_AUDIO_LIMIT + 1),
                    "audio/wav",
                )
            },
        )

        assert response.status_code == 413

    finally:
        clear_authentication_override()
