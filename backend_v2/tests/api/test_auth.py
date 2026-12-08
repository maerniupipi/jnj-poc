"""Authentication and RBAC API tests."""

from __future__ import annotations

from collections.abc import Callable

from fastapi.testclient import TestClient

from xiaoying_quick.modules.identity.contracts import Role, UserRecord


def test_health_is_available_without_authentication(client: TestClient) -> None:
    response = client.get("/api/v2/health")
    assert response.status_code == 200
    assert response.json()["status"] == "ok"


def test_valid_credentials_issue_token_and_me_uses_verified_identity(
    client: TestClient,
    seed_user: Callable[..., UserRecord],
    auth_headers: Callable[..., dict[str, str]],
) -> None:
    user = seed_user("赵琳", display_name="赵琳")
    response = client.get("/api/v2/auth/me", headers=auth_headers("赵琳"))

    assert response.status_code == 200
    assert response.json() == {
        "id": user.id,
        "username": "赵琳",
        "display_name": "赵琳",
        "role": "user",
        "auth_type": "admin",
        "auth_info": {},
    }


def test_wrong_password_and_tampered_token_are_rejected(
    client: TestClient,
    seed_user: Callable[..., UserRecord],
    token_for: Callable[..., str],
) -> None:
    seed_user("alice")
    bad_password = client.post(
        "/api/v2/auth/token",
        json={"username": "alice", "password": "definitely-wrong"},
    )
    assert bad_password.status_code == 401
    assert bad_password.json()["error"]["code"] == "AUTHENTICATION_FAILED"

    token = token_for("alice")
    header, payload, signature = token.split(".")
    tampered = f"{header}.{payload}.{'A' if signature[0] != 'A' else 'B'}{signature[1:]}"
    invalid = client.get("/api/v2/auth/me", headers={"Authorization": f"Bearer {tampered}"})
    assert invalid.status_code == 401
    assert invalid.headers["www-authenticate"] == "Bearer"


def test_only_admin_can_create_users(
    client: TestClient,
    seed_user: Callable[..., UserRecord],
    auth_headers: Callable[..., dict[str, str]],
) -> None:
    seed_user("admin", role=Role.ADMIN)
    seed_user("ordinary")
    request = {
        "username": "reviewer",
        "password": "reviewer-password",
        "display_name": "Reviewer",
    }

    denied = client.post("/api/v2/auth/users", json=request, headers=auth_headers("ordinary"))
    assert denied.status_code == 403

    created = client.post("/api/v2/auth/users", json=request, headers=auth_headers("admin"))
    assert created.status_code == 201
    assert created.json()["role"] == "admin"
    assert created.json()["auth_type"] == "admin"
    assert created.json()["auth_info"] == {}
    assert "password" not in created.text
    assert "digest" not in created.text

    listing = client.get("/api/v2/auth/users", headers=auth_headers("admin"))
    assert listing.status_code == 200
    usernames = {item["username"] for item in listing.json()["items"]}
    assert {"admin", "ordinary", "reviewer"} <= usernames
    reviewer = next(item for item in listing.json()["items"] if item["username"] == "reviewer")
    assert reviewer["role"] == "admin"
    assert reviewer["auth_type"] == "admin"
    assert reviewer["auth_info"] == {}
    assert "digest" not in listing.text
    assert client.get("/api/v2/auth/users", headers=auth_headers("ordinary")).status_code == 403


def test_request_body_cannot_choose_authenticated_identity(
    client: TestClient,
    seed_user: Callable[..., UserRecord],
    auth_headers: Callable[..., dict[str, str]],
) -> None:
    owner = seed_user("owner")
    seed_user("victim")
    response = client.post(
        "/api/v2/runs",
        json={"question": "hello", "user_id": "victim"},
        headers=auth_headers("owner"),
    )
    assert response.status_code == 201
    assert response.json()["run"]["owner_user_id"] == owner.id


def test_admin_updates_and_clears_simulated_sales_identity(
    client: TestClient,
    seed_user: Callable[..., UserRecord],
    auth_headers: Callable[..., dict[str, str]],
) -> None:
    seed_user("scope-admin", role=Role.ADMIN)
    seed_user("scope-outsider")
    admin = auth_headers("scope-admin")
    outsider = auth_headers("scope-outsider")
    created = client.post(
        "/api/v2/auth/users",
        headers=admin,
        json={
            "username": "scoped-user",
            "password": "scoped-user-password",
            "auth_type": "sales",
            "auth_info": {"lvl": "SAM", "id": "S-001"},
        },
    )
    assert created.status_code == 201, created.text
    user_id = created.json()["id"]
    assert created.json()["auth_type"] == "sales"
    assert created.json()["auth_info"] == {"lvl": "SAM", "id": "S-001"}

    denied = client.put(
        f"/api/v2/auth/users/{user_id}/simulation",
        headers=outsider,
        json={"auth_type": "admin", "auth_info": {}},
    )
    assert denied.status_code == 403

    updated = client.put(
        f"/api/v2/auth/users/{user_id}/simulation",
        headers=admin,
        json={
            "auth_type": "non-sales",
            "auth_info": {"teri_code": ["A", "A", "B"], "ta": ["TA1"], "prov": ["P1"]},
        },
    )
    assert updated.status_code == 200, updated.text
    assert updated.json()["auth_type"] == "non-sales"
    assert updated.json()["auth_info"] == {
        "teri_code": ["A", "B"],
        "ta": ["TA1"],
        "prov": ["P1"],
    }

    me = client.get(
        "/api/v2/auth/me",
        headers=auth_headers("scoped-user", password="scoped-user-password"),
    )
    assert me.status_code == 200
    assert me.json()["auth_type"] == "non-sales"
    assert me.json()["auth_info"]["teri_code"] == ["A", "B"]

    cleared = client.put(
        f"/api/v2/auth/users/{user_id}/simulation",
        headers=admin,
        json={"auth_type": "admin", "auth_info": {}},
    )
    assert cleared.status_code == 200
    assert cleared.json()["auth_type"] == "admin"
    assert cleared.json()["auth_info"] == {}


def test_admin_deactivates_account_instead_of_hard_delete(
    client: TestClient,
    seed_user: Callable[..., UserRecord],
    auth_headers: Callable[..., dict[str, str]],
) -> None:
    target = seed_user("delete-target")
    seed_user("delete-admin", role=Role.ADMIN)
    admin = auth_headers("delete-admin")

    response = client.delete(f"/api/v2/auth/users/{target.id}", headers=admin)
    assert response.status_code == 200
    assert response.json()["is_active"] is False
    assert client.post(
        "/api/v2/auth/token",
        json={"username": "delete-target", "password": "test-password"},
    ).status_code == 401
