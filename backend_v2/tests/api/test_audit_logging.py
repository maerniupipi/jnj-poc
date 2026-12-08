"""HTTP audit trail coverage."""

from __future__ import annotations

from collections.abc import Callable
from datetime import datetime, timedelta, timezone

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import delete, select, update
from sqlalchemy.exc import IntegrityError

from xiaoying_quick.infrastructure.persistence.models.data_sources import AuditEventModel
from xiaoying_quick.modules.identity.contracts import Role, UserRecord


def _events(app: FastAPI) -> list[AuditEventModel]:
    with app.state.session_factory() as session:
        return session.scalars(select(AuditEventModel).order_by(AuditEventModel.created_at)).all()


def test_login_audit_events_have_no_credentials_or_tokens(
    app: FastAPI, client: TestClient, seed_user: Callable[..., UserRecord]
) -> None:
    user = seed_user("audit-login")
    request_id = "audit-login-request"

    succeeded = client.post(
        "/api/v2/auth/token",
        headers={"X-Request-ID": request_id},
        json={"username": "audit-login", "password": "correct-horse-battery"},
    )
    failed = client.post(
        "/api/v2/auth/token",
        json={"username": "audit-login", "password": "wrong-password-value"},
    )

    assert succeeded.status_code == 200
    assert succeeded.headers["x-request-id"] == request_id
    assert failed.status_code == 401
    events = _events(app)
    assert [(event.action, event.actor_id) for event in events] == [
        ("auth.login_succeeded", user.id),
        ("auth.login_failed", "anonymous"),
        ("security.access_denied", "anonymous"),
    ]
    serialized = str([(event.event_metadata, event.resource_id) for event in events])
    assert "correct-horse-battery" not in serialized
    assert "wrong-password-value" not in serialized
    assert succeeded.json()["access_token"] not in serialized


def test_http_write_and_denials_are_audited_but_get_is_not(
    app: FastAPI,
    client: TestClient,
    seed_user: Callable[..., UserRecord],
    auth_headers: Callable[..., dict[str, str]],
) -> None:
    admin = seed_user("audit-admin", role=Role.ADMIN)
    seed_user("audit-user")
    headers = auth_headers("audit-admin")
    before_get = len(_events(app))
    assert client.get("/api/v2/auth/me", headers=headers).status_code == 200
    assert len(_events(app)) == before_get

    created = client.post(
        "/api/v2/auth/users",
        headers=headers,
        json={"username": "audit-created", "password": "audit-created-password"},
    )
    denied = client.post(
        "/api/v2/auth/users",
        headers=auth_headers("audit-user"),
        json={"username": "not-created", "password": "not-created-password"},
    )
    unauthenticated = client.get("/api/v2/auth/me")

    assert created.status_code == 201
    assert denied.status_code == 403
    assert unauthenticated.status_code == 401
    events = _events(app)
    write = next(event for event in events if event.action == "http.operation")
    assert write.actor_id == admin.id
    assert write.resource_id == "/api/v2/auth/users"
    assert write.event_metadata["method"] == "POST"
    assert write.event_metadata["status_code"] == 201
    assert write.event_metadata["request_id"]
    denied_events = [event for event in events if event.action == "security.access_denied"]
    assert {event.event_metadata["status_code"] for event in denied_events} == {401, 403}
    assert {event.event_metadata["error_code"] for event in denied_events} == {
        "AUTHENTICATION_FAILED",
        "FORBIDDEN",
    }


def test_audit_events_are_append_only(
    app: FastAPI,
    client: TestClient,
    seed_user: Callable[..., UserRecord],
) -> None:
    seed_user("audit-immutable")
    assert client.post(
        "/api/v2/auth/token",
        json={"username": "audit-immutable", "password": "correct-horse-battery"},
    ).status_code == 200
    event = _events(app)[0]

    with app.state.session_factory() as session, pytest.raises(IntegrityError, match="immutable"):
        session.execute(
            update(AuditEventModel)
            .where(AuditEventModel.id == event.id)
            .values(action="tampered")
        )
        session.commit()

    with app.state.session_factory() as session, pytest.raises(IntegrityError, match="immutable"):
        session.execute(delete(AuditEventModel).where(AuditEventModel.id == event.id))
        session.commit()


def test_audit_event_query_rejects_non_administrators(
    client: TestClient,
    seed_user: Callable[..., UserRecord],
    auth_headers: Callable[..., dict[str, str]],
) -> None:
    seed_user("audit-query-user")

    response = client.get(
        "/api/v2/admin/audit-events",
        headers=auth_headers("audit-query-user"),
    )

    assert response.status_code == 403


def test_audit_event_query_includes_actor_identity(
    client: TestClient,
    seed_user: Callable[..., UserRecord],
    auth_headers: Callable[..., dict[str, str]],
) -> None:
    admin = seed_user("audit-identity-admin", role=Role.ADMIN)

    response = client.get(
        "/api/v2/admin/audit-events",
        headers=auth_headers("audit-identity-admin"),
        params={"actor_id": admin.id, "action": "auth.login_succeeded"},
    )

    assert response.status_code == 200
    event = response.json()[0]
    assert event["actor_id"] == admin.id
    assert event["actor_username"] == admin.username
    assert event["actor_display_name"] == admin.display_name


def test_audit_event_time_filters(
    client: TestClient,
    seed_user: Callable[..., UserRecord],
) -> None:
    seed_user("audit-filter-admin", role=Role.ADMIN)
    start = datetime.now(timezone.utc) - timedelta(minutes=1)
    token = client.post(
        "/api/v2/auth/token",
        json={"username": "audit-filter-admin", "password": "correct-horse-battery"},
    ).json()["access_token"]
    end = datetime.now(timezone.utc) + timedelta(minutes=1)

    response = client.get(
        "/api/v2/admin/audit-events",
        headers={"Authorization": f"Bearer {token}"},
        params={"action": "auth.login_succeeded", "since": start.isoformat(), "until": end.isoformat()},
    )

    assert response.status_code == 200
    assert len(response.json()) == 1
    assert response.json()[0]["action"] == "auth.login_succeeded"
