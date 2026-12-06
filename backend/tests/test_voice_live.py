
import json
import logging
import ssl
from unittest.mock import AsyncMock, patch

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

from app.api.v1.voice_live import router


@pytest.fixture
def client():
    app = FastAPI()
    app.include_router(router)

    with (
        patch(
            "app.api.v1.voice_live.conversation_repository.get_daily_usage_status",
            new_callable=AsyncMock,
            return_value=(False, 14400),
        ),
        patch(
            "app.api.v1.voice_live.conversation_repository.start_daily_voice_session",
            new_callable=AsyncMock,
            return_value="usage-session",
        ),
        patch(
            "app.api.v1.voice_live.conversation_repository.end_daily_voice_session",
            new_callable=AsyncMock,
        ),
        TestClient(app) as test_client,
    ):
        yield test_client


@pytest.fixture
def mock_session():
    return {
        "user_id": "test-user",
        "conversation_id": "test-conversation",
    }


def authenticate(ws, ticket="valid-ticket"):
    ws.send_json({
        "type": "authenticate",
        "ticket": ticket,
    })


def test_invalid_ticket_rejected(client):
    with patch(
        "app.api.v1.voice_live.voice_session_repository.consume_ticket",
        new_callable=AsyncMock,
        return_value=None,
    ):
        with client.websocket_connect("/voice/live") as ws:
            authenticate(ws)

            with pytest.raises(Exception):
                ws.receive_json()


def test_websocket_rejects_unconfigured_browser_origin(client):
    with pytest.raises(WebSocketDisconnect):
        with client.websocket_connect(
            "/voice/live",
            headers={"origin": "https://untrusted.example"},
        ):
            pass


def test_valid_ticket_authentication(client, mock_session):
    with (
        patch(
            "app.api.v1.voice_live.voice_session_repository.consume_ticket",
            new_callable=AsyncMock,
            return_value=mock_session,
        ),
        patch(
            "app.api.v1.voice_live.conversation_repository.get_conversation",
            new_callable=AsyncMock,
            return_value={"id": "test-conversation"},
        ),
    ):
        with client.websocket_connect("/voice/live") as ws:
            authenticate(ws)

            response = ws.receive_json()

            assert response["type"] == "session_ready"
            assert response["conversation_id"] == "test-conversation"
            assert response["remaining_seconds"] == 14400


def test_daily_quota_exhausted_rejected_before_session_starts(
    client,
    mock_session,
):
    with (
        patch(
            "app.api.v1.voice_live.voice_session_repository.consume_ticket",
            new_callable=AsyncMock,
            return_value=mock_session,
        ),
        patch(
            "app.api.v1.voice_live.conversation_repository.get_conversation",
            new_callable=AsyncMock,
            return_value={"id": "test-conversation"},
        ),
        patch(
            "app.api.v1.voice_live.conversation_repository.get_daily_usage_status",
            new_callable=AsyncMock,
            return_value=(True, 0),
        ),
        patch(
            "app.api.v1.voice_live.conversation_repository.start_daily_voice_session",
            new_callable=AsyncMock,
        ) as start_usage,
    ):
        with client.websocket_connect("/voice/live") as ws:
            authenticate(ws)
            response = ws.receive_json()
            assert response["type"] == "session_expired"
            assert response["remaining_seconds"] == 0
            assert "4-hour daily chat limit" in response["detail"]
            assert "Come back tomorrow" in response["detail"]

        start_usage.assert_not_awaited()


def test_explicit_websocket_interrupt_acknowledgement_remains_available(
    client,
    mock_session,
):
    with (
        patch(
            "app.api.v1.voice_live.voice_session_repository.consume_ticket",
            new_callable=AsyncMock,
            return_value=mock_session,
        ),
        patch(
            "app.api.v1.voice_live.conversation_repository.get_conversation",
            new_callable=AsyncMock,
            return_value={"id": "test-conversation"},
        ),
        client.websocket_connect("/voice/live") as ws,
    ):
        authenticate(ws)
        assert ws.receive_json()["type"] == "session_ready"
        ws.send_json({"type": "interrupt"})
        assert ws.receive_json()["type"] == "interrupt_acknowledged"
        ws.send_json({"type": "close"})


def test_ticket_hash_is_sha256(client):
    with patch(
        "app.api.v1.voice_live.voice_session_repository.consume_ticket",
        new_callable=AsyncMock,
        return_value=None,
    ) as consume:
        with client.websocket_connect("/voice/live") as ws:
            authenticate(ws, "sample-ticket")

            with pytest.raises(Exception):
                ws.receive_json()

        import hashlib

        expected_hash = hashlib.sha256(
            b"sample-ticket"
        ).hexdigest()

        consume.assert_awaited_once_with(expected_hash)


def test_conversation_ownership_rejected(client, mock_session):
    with (
        patch(
            "app.api.v1.voice_live.voice_session_repository.consume_ticket",
            new_callable=AsyncMock,
            return_value=mock_session,
        ),
        patch(
            "app.api.v1.voice_live.conversation_repository.get_conversation",
            new_callable=AsyncMock,
            return_value=None,
        ),
    ):
        with client.websocket_connect("/voice/live") as ws:
            authenticate(ws)

            with pytest.raises(Exception):
                ws.receive_json()


