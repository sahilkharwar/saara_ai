from unittest.mock import AsyncMock, patch

from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.api.dependencies.auth import get_current_user
from app.api.v1.voice_session import router


async def authenticated_user():
    return {"_id": "test-user-id"}


def create_client():
    app = FastAPI()
    app.include_router(router)
    app.dependency_overrides[get_current_user] = authenticated_user
    return TestClient(app)


def test_daily_usage_endpoint_returns_server_quota_status():
    with patch(
        "app.api.v1.voice_session.conversation_repository.get_daily_usage_status",
        new_callable=AsyncMock,
        return_value=(False, 1234),
    ) as get_usage:
        response = create_client().get("/voice/daily-usage")

    assert response.status_code == 200
    assert response.json() == {
        "is_limit_reached": False,
        "remaining_seconds": 1234,
    }
    get_usage.assert_awaited_once_with("test-user-id")


def test_session_ticket_is_rejected_when_daily_quota_is_exhausted():
    with (
        patch(
            "app.api.v1.voice_session.conversation_repository.get_daily_usage_status",
            new_callable=AsyncMock,
            return_value=(True, 0),
        ),
        patch(
            "app.api.v1.voice_session.voice_session_repository.create_ticket",
            new_callable=AsyncMock,
        ) as create_ticket,
    ):
        response = create_client().post(
            "/voice/session-ticket",
            json={"conversation_id": "test-conversation"},
        )

    assert response.status_code == 403
    assert "4-hour daily chat limit" in response.json()["detail"]
    assert "Come back tomorrow" in response.json()["detail"]
    create_ticket.assert_not_awaited()
