from datetime import datetime, timedelta, timezone

from xiaoying_quick.infrastructure.persistence.models.chat import ChatMessageModel, ChatSessionModel
from xiaoying_quick.infrastructure.persistence.models.runs import RunEventModel, RunModel
from xiaoying_quick.modules.identity.contracts import Role

INDEX = "/api/v2/admin/history"


def test_all_turns_review_feedback_trajectory_and_roles(app, client, seed_user, auth_headers):
    seed_user("history-admin", role=Role.ADMIN)
    a = seed_user("history-one")
    b = seed_user("history-two")
    admin = auth_headers("history-admin")
    owner = auth_headers(a.username)
    when = datetime(2025, 8, 1, 1, tzinfo=timezone.utc)
    with app.state.session_factory.begin() as db:
        for key, user in [("chat-1", a), ("chat-2", b)]:
            db.add(ChatSessionModel(id=key, owner_id=user.id, title="会话 " + key))
        db.flush()
        for i, (key, user, status) in enumerate(
            [
                ("chat-1", a, "completed"),
                ("chat-1", a, "failed"),
                ("chat-2", b, "cancelled"),
                (None, b, "received"),
            ]
        ):
            db.add(
                RunModel(
                    id=f"run-{i}",
                    session_id=key,
                    owner_user_id=user.id,
                    question=f"问题 {i}",
                    status=status,
                    created_at=when + timedelta(hours=i),
                    insight_meta={"chatbot_id": "xlsx"} if user == b else {},
                )
            )
        db.flush()
        for i, role in enumerate(["user", "assistant", "user"]):
            db.add(
                ChatMessageModel(
                    id=f"msg-{i}",
                    run_id="run-0" if i < 2 else None,
                    session_id="chat-1",
                    role=role,
                    content=f"内容 {i}",
                    created_at=when + timedelta(minutes=i),
                )
            )
        db.add_all(
            [
                RunEventModel(
                    run_id="run-0",
                    cursor=i,
                    event_type="tool.result",
                    payload={"api_key": "masked-fixture", "step": i},
                    created_at=when,
                )
                for i in range(1, 1004)
            ]
        )
    first = client.get(INDEX, headers=admin, params={"limit": 2}).json()
    second = client.get(INDEX, headers=admin, params={"limit": 2, "offset": 2}).json()
    assert client.get(INDEX, headers=admin, params={"q": "内容 0"}).json()["total"] == 1
    assert first["total"] == 4
    all_rows = {r["key"]: r for r in first["items"] + second["items"]}
    assert set(all_rows) == {"r:run-0", "r:run-1", "r:run-2", "m:msg-2"}
    assert all(r["rating"] == "none" and r["verdict"] == "unreviewed" for r in all_rows.values())
    assert client.get(INDEX, headers=admin, params={"scope": "trajectory"}).json()["total"] == 4
    assert (
        client.get(INDEX, headers=admin, params={"chatbot": "xlsx", "q": b.username}).json()[
            "total"
        ]
        == 1
    )
    assert client.get(INDEX, headers=admin, params={"q": "%"}).json()["total"] == 0
    assert (
        client.get(INDEX, headers=admin, params={"since": "2025-08-02T00:00:00Z"}).json()["total"]
        == 0
    )
    assert client.post(
        "/api/v2/feedback",
        headers=owner,
        json={"run_id": "run-0", "rating": "down", "comment": "用户意见"},
    ).is_success
    url = INDEX + "/questions/r:run-0/review"
    change = {"verdict": "incorrect", "repair_status": "pending", "note": "口径", "version": 0}
    assert client.put(url, json=change, headers=owner).status_code == 403
    assert client.put(url, json=change, headers=admin).json()["version"] == 1
    assert client.put(url, json=change, headers=admin).status_code == 409
    change.update(version=1, repair_status="fixed", note="已核对口径")
    assert client.put(url, json=change, headers=admin).json()["version"] == 2
    assert client.put(url, json=change, headers=admin).status_code == 409
    filtered = client.get(INDEX, headers=admin, params={"rating": "down", "repair": "fixed"}).json()
    assert filtered["total"] == 1
    row = filtered["items"][0]
    assert (row["feedback_note"], row["note"], row["verdict"]) == (
        "用户意见",
        "已核对口径",
        "incorrect",
    )
    assert row["reviewer"] and row["reviewed_at"]
    assert (
        client.put(
            url, json={**change, "verdict": "correct", "version": 2}, headers=admin
        ).status_code
        == 422
    )
    updated = {**change, "verdict": "correct", "repair_status": "not_applicable", "version": 2}
    assert client.put(url, json=updated, headers=admin).is_success
    assert (
        client.get(INDEX, headers=admin, params={"rating": "down", "verdict": "correct"}).json()[
            "total"
        ]
        == 1
    )
    assert client.put(
        INDEX + "/questions/m:msg-2/review", json={**updated, "version": 0}, headers=admin
    ).is_success
    detail = client.get(INDEX + "/sessions/chat-1", headers=admin).json()
    assert len(detail["turns"]) == 3
    assert [m["id"] for m in detail["messages"]] == ["msg-0", "msg-1", "msg-2"]
    for path in [
        INDEX,
        INDEX + "?scope=trajectory",
        INDEX + "/sessions/chat-2",
        INDEX + "/questions/r:run-2",
    ]:
        assert client.get(path, headers=owner).status_code == 403
    trace = client.get("/api/v2/runs/run-0/trace", headers=admin).json()
    assert trace["has_more"] and trace["next_cursor"] == 1000
    tail = client.get("/api/v2/runs/run-0/events?redact=true&after=1000", headers=admin).json()
    assert [e["cursor"] for e in tail["items"]] == [1001, 1002, 1003]
    assert all(
        e["payload"]["api_key"] == "[REDACTED]" for e in [trace["events"][0], *tail["items"]]
    )
    assert client.get("/api/v2/runs/run-2/trace", headers=owner).status_code == 403
