from types import SimpleNamespace

from xiaoying_quick.application.analysis_access import access_stamp
from xiaoying_quick.infrastructure.chatbots import ChatbotStore
from xiaoying_quick.infrastructure.persistence.models.runs import RunModel
from xiaoying_quick.infrastructure.persistence.repositories.chat import SqlAlchemyChatRepository
from xiaoying_quick.infrastructure.persistence.repositories.runs import SqlAlchemyRunRepository
from xiaoying_quick.modules.chat.contracts import MessageRole
from xiaoying_quick.modules.identity.contracts import Role
from xiaoying_quick.modules.identity.service import IdentityService
from xiaoying_quick.modules.runs.service import RunService

SKILLS = "/api/v2/skill-packs"
ADMIN = "/api/v2/admin/skill-packs"
SNAPS = "/api/v2/answer-snapshots"
METHOD = {
    "name": "月度复盘",
    "blurb": "按当前月份复盘",
    "prompt": "按本次问题确定期间和维度，核验分子与分母的覆盖范围，先查总体再按贡献下钻。"
    "使用当前助手绑定的数据源重新查询，对汇总值、单位、币种和比较期逐项核验。"
    "对缺少分母或比较期的比率标为缺数，输出本期结论和可验证的后续问题。",
}


def test_deleting_the_seeded_system_skill_survives_catalog_reload(client, seed_user, auth_headers):
    seed_user("reviewer", role=Role.ADMIN)
    admin = auth_headers("reviewer")
    report = client.get(ADMIN, headers=admin).json()["items"]
    assert [item["id"] for item in report] == ["ddi_sales_report"]
    assert client.delete(f"{ADMIN}/ddi_sales_report", headers=admin).status_code == 204
    assert client.get(ADMIN, headers=admin).json()["items"] == []
    assert client.get(SKILLS + "/mountable", headers=admin).json()["items"] == []


def test_private_skills_restricted_mount_and_opt_in_publication(client, seed_user, auth_headers):
    seed_user("alice")
    seed_user("bob")
    seed_user("reviewer", role=Role.ADMIN)
    alice, bob, admin = [auth_headers(name) for name in ("alice", "bob", "reviewer")]
    item = client.post(
        SKILLS + "/mine", headers=alice, json={**METHOD, "chatbot_id": "ddi"}
    ).json()["item"]
    path = SKILLS + "/mine/" + item["id"]
    assert item["visibility"] == "personal"
    assert client.patch(path, headers=bob, json={"name": "越权"}).status_code == 404
    assert client.delete(path, headers=bob).status_code == 404
    assert (
        client.patch(ADMIN + "/" + item["id"], headers=admin, json={"name": "越权"}).status_code
        == 404
    )
    assert client.get(ADMIN + "/review", headers=admin).json()["items"] == []
    assert item["id"] in client.get(SKILLS + "/mountable?chatbot_id=ddi", headers=alice).text
    assert (
        item["id"] not in client.get(SKILLS + "/mountable?chatbot_id=behavior", headers=alice).text
    )
    assert item["id"] not in client.get(SKILLS + "/mountable", headers=bob).text
    assert (
        client.post(
            "/api/v2/chat",
            headers=bob,
            json={"question": "销售额", "insight_skill_pack_id": item["id"]},
        ).status_code
        == 422
    )
    assert client.post(path + "/submit", headers=alice).status_code == 200
    client.patch(path, headers=alice, json={"name": "按品牌复盘"})
    assert client.get(ADMIN + "/review", headers=admin).json()["items"] == []
    client.post(path + "/submit", headers=alice)
    approved = client.get(ADMIN + "/review", headers=admin).json()["items"][0]
    url = ADMIN + "/review/" + item["id"] + "/publish"
    assert (
        client.post(url, headers=bob, json={"revision": approved["updated_at"]}).status_code == 403
    )
    assert client.post(url, headers=admin, json={"revision": "old"}).status_code == 409
    copy = client.post(url, headers=admin, json={"revision": approved["updated_at"]}).json()["item"]
    assert copy["id"] != item["id"] and copy["visibility"] == "system"
    assert (
        client.post(url, headers=admin, json={"revision": approved["updated_at"]}).status_code
        == 404
    )
    assert copy["id"] in client.get(SKILLS + "/mountable", headers=bob).text
    assert client.delete(path, headers=alice).status_code == 204


