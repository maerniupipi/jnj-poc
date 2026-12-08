from __future__ import annotations

from collections.abc import Callable
from urllib.parse import quote

from fastapi.testclient import TestClient

from xiaoying_quick.modules.identity.contracts import Role, UserRecord


def _headers(
    client: TestClient, seed_user: Callable[..., UserRecord], auth_headers
) -> dict[str, str]:
    seed_user("admin", role=Role.ADMIN)
    return auth_headers("admin")


def test_admin_can_register_workflow_and_bind_it(
    client: TestClient,
    seed_user: Callable[..., UserRecord],
    auth_headers: Callable[..., dict[str, str]],
) -> None:
    headers = _headers(client, seed_user, auth_headers)
    created = client.post(
        "/api/v2/admin/tools/registered",
        headers=headers,
        json={
            "name": "sales_workflow",
            "description": "按区域查询销售数据",
            "source_type": "workflow",
            "source_id": "17",
            "source_name": "销售工作流",
            "source_description": "中台销售工作流",
            "parameters": [
                {"name": "input", "type": "NUMBER", "description": "问题编号", "required": True},
                {"name": "region", "type": "STRING", "description": "区域", "required": True}
            ],
        },
    )
    assert created.status_code == 201, created.text
    item = created.json()["item"]
    assert item["registered"] is True
    assert item["source_type"] == "workflow"
    assert item["label"] == "sales_workflow"
    assert item["description"] == "按区域查询销售数据"
    assert item["source_name"] == "销售工作流"
    assert [param["name"] for param in item["parameterTree"]] == ["input", "region"]
    assert item["parameterTree"][0]["type"] == "NUMBER"

    listed = client.get("/api/v2/admin/tools", headers=headers)
    assert listed.status_code == 200
    names = [tool["name"] for tool in listed.json()["items"]]
    assert "sales_workflow" in names

    bound = client.put(
        "/api/v2/admin/tools/registered/sales_workflow/binding",
        headers=headers,
        json={"binding": ["lab", "xlsx"]},
    )
    assert bound.status_code == 200, bound.text
    assert bound.json()["item"]["binding"] == ["lab", "xlsx"]

    listed = client.get("/api/v2/admin/tools", headers=headers)
    tool = next(row for row in listed.json()["items"] if row["name"] == "sales_workflow")
    assert tool["binding"] == ["lab", "xlsx"]
    assert {row["name"] for row in tool["usedBy"]} == {"实验室", "XLSX"}


def test_registered_tool_can_be_renamed_and_deleted(
    client: TestClient,
    seed_user: Callable[..., UserRecord],
    auth_headers: Callable[..., dict[str, str]],
) -> None:
    headers = _headers(client, seed_user, auth_headers)
    created = client.post(
        "/api/v2/admin/tools/registered",
        headers=headers,
        json={
            "name": "editable_tool",
            "description": "原始描述",
            "source_type": "third_party",
            "request_config": {"url": "https://example.test/api", "method": "POST"},
            "parameters": [{"name": "query", "type": "STRING", "required": True}],
        },
    )
    assert created.status_code == 201, created.text

    updated = client.put(
        "/api/v2/admin/tools/registered/editable_tool",
        headers=headers,
        json={
            "name": "可编辑工具",
            "description": "修改后的描述",
            "parameters": [{"name": "query", "type": "STRING", "description": "查询内容"}],
        },
    )
    assert updated.status_code == 200, updated.text
    item = updated.json()["item"]
    assert item["name"] == "可编辑工具"
    assert item["label"] == "可编辑工具"
    assert item["description"] == "修改后的描述"
    assert item["request_config"]["url"] == "https://example.test/api"

    names = [tool["name"] for tool in client.get("/api/v2/admin/tools", headers=headers).json()["items"]]
    assert "可编辑工具" in names
    assert "editable_tool" not in names

    deleted = client.delete(
        f"/api/v2/admin/tools/registered/{quote('可编辑工具')}",
        headers=headers,
    )
    assert deleted.status_code == 200, deleted.text
    names = [tool["name"] for tool in client.get("/api/v2/admin/tools", headers=headers).json()["items"]]
    assert "可编辑工具" not in names


def test_lab_tool_rejects_custom_top_level_fields(
    client: TestClient,
    seed_user: Callable[..., UserRecord],
    auth_headers: Callable[..., dict[str, str]],
) -> None:
    headers = _headers(client, seed_user, auth_headers)
    response = client.post(
        "/api/v2/admin/tools/registered",
        headers=headers,
        json={
            "name": "bad_lab_tool",
            "description": "错误实验室工具",
            "source_type": "lab",
            "source_id": "lab-1",
            "parameters": [
                {"name": "content", "type": "STRING"},
                {"name": "features", "type": "OBJECT"},
                {"name": "region", "type": "STRING"},
            ],
        },
    )
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "VALIDATION_FAILED"


def test_third_party_tool_requires_http_url(
    client: TestClient,
    seed_user: Callable[..., UserRecord],
    auth_headers: Callable[..., dict[str, str]],
) -> None:
    headers = _headers(client, seed_user, auth_headers)
    response = client.post(
        "/api/v2/admin/tools/registered",
        headers=headers,
        json={
            "name": "third_party_tool",
            "description": "第三方工具",
            "source_type": "third_party",
            "request_config": {"url": "ftp://example.test/api", "method": "POST"},
        },
    )
    assert response.status_code == 422
