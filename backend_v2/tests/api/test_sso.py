"""Exercise the Gilead China SSO redirect and temporary principal."""

from __future__ import annotations

import base64
from urllib.parse import parse_qs, urlsplit

from fastapi import FastAPI
from fastapi.testclient import TestClient

from xiaoying_quick.bootstrap.settings import Settings
from xiaoying_quick.infrastructure.gilead_sso import GileadSso

SSO_PATH = "/api/v2/auth/sso"
ORIGIN = "https://testserver"


def test_unconfigured_sso_leaves_account_login_available(client: TestClient) -> None:
    assert client.get(f"{SSO_PATH}/status").json() == {"enabled": False}
    response = client.get(f"{SSO_PATH}/start", follow_redirects=False)
    assert response.headers["location"] == "/#/login?sso=unavailable"


def test_sso_redirects_to_gateway_and_builds_principal_from_nameid(
    app: FastAPI, settings: Settings
) -> None:
    app.state.gilead_sso = GileadSso.from_settings(
        settings.model_copy(
            update={
                "sso_app_id": "app-123",
                "sso_auth_url": "https://api.gileadchina.cn/auth/okta",
                "sso_redirect_uri": f"{ORIGIN}/index.html",
            }
        )
    )
    client = TestClient(app, base_url=ORIGIN, follow_redirects=False)
    assert client.get(f"{SSO_PATH}/status").json() == {"enabled": True, "origin": ORIGIN}

    start = client.get(f"{SSO_PATH}/start")
    assert start.status_code == 303
    location = urlsplit(start.headers["location"])
    assert f"{location.scheme}://{location.netloc}" == "https://api.gileadchina.cn"
    query = parse_qs(location.query)
    assert query["appId"] == ["app-123"]
    assert query["redirect"] == [f"{ORIGIN}/index.html"]

    nameid = base64.urlsafe_b64encode(b"test@gilead.com").decode().rstrip("=")
    response = client.post(
        f"{SSO_PATH}/complete",
        json={"nameid": nameid, "timestamp": "1526628347", "code": "1f38fc"},
    )
    assert response.status_code == 200, response.text
    token = response.json()
    assert token["user"]["username"] == "test@gilead.com"
    assert token["user"]["auth_type"] == "admin"
    assert token["user"]["auth_info"] == {}

    me = client.get(
        "/api/v2/auth/me", headers={"Authorization": f"Bearer {token['access_token']}"}
    )
    assert me.status_code == 200
    assert me.json()["username"] == "test@gilead.com"
    assert me.json()["auth_type"] == "admin"
