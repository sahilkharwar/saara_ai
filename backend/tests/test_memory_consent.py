from datetime import datetime, timezone

import pytest
from fastapi.testclient import TestClient

from app.api.dependencies.auth import get_current_user
from app.api.v1 import memory
from app.main import app


@pytest.fixture
def consent_client(monkeypatch):
    class FakeDocumentRepository:
        record = None

        async def get_one(self, collection, query):
            return self.record

        async def update_one(
            self, collection, query, updates, upsert=False
        ):
            self.record = dict(updates)

    repository = FakeDocumentRepository()

    monkeypatch.setattr(
        memory,
        "get_document_repository",
        lambda: repository,
    )
    monkeypatch.setitem(
        app.dependency_overrides,
        get_current_user,
        lambda: {"_id": "test-user-123"},
    )

    with TestClient(app) as client:
        yield client, repository


def test_get_consent_returns_undecided_when_no_record_exists(
    consent_client,
):
    client, _ = consent_client

    response = client.get("/api/v1/memory/consent")

    assert response.status_code == 200
    assert response.json()["granted"] is False
    assert response.json()["decided"] is False


@pytest.mark.parametrize(
    ("granted", "status"),
    [
        (True, "granted"),
        (False, "revoked"),
    ],
)
def test_get_consent_distinguishes_recorded_decisions(
    consent_client,
    granted,
    status,
):
    client, repository = consent_client

    repository.record = {
        "user_id": "test-user-123",
        "purpose": "long_term_memory",
        "granted": granted,
        "status": status,
        "updated_at": datetime.now(timezone.utc),
    }

    response = client.get("/api/v1/memory/consent")

    assert response.status_code == 200
    assert response.json()["granted"] is granted
    assert response.json()["decided"] is True


@pytest.mark.parametrize("granted", [True, False])
def test_put_consent_records_either_explicit_decision(
    consent_client,
    granted,
):
    client, repository = consent_client

    response = client.put(
        "/api/v1/memory/consent",
        json={"granted": granted},
    )

    assert response.status_code == 200
    assert response.json()["granted"] is granted
    assert response.json()["decided"] is True

    assert repository.record["granted"] is granted
    assert repository.record["status"] == (
        "granted" if granted else "revoked"
    )
