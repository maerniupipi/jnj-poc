from __future__ import annotations

from fastapi.testclient import TestClient

from xiaoying_quick.modules.identity.contracts import Role

URL = "/api/v2/workspace/system-boards/ims-overview"


def test_requires_login(client: TestClient) -> None:
    assert client.get(URL).status_code == 401


def test_reports_unavailable_without_semantic_layer(client: TestClient, seed_user, auth_headers) -> None:
    seed_user("viewer", role=Role.USER)
    body = client.get(URL, headers=auth_headers("viewer")).json()
    assert "语义层尚未发布" in body["unavailable"]


def test_rejects_bad_window(client: TestClient, seed_user, auth_headers) -> None:
    seed_user("viewer", role=Role.USER)
    assert client.get(URL, headers=auth_headers("viewer"), params={"window": "week"}).status_code == 422
