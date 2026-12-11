from xiaoying_quick.infrastructure.persistence.models.chat import (
    ChatMessageModel,
    ChatSessionModel,
    ClarificationCaseModel,
    SessionDomainPatchModel,
)
from xiaoying_quick.infrastructure.persistence.models.runs import RunModel

SESSIONS = "/api/v2/chat/sessions"


def _seed_session(app, owner_id, session_id="del-00"):
    with app.state.session_factory.begin() as db:
        db.add(ChatSessionModel(id=session_id, title="待删除会话", owner_id=owner_id))
        db.add(
            RunModel(
                id=f"{session_id}-run",
                owner_user_id=owner_id,
                session_id=session_id,
                question="问题",
                status="completed",
                insight_meta={"chatbot_id": "ddi"},
            )
        )
        db.add(
            ChatMessageModel(id=f"{session_id}-msg", session_id=session_id, role="user", content="问题")
        )
        db.add(
            ClarificationCaseModel(
                id=f"{session_id}-clar",
                run_id=f"{session_id}-run",
                session_id=session_id,
                frame_id="f",
                topic_id="t",
                revision=1,
                status="answered",
                payload={},
            )
        )
        db.add(
            SessionDomainPatchModel(
                id=f"{session_id}-patch",
                session_id=session_id,
                clarification_id=f"{session_id}-clar",
                run_id=f"{session_id}-run",
                frame_id="f",
                topic_id="t",
                selected_domains=["actual"],
                payload={},
                active=True,
            )
        )


def test_delete_session_removes_children_keeps_runs_and_is_owner_scoped(app, client, seed_user, auth_headers):
    owner = seed_user("del-owner")
    outsider = seed_user("del-outsider")
    headers, outsider_headers = auth_headers(owner.username), auth_headers(outsider.username)
    _seed_session(app, owner.id)

    assert client.delete(SESSIONS + "/del-00", headers=outsider_headers).status_code == 404
    assert client.delete(SESSIONS + "/del-00", params={"chatbot_id": "behavior"}, headers=headers).status_code in {403, 404}
    assert client.delete(SESSIONS + "/missing", headers=headers).status_code == 404

    assert client.delete(SESSIONS + "/del-00", headers=headers).status_code == 204
    assert client.delete(SESSIONS + "/del-00", headers=headers).status_code == 404

    sidebar = client.get(SESSIONS + "/sidebar", headers=headers).json()
    assert "del-00" not in {i["id"] for i in sidebar["items"]}
    with app.state.session_factory() as db:
        assert db.get(ChatSessionModel, "del-00") is None
        assert db.get(ChatMessageModel, "del-00-msg") is None
        assert db.get(ClarificationCaseModel, "del-00-clar") is None
        assert db.get(SessionDomainPatchModel, "del-00-patch") is None
        # runs 作为审计保留，不随会话删除
        assert db.get(RunModel, "del-00-run") is not None