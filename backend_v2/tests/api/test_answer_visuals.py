"""Deferred chat results use the saved answer, verified data and current access scope."""

import pytest
from sqlalchemy import delete
from test_workspace import case as workspace_case

from xiaoying_quick.application.charts.analysis import build_analysis_bundle
from xiaoying_quick.application.charts.answer_results import _with_answer_choices
from xiaoying_quick.infrastructure.persistence.models.chat import ChatMessageModel, ChatSessionModel
from xiaoying_quick.infrastructure.persistence.models.runs import RunEventModel
from xiaoying_quick.infrastructure.persistence.repositories.artifacts import (
    SqlAlchemyArtifactRepository,
)

case = workspace_case


def test_rate_views_preserve_percentages_and_count_groups_for_pie():
    bundle = build_analysis_bundle(
        {
            "columns": ["品牌", "金额达成率"],
            "rows": [["甲", 1.32], ["乙", 0.7], ["丙", None]],
        }
    )
    original_types = [v["type"] for v in bundle["charts"]]
    views = {v["type"]: v for v in _with_answer_choices(bundle)["charts"]}
    assert {"grouped_bar", "line", "pie_groups", "area", "scatter"} <= views.keys()
    assert views["scatter"]["option"]["series"][0]["data"] == [132, 70, None]
    assert views["pie_groups"]["data"]["rows"] == [["已达标", 1], ["未达标", 1], ["无数据", 1]]
    assert [v["type"] for v in bundle["charts"]] == original_types
    assert "waterfall" not in views


@pytest.mark.parametrize("truncated", [False, True])
def test_contributions_are_based_on_complete_amounts(truncated):
    bundle = build_analysis_bundle(
        {
            "columns": ["县区", "销售金额"],
            "rows": [["甲", 20], ["乙", 30]],
            "truncated": truncated,
        }
    )
    views = {v["type"]: v for v in _with_answer_choices(bundle)["charts"]}
    if truncated:
        assert not {"pie", "pie_groups", "waterfall"}.intersection(views)
    else:
        assert {"grouped_bar", "line", "pie", "waterfall", "scatter", "area"} <= views.keys()
        assert views["waterfall"]["option"]["series"][0]["data"][-1] == [0, 50, 0, 50]


def test_post_answer_projection_and_export_share_the_query_and_selection(client, case, app):
    run_id = case["run_id"]
    url = f"/api/v2/runs/{run_id}/answer-visuals"
    owner = case["headers"]["owner"]
    assert client.get(url, headers=owner).json() == {"items": []}
    assert client.get(url, headers=case["headers"]["outside"]).status_code == 403
    with app.state.session_factory() as db:
        from xiaoying_quick.infrastructure.persistence.models.artifacts import RunArtifactModel

        db.execute(delete(RunArtifactModel).where(RunArtifactModel.run_id == run_id))
        db.execute(
            delete(RunEventModel).where(
                RunEventModel.run_id == run_id, RunEventModel.event_type == "chart.ready"
            )
        )
        db.add(
            ChatSessionModel(id="compact-session", owner_id=case["users"]["owner"].id, title="销售")
        )
        db.flush()
        db.add(
            ChatMessageModel(
                id="compact-answer",
                session_id="compact-session",
                run_id=run_id,
                role="assistant",
                content="销售分析已完成。",
            )
        )
        repo = SqlAlchemyArtifactRepository(db)
        ref = repo.append(
            run_id=run_id,
            kind="tool_result",
            atom_id="verified",
            payload={
                "name": "query_db",
                "ok": True,
                "payload": {"columns": ["区域", "销售金额"], "rows": [["华南", 20], ["华北", 30]]},
            },
        )
        repo.append(
            run_id=run_id,
            kind="tool_result",
            atom_id="rejected",
            payload={
                "name": "query_db",
                "ok": True,
                "payload": {
                    "sql_review": {"ok": False},
                    "columns": ["区域", "销售金额"],
                    "rows": [["无效", 999]] * 3,
                },
            },
        )
        db.commit()
    response = client.get(url, headers=owner)
    assert response.status_code == 200, response.text
    (result,) = response.json()["items"]
    assert result["query_ref"] == ref and result["data"]["rows"] == [["华南", 20], ["华北", 30]]
    export = client.post(
        "/api/v2/exports/prepare",
        headers=owner,
        json={
            "source": {
                "kind": "answer",
                "run_id": run_id,
                "views": {ref: {"chart_type": "waterfall"}},
            }
        },
    )
    assert export.status_code == 200, export.text
    (chart,) = export.json()["charts"]
    assert chart["option"]["series"][0]["type"] == "candlestick"
