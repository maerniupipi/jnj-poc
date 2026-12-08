from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

from xiaoying_quick.infrastructure.persistence.models.chat import ChatMessageModel, ChatSessionModel
from xiaoying_quick.infrastructure.persistence.models.runs import RunModel
from xiaoying_quick.infrastructure.persistence.repositories.chat import SqlAlchemyChatRepository
from xiaoying_quick.modules.identity.contracts import Role

SESSIONS = "/api/v2/chat/sessions"
SHANGHAI = ZoneInfo("Asia/Shanghai")


def test_sidebar_limits_each_period_independently_at_shanghai_midnight(app, seed_user):
    owner = seed_user("period-owner")
    other = seed_user("period-other")
    midnight = datetime(2026, 1, 1, tzinfo=SHANGHAI).astimezone(timezone.utc)
    with app.state.session_factory.begin() as db:
        for prefix, count, first in [
            ("t", 60, midnight),
            ("y", 12, midnight - timedelta(days=1)),
            ("h", 13, midnight - timedelta(days=3)),
        ]:
            for i in range(count):
                db.add(
                    ChatSessionModel(
                        id=f"{prefix}-{i:02}",
                        title="会话",
                        owner_id=owner.id,
                        updated_at=first + timedelta(minutes=i),
                    )
                )
        db.add(
            ChatSessionModel(
                id="last-yesterday",
                title="跨日",
                owner_id=owner.id,
                updated_at=midnight - timedelta(microseconds=1),
            )
        )
        db.add(
            ChatSessionModel(id="other", title="其他用户", owner_id=other.id, updated_at=midnight)
        )
        db.flush()
        repo = SqlAlchemyChatRepository(db)
        rows, refresh = repo.sidebar_sessions(owner.id, "ddi", midnight + timedelta(hours=1))
        groups = {g: [s.id for p, s in rows if p == g] for g in ("today", "yesterday", "older")}
        assert groups["today"] == [f"t-{i:02}" for i in range(59, 49, -1)]
        assert groups["yesterday"] == ["last-yesterday"] + [f"y-{i:02}" for i in range(11, 2, -1)]
        assert groups["older"] == [f"h-{i:02}" for i in range(12, 2, -1)]
        assert refresh == midnight + timedelta(days=1)
        tomorrow, _ = repo.sidebar_sessions(owner.id, "ddi", refresh)
        assert not any(p == "today" for p, _ in tomorrow)
        assert [s.id for p, s in tomorrow if p == "yesterday"] == groups["today"]


def test_favorites_are_personal_scoped_and_do_not_reorder_history(
    app, client, seed_user, auth_headers
):
    owner = seed_user("star-owner")
    admin = seed_user("star-admin", role=Role.ADMIN)
    headers, outsider = auth_headers(owner.username), auth_headers(admin.username)
    original = datetime(2025, 8, 1, 1, tzinfo=timezone.utc)
    with app.state.session_factory.begin() as db:
        for i in range(14):
            db.add(
                ChatSessionModel(
                    id=f"star-{i:02}",
                    title=f"历史会话 {i}",
                    owner_id=owner.id,
                    created_at=original,
                    updated_at=original + timedelta(minutes=i),
                )
            )
        db.flush()
        db.add(
            RunModel(
                id="different-run",
                owner_user_id=owner.id,
                session_id="star-13",
                question="其他助手",
                status="completed",
                insight_meta={"chatbot_id": "behavior"},
            )
        )
        db.add(
            ChatMessageModel(
                id="star-message", session_id="star-00", role="user", content="旧的问题"
            )
        )
    sidebar = client.get(SESSIONS + "/sidebar", headers=headers).json()
    assert len(sidebar["items"]) == 10 and all(i["period"] == "older" for i in sidebar["items"])
    assert "star-00" not in {i["id"] for i in sidebar["items"]}
    assert "star-13" not in {i["id"] for i in sidebar["items"]}
    action = SESSIONS + "/star-00/favorite"
    yes, no = {"is_favorite": True}, {"is_favorite": False}
    assert client.put(action, headers=outsider, json=yes).status_code == 404
    assert client.put(
        action, params={"chatbot_id": "behavior"}, headers=headers, json=yes
    ).status_code in {403, 404}
    assert client.put(action, headers=headers, json=yes).json() == yes
    assert client.put(SESSIONS + "/star-01/favorite", headers=headers, json=yes).is_success
    assert client.put(action, headers=headers, json=yes).json() == yes
    favorites = client.get(
        SESSIONS + "/favorites", params={"limit": 1, "offset": 1}, headers=headers
    ).json()
    assert favorites["total"] == 2
    assert favorites["items"][0]["id"] == "star-00" and favorites["items"][0]["is_favorite"]
    assert client.get(SESSIONS + "/favorites", headers=outsider).json()["total"] == 0
    assert client.get(SESSIONS + "/star-00", headers=outsider).status_code == 404
    assert client.get(SESSIONS + "/star-00", headers=headers).json()["is_favorite"] is True
    assert client.get("/api/v2/chat/questions", headers=headers).json()["items"][0]["is_favorite"]
    with app.state.session_factory() as db:
        row = db.get(ChatSessionModel, "star-00")
        assert row.updated_at.replace(tzinfo=timezone.utc) == original and row.version == 1
    assert client.put(action, headers=headers, json=no).json() == no
    assert client.put(action, headers=headers, json=no).json() == no
    assert client.get(SESSIONS + "/favorites", headers=headers).json()["total"] == 1
    assert not client.get("/api/v2/chat/questions", headers=headers).json()["items"][0][
        "is_favorite"
    ]
