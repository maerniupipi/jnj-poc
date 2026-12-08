import json
from collections.abc import Callable

from fastapi.testclient import TestClient

from xiaoying_quick.infrastructure.eval_xlsx import (
    EvalRow,
    EvalSheet,
    EvalWorkbook,
    dump_xlsx,
    parse_xlsx,
)
from xiaoying_quick.modules.identity.contracts import Role, UserRecord


def _xlsx(metadata: str = '{"职位":"地区经理"}') -> bytes:
    return dump_xlsx(
        EvalWorkbook(
            filename="管理员评测.xlsx",
            sheets=(
                EvalSheet(
                    name="题目",
                    headers=("问题", "metadata"),
                    rows=(
                        EvalRow(
                            row_number=2,
                            values={"问题": "敏感题目正文", "metadata": metadata},
                        ),
                    ),
                ),
            ),
        )
    )


def _import(
    client: TestClient,
    headers: dict[str, str],
    *,
    metadata: str = '{"职位":"地区经理"}',
    options: dict[str, object] | None = None,
):
    return client.post(
        "/api/v2/admin/eval-batches/import",
        params={
            "options": json.dumps(
                options or {"chatbot_id": "ddi", "concurrency": 2, "failure_retry_limit": 1}
            )
        },
        files={
            "file": (
                "管理员评测.xlsx",
                _xlsx(metadata),
                "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            )
        },
        headers=headers,
    )


def test_admin_eval_batch_import_list_export_and_audit(
    client: TestClient,
    seed_user: Callable[..., UserRecord],
    auth_headers: Callable[..., dict[str, str]],
) -> None:
    seed_user("admin-eval", role=Role.ADMIN)
    headers = auth_headers("admin-eval")

    created = _import(client, headers)
    assert created.status_code == 201, created.text
    body = created.json()
    assert body["chatbot_id"] == "ddi"
    assert body["concurrency"] == 2
    assert body["failure_retry_limit"] == 1
    batch_id = body["id"]

    listed = client.get("/api/v2/admin/eval-batches", headers=headers)
    assert listed.status_code == 200
    assert listed.json()["items"][0]["id"] == batch_id

    items = client.get(f"/api/v2/admin/eval-batches/{batch_id}/items", headers=headers)
    assert items.status_code == 200
    assert items.json()["items"][0]["metadata"] == {"职位": "地区经理"}

    exported = client.get(f"/api/v2/admin/eval-batches/{batch_id}/export", headers=headers)
    assert exported.status_code == 200
    workbook = parse_xlsx(exported.content)
    values = workbook.sheets[0].rows[0].values
    assert values["metadata"] == '{"职位": "地区经理"}'
    assert values["状态"] == "pending"
    assert "尝试次数" in workbook.sheets[0].headers

    events = client.get("/api/v2/admin/audit", headers=headers)
    assert events.status_code == 200
    imported = next(
        event
        for event in events.json()["items"]
        if event["action"] == "admin.eval_batch.import"
    )
    assert "敏感题目正文" not in json.dumps(imported, ensure_ascii=False)


def test_admin_eval_import_validates_role_metadata_and_bounds(
    client: TestClient,
    seed_user: Callable[..., UserRecord],
    auth_headers: Callable[..., dict[str, str]],
) -> None:
    seed_user("ordinary-eval")
    user_headers = auth_headers("ordinary-eval")
    assert _import(client, user_headers).status_code == 403

    seed_user("admin-invalid", role=Role.ADMIN)
    admin_headers = auth_headers("admin-invalid")
    assert _import(client, admin_headers, metadata="[]").status_code == 422
    assert _import(client, admin_headers, metadata="{}").status_code == 422
    assert _import(client, admin_headers, metadata="not-json").status_code == 422
    response = _import(
        client,
        admin_headers,
        options={"chatbot_id": "ddi", "concurrency": 9, "failure_retry_limit": 4},
    )
    assert response.status_code == 422


def test_admin_eval_batch_state_actions(
    client: TestClient,
    seed_user: Callable[..., UserRecord],
    auth_headers: Callable[..., dict[str, str]],
) -> None:
    seed_user("admin-actions", role=Role.ADMIN)
    headers = auth_headers("admin-actions")
    batch_id = _import(client, headers).json()["id"]

    started = client.post(f"/api/v2/admin/eval-batches/{batch_id}/start", headers=headers)
    assert started.status_code == 200, started.text
    assert started.json()["status"] == "running"
    paused = client.post(f"/api/v2/admin/eval-batches/{batch_id}/pause", headers=headers)
    assert paused.status_code == 200
    assert paused.json()["status"] == "paused"
    resumed = client.post(f"/api/v2/admin/eval-batches/{batch_id}/resume", headers=headers)
    assert resumed.status_code == 200
    stopped = client.post(f"/api/v2/admin/eval-batches/{batch_id}/stop", headers=headers)
    assert stopped.status_code == 200
    assert stopped.json()["status"] == "stopped"