def test_whole_window_confirmation_snapshots_and_scope_revocation(
    client, app, seed_user, auth_headers, monkeypatch
):
    user = seed_user("analyst")
    seed_user("reviewer", role=Role.ADMIN)
    seed_user("other")
    me, admin, other = [auth_headers(name) for name in ("analyst", "reviewer", "other")]
    settings = app.state.settings
    bots = ChatbotStore(
        settings.secret_store_path.parent / "chatbots.sqlite3",
        mode=settings.chatbot_mode,
        database_url=settings.database_url,
    )
    principal = IdentityService.principal_from_user(user)
    bot = bots.require("ddi", principal)
    stamp = access_stamp(principal, bot, bots.active_workbook_ids(bot, user.id))
    prompts = []
    run_ids = []

    class Model:
        async def complete_json(self, *, purpose, user_prompt, **kwargs):
            prompts.append((purpose, user_prompt))
            return SimpleNamespace(
                payload={"notes": "从已证实的指标保留下钻步骤"}
                if purpose.endswith("notes")
                else METHOD
            )

        async def aclose(self):
            pass

    monkeypatch.setattr(
        "xiaoying_quick.api.routers.skill_packs.build_model_registry",
        lambda *_: SimpleNamespace(active_client=Model),
    )
    with app.state.session_factory() as db:
        chats = SqlAlchemyChatRepository(db)
        session = chats.create_session("session-save", user.id, "月度分析")
        runs = RunService(SqlAlchemyRunRepository(db))
        for i, question in enumerate(["早期确认按结算月", "最后按区域下钻"]):
            run = runs.create_run(
                principal=principal,
                question=question,
                session_id=session.id,
                idempotency_key=None,
                insight_meta={"analysis_access": stamp},
            ).run
            run_ids.append(run.id)
            chats.append_message(f"q-{i}", session.id, MessageRole.USER, question, run.id)
            answer = "分析过程" * 25000 if not i else "华南本期销售额为120元。"
            chats.append_message(f"a-{i}", session.id, MessageRole.ASSISTANT, answer, run.id)
            db.get(RunModel, run.id).status = "completed"
        event = runs.append_event(
            run_id=run.id,
            event_type="chart.ready",
            payload={
                "charts": [
                    {"type": "bar", "label": "柱图", "option": {"series": []}},
                    {"type": "line", "label": "折线", "option": {"series": []}},
                ],
                "default_type": "bar",
            },
        )
        db.commit()
    draft_url = SKILLS + "/from-session/session-save/draft"
    assert client.post(draft_url, headers=admin).status_code == 404
    draft = client.post(draft_url, headers=me).json()
    assert draft["turns"] == 2 and draft["draft"]["name"] == METHOD["name"]
    raw = "".join(text for purpose, text in prompts if purpose.endswith("notes"))
    assert "早期确认按结算月" in raw and "最后按区域下钻" in raw
    prompts.clear()
    first = client.post(draft_url, params={"through_run_id": run_ids[0]}, headers=me).json()
    assert first["turns"] == 1
    notes = "".join(text for purpose, text in prompts if purpose.endswith("notes"))
    assert "早期确认按结算月" in notes and "最后按区域下钻" not in notes
    assert client.post(draft_url, params={"through_run_id": "other-run"}, headers=me).status_code == 404
    assert client.get(SKILLS + "/mine", headers=me).json()["items"] == []
    assert client.post(SKILLS + "/mine", headers=me, json=draft["draft"]).status_code == 201
    source = {
        "kind": "answer",
        "run_id": run.id,
        "views": {str(event.cursor): {"chart_type": "line"}},
    }
    path = SNAPS + "/" + run.id
    assert client.post(SNAPS, headers=other, json=source).status_code == 404
    assert client.post(SNAPS, headers=me, json=source).status_code == 200
    assert client.post(SNAPS, headers=me, json={**source, "views": {}}).status_code == 200
    frozen = client.get(path, headers=me).json()["item"]
    assert frozen["charts"][0]["default_type"] == "line" and "120元" in frozen["answer"]
    assert client.get(path, headers=admin).status_code == 404
    assert len(client.get(SNAPS, headers=me).json()["items"]) == 1
    assert (
        client.put(
            f"/api/v2/auth/users/{user.id}/simulation",
            headers=admin,
            json={
                "auth_type": "sales",
                "auth_info": {"lvl": "TS", "id": "S-100"},
            },
        ).status_code
        == 200
    )
    me = auth_headers("analyst")
    assert client.get(path, headers=me).status_code == 403
    assert client.post(draft_url, headers=me).status_code == 403
    assert client.get(SNAPS, headers=me).json()["items"] == []