def test_malformed_json_rejected(client, mock_session):
    with (
        patch(
            "app.api.v1.voice_live.voice_session_repository.consume_ticket",
            new_callable=AsyncMock,
            return_value=mock_session,
        ),
        patch(
            "app.api.v1.voice_live.conversation_repository.get_conversation",
            new_callable=AsyncMock,
            return_value={"id": "test-conversation"},
        ),
    ):
        with client.websocket_connect("/voice/live") as ws:
            authenticate(ws)
            assert ws.receive_json()["type"] == "session_ready"

            ws.send_text("{invalid-json")
            response = ws.receive_json()

            assert response["type"] == "error"
            assert "Invalid JSON" in response["detail"]


def test_oversized_auth_message_is_rejected(client):
    from app.api.v1.voice_live import MAX_CONTROL_MESSAGE_BYTES

    with client.websocket_connect("/voice/live") as ws:
        ws.send_text(json.dumps({
            "type": "authenticate",
            "ticket": "x" * MAX_CONTROL_MESSAGE_BYTES,
        }))

        with pytest.raises(WebSocketDisconnect) as exc:
            ws.receive_json()

        assert exc.value.code == 1009


def test_oversized_control_message_is_rejected(client, mock_session):
    from app.api.v1.voice_live import MAX_CONTROL_MESSAGE_BYTES

    with (
        patch(
            "app.api.v1.voice_live.voice_session_repository.consume_ticket",
            new_callable=AsyncMock,
            return_value=mock_session,
        ),
        patch(
            "app.api.v1.voice_live.conversation_repository.get_conversation",
            new_callable=AsyncMock,
            return_value={"id": "test-conversation"},
        ),
    ):
        with client.websocket_connect("/voice/live") as ws:
            authenticate(ws)
            assert ws.receive_json()["type"] == "session_ready"
            ws.send_text("x" * (MAX_CONTROL_MESSAGE_BYTES + 1))

            response = ws.receive_json()
            assert response["type"] == "error"
            assert "size" in response["detail"]

            with pytest.raises(WebSocketDisconnect) as exc:
                ws.receive_json()

            assert exc.value.code == 1009


def test_non_object_json_rejected(client, mock_session):
    with (
        patch(
            "app.api.v1.voice_live.voice_session_repository.consume_ticket",
            new_callable=AsyncMock,
            return_value=mock_session,
        ),
        patch(
            "app.api.v1.voice_live.conversation_repository.get_conversation",
            new_callable=AsyncMock,
            return_value={"id": "test-conversation"},
        ),
    ):
        with client.websocket_connect("/voice/live") as ws:
            authenticate(ws)
            assert ws.receive_json()["type"] == "session_ready"

            ws.send_text(json.dumps(["start_audio"]))
            response = ws.receive_json()

            assert response["type"] == "error"


def test_audio_before_start_rejected(client, mock_session):
    with (
        patch(
            "app.api.v1.voice_live.voice_session_repository.consume_ticket",
            new_callable=AsyncMock,
            return_value=mock_session,
        ),
        patch(
            "app.api.v1.voice_live.conversation_repository.get_conversation",
            new_callable=AsyncMock,
            return_value={"id": "test-conversation"},
        ),
    ):
        with client.websocket_connect("/voice/live") as ws:
            authenticate(ws)
            assert ws.receive_json()["type"] == "session_ready"

            ws.send_bytes(b"fake-audio")
            response = ws.receive_json()

            assert response["type"] == "error"
            assert "start_audio" in response["detail"]


def test_unsupported_audio_type_rejected(client, mock_session):
    with (
        patch(
            "app.api.v1.voice_live.voice_session_repository.consume_ticket",
            new_callable=AsyncMock,
            return_value=mock_session,
        ),
        patch(
            "app.api.v1.voice_live.conversation_repository.get_conversation",
            new_callable=AsyncMock,
            return_value={"id": "test-conversation"},
        ),
    ):
        with client.websocket_connect("/voice/live") as ws:
            authenticate(ws)
            assert ws.receive_json()["type"] == "session_ready"

            ws.send_json({
                "type": "start_audio",
                "filename": "recording.exe",
                "content_type": "application/x-executable",
            })

            response = ws.receive_json()

            assert response["type"] == "error"
            assert "filename" in response["detail"].lower()


def test_oversized_audio_rejected(client, mock_session):
    with (
        patch(
            "app.api.v1.voice_live.voice_session_repository.consume_ticket",
            new_callable=AsyncMock,
            return_value=mock_session,
        ),
        patch(
            "app.api.v1.voice_live.conversation_repository.get_conversation",
            new_callable=AsyncMock,
            return_value={"id": "test-conversation"},
        ),
    ):
        with client.websocket_connect("/voice/live") as ws:
            authenticate(ws)
            assert ws.receive_json()["type"] == "session_ready"

            ws.send_json({
                "type": "start_audio",
                "filename": "recording.wav",
                "content_type": "audio/wav",
            })

            # Consume the start_audio acknowledgement first.
            response = ws.receive_json()
            assert response["type"] == "audio_started"

            from app.api.v1.voice_live import MAX_AUDIO_BYTES

            ws.send_bytes(b"x" * (MAX_AUDIO_BYTES + 1))

            response = ws.receive_json()

            assert response["type"] == "error"
            assert "limit" in response["detail"].lower()

            with pytest.raises(WebSocketDisconnect) as exc:
                ws.receive_json()

            assert exc.value.code == 1009



