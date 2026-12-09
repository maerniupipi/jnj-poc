from __future__ import annotations

import sys
from collections.abc import Callable
from pathlib import Path

from fastapi.testclient import TestClient

from xiaoying_quick.modules.identity.contracts import Role, UserRecord

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "unit"))
from semantic_fixtures import layer_raw  # noqa: E402


def _admin(seed_user, auth_headers) -> dict[str, str]:
    seed_user("admin", role=Role.ADMIN)
    return auth_headers("admin")


def test_plain_user_is_forbidden(
    client: TestClient, seed_user: Callable[..., UserRecord], auth_headers
) -> None:
    seed_user("alice", role=Role.USER)
    assert client.get("/api/v2/semantic/layer", headers=auth_headers("alice")).status_code == 403


def test_draft_validate_publish_rollback_flow(
    client: TestClient, seed_user: Callable[..., UserRecord], auth_headers
) -> None:
    headers = _admin(seed_user, auth_headers)
    empty = client.get("/api/v2/semantic/layer", headers=headers).json()
    assert empty["published"] is None and empty["draft"] is None

    saved = client.put(
        "/api/v2/semantic/draft", headers=headers, json={"content": layer_raw(), "note": "首版"}
    )
    assert saved.status_code == 200, saved.text
    assert saved.json()["item"]["status"] == "draft"

    report = client.post("/api/v2/semantic/validate", headers=headers, json={"source": "draft"})
    assert report.status_code == 200
    body = report.json()["report"]
    assert body["ok"] is True and body["probed"] is False

    published = client.post("/api/v2/semantic/publish", headers=headers)
    assert published.status_code == 200, published.text
    assert published.json()["item"]["version"] == 1

    layer = client.get("/api/v2/semantic/layer", headers=headers).json()
    assert layer["published"]["content"]["metrics"][0]["id"] == "act"
    assert layer["derived"]["achi"]["dimensions"] == ["month", "year", "bu"]
    assert layer["derived"]["achi"]["formula"] == "实际销售额 / NULLIF(计划销售额, 0)"

    changed = layer_raw()
    changed["metrics"][0]["label"] = "改名"
    client.put("/api/v2/semantic/draft", headers=headers, json={"content": changed, "note": "改名"})
    assert client.post("/api/v2/semantic/publish", headers=headers).json()["item"]["version"] == 2

    rolled = client.post("/api/v2/semantic/revisions/1/rollback", headers=headers)
    assert rolled.status_code == 200, rolled.text
    assert rolled.json()["item"]["version"] == 3
    history = client.get("/api/v2/semantic/revisions", headers=headers).json()["items"]
    assert [(r["version"], r["status"]) for r in history] == [
        (3, "published"),
        (2, "archived"),
        (1, "archived"),
    ]
    assert client.get("/api/v2/semantic/revisions/3", headers=headers).json()["item"]["content"][
        "metrics"
    ][0]["label"] == "实际销售额"


def test_structure_error_returns_report(
    client: TestClient, seed_user: Callable[..., UserRecord], auth_headers
) -> None:
    headers = _admin(seed_user, auth_headers)
    raw = layer_raw()
    raw["metrics"].append({"id": "bad", "type": "derived", "expr": "{nope}"})
    response = client.put("/api/v2/semantic/draft", headers=headers, json={"content": raw})
    assert response.status_code == 422
    assert "nope" in response.json()["report"]["issues"][0]["message"]


def test_publish_blocked_by_compile_error(
    client: TestClient, seed_user: Callable[..., UserRecord], auth_headers
) -> None:
    headers = _admin(seed_user, auth_headers)
    raw = layer_raw()
    raw["dimensions"][1]["bindings"]["sales"]["expr"] = "{ghost}.line"
    client.put("/api/v2/semantic/draft", headers=headers, json={"content": raw})
    response = client.post("/api/v2/semantic/publish", headers=headers)
    assert response.status_code == 422
    issues = response.json()["report"]["issues"]
    assert any(i["metric"] == "act" and "ghost" in i["message"] for i in issues)


def test_preview_compiles_and_reports_missing_executor(
    client: TestClient, seed_user: Callable[..., UserRecord], auth_headers
) -> None:
    headers = _admin(seed_user, auth_headers)
    client.put("/api/v2/semantic/draft", headers=headers, json={"content": layer_raw()})
    only_sql = client.post(
        "/api/v2/semantic/preview",
        headers=headers,
        json={
            "source": "draft",
            "execute": False,
            "query": {"metrics": ["达成率"], "dimensions": ["BU"], "time": {"window": "ytd"}},
        },
    ).json()
    assert only_sql["error"] is None
    assert only_sql["columns"] == ["bu", "achi"]
    assert only_sql["query"]["metrics"] == ["achi"]
    assert "WITH q0 AS" in only_sql["sql"]
    assert "\n" in only_sql["sql_pretty"]

    executed = client.post(
        "/api/v2/semantic/preview",
        headers=headers,
        json={"source": "draft", "query": {"metrics": ["act"]}},
    ).json()
    assert executed["error"]["kind"] == "no_executor"
    assert executed["sql"]

    bad = client.post(
        "/api/v2/semantic/preview",
        headers=headers,
        json={"source": "draft", "query": {"metrics": ["achi"], "dimensions": ["hospital"]}},
    ).json()
    assert bad["error"]["kind"] == "unsupported_dimension"


def test_reviewer_can_edit(
    client: TestClient, seed_user: Callable[..., UserRecord], auth_headers
) -> None:
    seed_user("rev", role=Role.KNOWLEDGE_REVIEWER)
    response = client.put(
        "/api/v2/semantic/draft", headers=auth_headers("rev"), json={"content": layer_raw()}
    )
    assert response.status_code == 200, response.text


def test_validate_inline_without_probe(
    client: TestClient, seed_user: Callable[..., UserRecord], auth_headers
) -> None:
    headers = _admin(seed_user, auth_headers)
    raw = layer_raw()
    raw["metrics"].append({"id": "bad", "type": "derived", "expr": "{nope}"})
    report = client.post(
        "/api/v2/semantic/validate",
        headers=headers,
        json={"source": "inline", "content": raw, "probe": False},
    ).json()["report"]
    assert report["ok"] is False and report["probed"] is False
    assert any("nope" in issue["message"] for issue in report["issues"])