def test_board_accepts_empty_creation_but_rejects_pinning_by_default(
    client, seed_user, auth_headers
):
    seed_user("board-owner")
    headers = auth_headers("board-owner")
    path = "/api/v2/workspace/boards"
    board = client.post(path, headers=headers, json={"name": "测试"}).json()
    source = {"kind": "answer_chart", "run_id": "unused", "chart_type": "bar"}
    assert (
        client.post(path, headers=headers, json={"name": "独立", "pin": source}).status_code == 403
    )
    assert (
        client.post(path + "/" + board["id"] + "/items", headers=headers, json=source).status_code
        == 403
    )


def test_skill_draft_uses_only_selected_completed_questions_in_conversation_order(
    client, app, seed_user, auth_headers, monkeypatch
):
    user = seed_user("analyst")
    seed_user("other")
    me, other = auth_headers("analyst"), auth_headers("other")
    principal = IdentityService.principal_from_user(user)
    settings = app.state.settings
    bots = ChatbotStore(
        settings.secret_store_path.parent / "chatbots.sqlite3",
        mode=settings.chatbot_mode,
        database_url=settings.database_url,
    )
    bot = bots.require("ddi", principal)
    stamp = access_stamp(principal, bot, bots.active_workbook_ids(bot, user.id))
    prompts = []

    class Model:
        async def complete_json(self, *, user_prompt, **kwargs):
            prompts.append(user_prompt)
            return SimpleNamespace(payload=METHOD)

        async def aclose(self):
            pass

    monkeypatch.setattr(
        "xiaoying_quick.api.routers.skill_packs.build_model_registry",
        lambda *_: SimpleNamespace(active_client=Model),
    )
    cases = [
        ("本期统计口径", "汇总口径答复", "completed", stamp),
        ("无关库存问题", "不相干答复", "completed", stamp),
        ("下钻区域贡献", "区域贡献答复", "partial", stamp),
        ("来源已变更", "失效历史答复", "completed", "expired"),
        ("仍在分析", None, "running", stamp),
    ]
    ids = []
    with app.state.session_factory() as db:
        chats = SqlAlchemyChatRepository(db)
        session_id = chats.create_session("session-choice", user.id, "区域分析").id
        runs = RunService(SqlAlchemyRunRepository(db))
        for index, (question, answer, run_status, access) in enumerate(cases):
            run = runs.create_run(
                principal=principal,
                question=question,
                session_id=session_id,
                idempotency_key=None,
                insight_meta={"analysis_access": access},
            ).run
            ids.append(run.id)
            chats.append_message(f"q-{index}", session_id, MessageRole.USER, question, run.id)
            if answer:
                chats.append_message(f"a-{index}", session_id, MessageRole.ASSISTANT, answer, run.id)
            runs.append_event(
                run_id=run.id,
                event_type="ask_user.answered",
                payload={"answer": f"确认内容 {index}"},
            )
            db.get(RunModel, run.id).status = run_status
        db.commit()

    source = SKILLS + "/from-session/" + session_id
    assert client.get(source + "/questions", headers=other).status_code == 404
    items = client.get(source + "/questions", headers=me).json()["items"]
    assert [row["run_id"] for row in items] == ids[:3]
    assert items[0]["question"] == "本期统计口径" and items[0]["created_at"]
    cutoff = {"through_run_id": ids[1]}
    earlier = client.get(source + "/questions", headers=me, params=cutoff).json()["items"]
    assert [row["run_id"] for row in earlier] == ids[:2]
    draft_url = source + "/draft"
    assert client.post(draft_url, headers=other, json={"run_ids": [ids[0]]}).status_code == 404
    assert client.post(draft_url, headers=me, json={"run_ids": []}).status_code == 422
    assert client.post(draft_url, headers=me, json={"run_ids": [ids[3]]}).status_code == 403
    assert client.post(draft_url, headers=me, json={"run_ids": [ids[4]]}).status_code == 404
    assert (
        client.post(draft_url, headers=me, params=cutoff, json={"run_ids": [ids[2]]}).status_code
        == 404
    )
    assert not prompts
    result = client.post(draft_url, headers=me, json={"run_ids": [ids[2], ids[0], ids[2]]})
    assert result.status_code == 200 and result.json()["turns"] == 2
    (prompt,) = prompts
    assert prompt.index("本期统计口径") < prompt.index("下钻区域贡献")
    assert "汇总口径答复" in prompt and "区域贡献答复" in prompt
    assert "确认内容 0" in prompt and "确认内容 2" in prompt
    assert "无关库存问题" not in prompt and "不相干答复" not in prompt and "确认内容 1" not in prompt