def test_live_websocket_passes_authenticated_user_id_to_voice_processing(
    client,
    mock_session,
):
    async def fake_get_messages(**kwargs):
        return ([], 0)

    async def fake_stream_voice_turn(**kwargs):
        # The authenticated identity and conversation history must reach
        # the streaming voice service unchanged.
        assert kwargs["user_id"] == "test-user"
        assert kwargs["conversation_history"] == []

        yield {
            "type": "metadata",
            "transcript": "Hello Saara",
            "mode": "general",
            "vocal_cue": {
                "cue": "elevated_variation",
                "confidence": "moderate",
                "debug_detail": "must not reach the client",
            },
        }

        yield {
            "type": "audio",
            "sequence": 0,
            "audio": b"fake-wav-audio",
        }

        yield {
            "type": "complete",
            "reply": "Hello! How can I help?",
            "mode": "general",
            "audio_available": True,
            "audio_failures": 0,
        }

    with (
        patch(
            "app.api.v1.voice_live.voice_session_repository.consume_ticket",
            new_callable=AsyncMock,
            return_value=mock_session,
        ),
        patch(
            "app.api.v1.voice_live.conversation_repository.get_conversation",
            new_callable=AsyncMock,
            return_value={"id": "test-conversation"},
        ),
        patch(
            "app.api.v1.voice_live.conversation_repository.get_messages",
            new_callable=AsyncMock,
            side_effect=fake_get_messages,
        ) as get_messages,
        patch(
            "app.api.v1.voice_live.conversation_repository.add_message",
            new_callable=AsyncMock,
        ),
        patch(
            "app.api.v1.voice_live.conversation_repository.get_daily_usage_status",
            new_callable=AsyncMock,
            return_value=(False, 14400),
        ) as usage_status,
        patch(
            "app.api.v1.voice_live.stream_voice_turn",
            side_effect=fake_stream_voice_turn,
        ) as stream_turn,
    ):
        with client.websocket_connect("/voice/live") as ws:
            authenticate(ws)

            assert ws.receive_json()["type"] == "session_ready"

            ws.send_json({
                "type": "start_audio",
                "filename": "recording.wav",
                "content_type": "audio/wav",
            })

            assert ws.receive_json()["type"] == "audio_started"

            ws.send_bytes(b"fake-audio-data")
            ws.send_json({"type": "end_audio"})

            assert ws.receive_json()["type"] == "processing"
            transcript = ws.receive_json()
            assert transcript["type"] == "transcript"
            assert transcript["vocal_cue"] == {
                "cue": "elevated_variation",
                "confidence": "moderate",
            }

            # The WebSocket sends each audio segment before the final reply.
            audio = ws.receive_bytes()
            assert audio == b"fake-wav-audio"

            response = ws.receive_json()
            assert response["type"] == "response"
            assert response["text"] == "Hello! How can I help?"
            assert response["mode"] == "general"
            assert response["audio_format"] == "mp3"
            assert response["audio_available"] is True
            assert response["audio_failures"] == 0

            assert ws.receive_json()["type"] == "turn_complete"

    get_messages.assert_awaited_once()
    stream_turn.assert_called_once()
    assert stream_turn.call_args.kwargs["user_id"] == "test-user"
    assert stream_turn.call_args.kwargs["conversation_history"] == []
    assert stream_turn.call_args.kwargs["audio_output_format"] == "mp3"
    assert usage_status.await_count == 2


def test_live_voice_cleanup_retries_transient_error_and_swallows_final_failure(
    client,
    mock_session,
    caplog,
):
    caplog.set_level(logging.ERROR, logger="app.api.v1.voice_live")
    cleanup = AsyncMock(
        side_effect=[
            ssl.SSLError("transient TLS failure"),
            RuntimeError("cleanup still unavailable"),
        ]
    )
    with (
        patch(
            "app.api.v1.voice_live.voice_session_repository.consume_ticket",
            new_callable=AsyncMock,
            return_value=mock_session,
        ),
        patch(
            "app.api.v1.voice_live.conversation_repository.get_conversation",
            new_callable=AsyncMock,
            return_value={"id": "test-conversation"},
        ),
        patch(
            "app.api.v1.voice_live.conversation_repository.end_daily_voice_session",
            new=cleanup,
        ),
        client.websocket_connect("/voice/live") as ws,
    ):
        authenticate(ws)
        assert ws.receive_json()["type"] == "session_ready"
        ws.send_json({"type": "close"})

    assert cleanup.await_count == 2
    assert "WebSocket teardown continues" in caplog.text
