from __future__ import annotations

import pytest

from tests.api.test_chatbots import workbook_bytes
from xiaoying_quick.bootstrap.settings import Settings
from xiaoying_quick.infrastructure.chatbots import ChatbotStore
from xiaoying_quick.modules.identity.contracts import Role
from xiaoying_quick.shared.errors import NotFound


def test_delivery_defaults_to_both_database_and_personal_xlsx():
    assert Settings(_env_file=None).chatbot_mode == "dual"


def test_dual_catalog_keeps_private_uploads_and_admin_configuration_separate(
    settings, client, seed_user, auth_headers,
):
    settings.chatbot_mode = "dual"
    seed_user("owner")
    seed_user("other")
    seed_user("admin", role=Role.ADMIN)
    owner, other, admin = (auth_headers(name) for name in ("owner", "other", "admin"))
    public = client.get("/api/v2/chatbots/entrances").json()
    assert {item["id"] for item in public} == {"ddi", "xlsx", "combined"}
    assert all("workbooks" not in item for item in public)
    uploaded = client.post(
        "/api/v2/chatbots/xlsx/workbooks", headers=owner,
        files={"file": ("private.xlsx", workbook_bytes())},
    )
    assert uploaded.status_code == 201
    book = uploaded.json()
    catalogs = {}
    for name, headers in (("owner", owner), ("other", other), ("admin", admin)):
        catalogs[name] = {
            bot["id"]: bot for bot in client.get("/api/v2/chatbots", headers=headers).json()
        }
        assert set(catalogs[name]) == {"ddi", "xlsx", "combined"}
        assert catalogs[name]["ddi"]["lab_ids"] == ["actual"]
        assert catalogs[name]["ddi"]["workbooks"] == []
    assert catalogs["owner"]["xlsx"]["workbook_ids"] == [book["id"]]
    assert catalogs["other"]["xlsx"]["workbooks"] == []
    assert catalogs["admin"]["xlsx"]["workbooks"] == []
    assert client.put(
        "/api/v2/admin/chatbots/xlsx", headers=admin,
        json={"name": "share", "lab_ids": ["actual"]},
    ).status_code == 422
    assert client.get("/api/v2/chatbots", headers=owner).json()[1]["personal_uploads"]


def test_switching_between_single_dual_and_legacy_modes_preserves_workbooks(tmp_path):
    path = tmp_path / "chatbots.sqlite3"
    single = ChatbotStore(path, xlsx_only=True)
    book = single.upload_personal_workbook("xlsx", "owner", "private.xlsx", workbook_bytes())
    dual = ChatbotStore(path, mode="dual")
    assert {bot["id"] for bot in dual.list()} == {"ddi", "xlsx", "combined"}
    assert [item["id"] for item in dual.personal_workbooks("xlsx", "owner")] == [book["id"]]
    legacy = ChatbotStore(path, mode="full")
    assert legacy.get("behavior")["workbook_ids"] == ["workbook_behavior_sample"]
    dual = ChatbotStore(path, mode="dual")
    assert {bot["id"] for bot in dual.list()} == {"ddi", "xlsx", "combined"}
    with pytest.raises(NotFound):
        dual.get("behavior")
    single = ChatbotStore(path, mode="xlsx")
    assert [bot["id"] for bot in single.list()] == ["xlsx"]
    assert single.workbook(book["id"])["owner_id"] == "owner"

def test_admin_creates_each_source_type_and_personal_file_overrides_only_its_owner(
    settings, client, seed_user, auth_headers,
):
    settings.chatbot_mode = "dual"
    for name, role in (("creator", Role.ADMIN), ("alice", Role.USER), ("bob", Role.USER)):
        seed_user(name, role=role)
    admin, alice, bob = (auth_headers(name) for name in ("creator", "alice", "bob"))
    def upload(path, headers, name):
        response = client.post(path, headers=headers, files={"file": (name, workbook_bytes())})
        assert response.status_code == 201, response.text
        return response.json()["id"]

    duplicate = [("file", ("one.xlsx", workbook_bytes())), ("file", ("two.xlsx", workbook_bytes()))]
    assert client.post("/api/v2/admin/chatbot-workbooks", headers=admin, files=duplicate).status_code == 422
    shared = upload("/api/v2/admin/chatbot-workbooks", admin, "shared.xlsx")
    for mode, labs, books in (("xlsx", [], [shared]), ("lab", ["actual"], []), ("combined", ["actual"], [shared])):
        body = {"name": mode, "source_mode": mode, "lab_ids": labs, "workbook_ids": books}
        assert client.post("/api/v2/admin/chatbots", json=body, headers=alice).status_code == 403
        created = client.post("/api/v2/admin/chatbots", json=body, headers=admin)
        assert created.status_code == 201, created.text
        assert created.json()["source_mode"] == mode
    endpoint = "/api/v2/admin/chatbots/combined"
    body = {"name": "组合", "source_mode": "combined", "lab_ids": ["actual"], "workbook_ids": [shared]}
    assert client.put(endpoint, json=body, headers=admin).status_code == 200
    assert client.put(endpoint, json=body | {"workbook_ids": [shared, shared]}, headers=admin).status_code == 422
    assert client.post("/api/v2/admin/chatbots", json=body | {"workbook_ids": []}, headers=admin).status_code == 422
    def books_for(headers):
        return next(b for b in client.get("/api/v2/chatbots", headers=headers).json() if b["id"] == "combined")["workbooks"]
    assert books_for(alice)[0]["shared"] and books_for(alice)[0]["id"] == shared
    private = upload("/api/v2/chatbots/combined/workbooks", alice, "my.xlsx")
    assert [book["id"] for book in books_for(alice)] == [private]
    assert [book["id"] for book in books_for(bob)] == [shared]
    assert client.put(endpoint, json=body | {"workbook_ids": [private]}, headers=admin).status_code == 422
    assert client.delete("/api/v2/chatbots/combined/workbooks/" + private, headers=alice).status_code == 204
    assert [book["id"] for book in books_for(alice)] == [shared]


def test_old_default_database_bot_name_becomes_wen_shu_assistant(tmp_path):
    import json
    import sqlite3

    path = tmp_path / "chatbots.sqlite3"
    assert ChatbotStore(path, mode="dual").get("ddi")["name"] == "问数助手"
    # 模拟已部署环境：库里还是旧默认名
    def rename(name):
        with sqlite3.connect(path) as db:
            db.execute("UPDATE chatbots SET body=? WHERE id='ddi'", (json.dumps(body | {"name": name}),))

    with sqlite3.connect(path) as db:
        body = json.loads(db.execute("SELECT body FROM chatbots WHERE id='ddi'").fetchone()[0])
    rename("实验室问数助手")
    assert ChatbotStore(path, mode="dual").get("ddi")["name"] == "问数助手"
    # 管理员改过的名字保留
    rename("华东问数")
    assert ChatbotStore(path, mode="dual").get("ddi")["name"] == "华东问数"
