"""The asker's memory document over HTTP: rows, their history, and restore."""

from __future__ import annotations

from typing import Callable

from fastapi.testclient import TestClient

from xiaoying_quick.modules.identity.contracts import UserRecord


def test_memory_document_keeps_every_change_and_can_restore_one(
    client: TestClient,
    seed_user: Callable[..., UserRecord],
    auth_headers: Callable[..., dict[str, str]],
) -> None:
    seed_user("alice")
    seed_user("bob")
    alice = auth_headers("alice")
    bob = auth_headers("bob")

    created = client.post(
        "/api/v2/memory",
        json={"category": "address", "content": "称呼：罗氏小伙伴"},
        headers=alice,
    )
    assert created.status_code == 201, created.text
    entry_id = created.json()["id"]
    assert created.json()["state"] == "active"
    assert created.json()["version"] == 1

    updated = client.put(
        f"/api/v2/memory/{entry_id}",
        json={"category": "address", "content": "称呼：罗总"},
        headers=alice,
    )
    assert updated.status_code == 200
    assert updated.json()["version"] == 2

    revoked = client.delete(f"/api/v2/memory/{entry_id}", headers=alice)
    assert revoked.status_code == 200
    assert revoked.json()["state"] == "revoked"
    assert revoked.json()["version"] == 3

    changes = client.get("/api/v2/memory/revisions", headers=alice).json()
    assert [(change["version"], change["state"]) for change in changes] == [
        (3, "revoked"),
        (2, "active"),
        (1, "active"),
    ]
    assert all(change["memory_id"] == entry_id for change in changes)
    assert [change["current"] for change in changes] == [True, False, False]
    assert changes[0]["entry_state"] == "revoked"
    # The content guard stores NFKC-normalized text, so the full-width colon
    # of the posted title comes back half-width.
    assert changes[0]["content"] == "称呼:罗总"

    # The document belongs to one account: nobody else reads or restores it.
    assert client.get("/api/v2/memory/revisions", headers=bob).json() == []
    first_version = changes[-1]["id"]
    assert (
        client.post(
            f"/api/v2/memory/{entry_id}/restore", json={"revision_id": first_version}, headers=bob
        ).status_code
        == 404
    )

    restored = client.post(
        f"/api/v2/memory/{entry_id}/restore", json={"revision_id": first_version}, headers=alice
    )
    assert restored.status_code == 200, restored.text
    body = restored.json()
    assert body["state"] == "active"
    assert body["content"] == "称呼:罗氏小伙伴"
    assert body["version"] == 4

    live = client.get("/api/v2/memory", headers=alice).json()
    assert [(entry["content"], entry["version"]) for entry in live] == [("称呼:罗氏小伙伴", 4)]

    after = client.get("/api/v2/memory/revisions", headers=alice).json()
    assert [(change["version"], change["state"]) for change in after] == [
        (4, "active"),
        (3, "revoked"),
        (2, "active"),
        (1, "active"),
    ]
    assert [change["current"] for change in after] == [True, False, False, False]


def test_restore_rejects_an_unknown_revision_without_touching_the_entry(
    client: TestClient,
    seed_user: Callable[..., UserRecord],
    auth_headers: Callable[..., dict[str, str]],
) -> None:
    seed_user("alice")
    alice = auth_headers("alice")
    entry_id = client.post(
        "/api/v2/memory", json={"content": "以后回答先给结论"}, headers=alice
    ).json()["id"]

    missing = client.post(
        f"/api/v2/memory/{entry_id}/restore", json={"revision_id": "memrev_missing"}, headers=alice
    )
    assert missing.status_code == 404
    assert client.get("/api/v2/memory", headers=alice).json()[0]["version"] == 1

    unknown_entry = client.post(
        "/api/v2/memory/mem_missing/restore", json={"revision_id": "memrev_x"}, headers=alice
    )
    assert unknown_entry.status_code == 404
