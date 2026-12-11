from __future__ import annotations

import sys
from collections.abc import Callable
from pathlib import Path

from fastapi.testclient import TestClient

from xiaoying_quick.modules.identity.contracts import Role, UserRecord

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "unit"))
from semantic_fixtures import layer_raw  # noqa: E402

URL = "/api/v2/admin/data-permissions"


def _admin(seed_user, auth_headers) -> dict[str, str]:
    seed_user("admin", role=Role.ADMIN)
    return auth_headers("admin")


def _publish_layer(client: TestClient, headers: dict[str, str]) -> None:
    raw = layer_raw()
    # 迷你语义层里用「医院」维度当权限维度：只绑定在 sales 上，plan 套不上
    client.put("/api/v2/semantic/draft", headers=headers, json={"content": raw})
    assert client.post("/api/v2/semantic/publish", headers=headers).status_code == 200


def test_only_admin_can_manage(client: TestClient, seed_user: Callable[..., UserRecord], auth_headers) -> None:
    seed_user("rev", role=Role.KNOWLEDGE_REVIEWER)
    assert client.get(f"{URL}/groups", headers=auth_headers("rev")).status_code == 403


def test_group_crud_and_user_scope_preview(
    client: TestClient, seed_user: Callable[..., UserRecord], auth_headers
) -> None:
    headers = _admin(seed_user, auth_headers)
    alice = seed_user("alice", role=Role.USER)
    bob = seed_user("bob", role=Role.USER)
    _publish_layer(client, headers)

    created = client.post(
        f"{URL}/groups",
        headers=headers,
        json={"name": "华东一区", "rules": [{"dimension": "hospital", "op": "in", "values": ["H1", "H2"]}],
              "member_ids": [alice.id]},
    )
    assert created.status_code == 201, created.text
    group = created.json()["item"]
    assert group["member_ids"] == [alice.id]

    dup = client.post(f"{URL}/groups", headers=headers, json={"name": "华东一区"})
    assert dup.status_code == 409

    preview = client.get(f"{URL}/users/{alice.id}/scope", headers=headers).json()
    assert preview["scope"]["mode"] == "restricted"
    assert "医院属于「H1、H2」" in preview["scope"]["description"]
    assert [g["name"] for g in preview["groups"]] == ["华东一区"]

    denied = client.get(f"{URL}/users/{bob.id}/scope", headers=headers).json()
    assert denied["scope"]["mode"] == "deny" and "没有加入" in denied["reason"]
    admin_view = client.get(f"{URL}/users/{seed_user('root', role=Role.ADMIN).id}/scope", headers=headers).json()
    assert admin_view["scope"]["mode"] == "all"

    updated = client.put(
        f"{URL}/groups/{group['id']}",
        headers=headers,
        json={"name": "华东一区", "all_data": True, "member_ids": [alice.id, bob.id]},
    )
    assert updated.status_code == 200
    assert client.get(f"{URL}/users/{bob.id}/scope", headers=headers).json()["scope"]["mode"] == "all"

    assert client.delete(f"{URL}/groups/{group['id']}", headers=headers).status_code == 200
    assert client.get(f"{URL}/groups", headers=headers).json()["items"] == []


def test_dimensions_report_uncovered_models(
    client: TestClient, seed_user: Callable[..., UserRecord], auth_headers
) -> None:
    headers = _admin(seed_user, auth_headers)
    _publish_layer(client, headers)
    items = {d["id"]: d for d in client.get(f"{URL}/dimensions", headers=headers).json()["items"]}
    hospital = items["hospital"]
    assert [m["id"] for m in hospital["models"]] == ["sales"]
    assert [m["id"] for m in hospital["uncovered_models"]] == ["plan"]
    options = client.get(f"{URL}/options", headers=headers, params={"dimension": "bu"}).json()
    assert {o["value"] for o in options["items"]} == {"BIO", "WCH"}
    assert "未配置业务库直连" in options["note"]


def test_board_cannot_be_shared_to_a_narrower_scope(
    client: TestClient, seed_user: Callable[..., UserRecord], auth_headers
) -> None:
    headers = _admin(seed_user, auth_headers)
    restricted = seed_user("carol", role=Role.USER)
    _publish_layer(client, headers)
    client.post(f"{URL}/groups", headers=headers,
                json={"name": "只看 H1", "rules": [{"dimension": "hospital", "values": ["H1"]}],
                      "member_ids": [restricted.id]})
    board = client.post("/api/v2/workspace/boards", headers=headers, json={"name": "管理员看板"})
    assert board.status_code == 201, board.text
    item = board.json()["item"] if "item" in board.json() else board.json()
    response = client.put(
        f"/api/v2/workspace/boards/{item['id']}/access",
        headers=headers,
        json={"version": item["version"], "members": [{"user_id": restricted.id, "role": "viewer"}]},
    )
    assert response.status_code == 422, response.text
    assert "数据范围与创建者不同" in response.json()["error"]["message"]


def test_admin_can_create_plain_users_and_change_roles(
    client: TestClient, seed_user: Callable[..., UserRecord], auth_headers
) -> None:
    headers = _admin(seed_user, auth_headers)
    created = client.post(
        "/api/v2/auth/users", headers=headers,
        json={"username": "rep01", "password": "password-123", "role": "user"},
    )
    assert created.status_code == 201, created.text
    assert created.json()["role"] == "user"
    legacy = client.post("/api/v2/auth/users", headers=headers,
                         json={"username": "boss", "password": "password-123"})
    assert legacy.json()["role"] == "admin"
    changed = client.put(f"/api/v2/auth/users/{legacy.json()['id']}/role", headers=headers, json={"role": "user"})
    assert changed.status_code == 200 and changed.json()["role"] == "user"
    me = client.get("/api/v2/auth/me", headers=headers).json()
    self_change = client.put(f"/api/v2/auth/users/{me['id']}/role", headers=headers, json={"role": "user"})
    assert self_change.status_code == 422
