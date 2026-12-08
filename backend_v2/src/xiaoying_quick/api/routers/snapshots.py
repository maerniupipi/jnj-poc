"""Private, immutable copies of a completed answer and the view selected when saving it."""

from fastapi import APIRouter
from sqlalchemy import select

from xiaoying_quick.api.dependencies import CurrentPrincipal, DbSession
from xiaoying_quick.api.routers.chatbots import StoreDep
from xiaoying_quick.api.routers.exports import AnswerSource
from xiaoying_quick.application.analysis_access import access_stamp, check_historical_scope
from xiaoying_quick.infrastructure.persistence.models.chat import ChatMessageModel
from xiaoying_quick.infrastructure.persistence.models.runs import RunEventModel, RunModel
from xiaoying_quick.infrastructure.persistence.models.skill_packs import AnswerSnapshotModel
from xiaoying_quick.infrastructure.persistence.repositories.artifacts import (
    SqlAlchemyArtifactRepository,
)
from xiaoying_quick.shared.errors import Conflict, Forbidden, NotFound

router = APIRouter(prefix="/api/v2/answer-snapshots", tags=["answer-snapshots"])


def _summary(row):
    return {
        "run_id": row.run_id,
        "chatbot_id": row.chatbot_id,
        "question": row.question,
        "created_at": row.created_at.isoformat(),
    }


def _authorized(database, bots, principal, run_id):
    row = database.get(AnswerSnapshotModel, run_id)
    if not row or row.owner_id != principal.user_id:
        raise NotFound("结果快照不存在")
    bot = bots.require(row.chatbot_id, principal)
    if row.access_stamp != access_stamp(
        principal, bot, bots.active_workbook_ids(bot, principal.user_id)
    ):
        raise Forbidden("权限或数据来源已变更，请重新问数")
    return row


@router.post("")
def save_snapshot(
    source: AnswerSource, principal: CurrentPrincipal, database: DbSession, bots: StoreDep
):
    run = database.scalar(
        select(RunModel)
        .where(RunModel.id == source.run_id, RunModel.owner_user_id == principal.user_id)
        .with_for_update()
    )
    if not run:
        raise NotFound("分析不存在")
    if run.status != "completed":
        raise Conflict("请在分析完成后保存")
    meta = run.insight_meta or {}
    bot = bots.require(meta.get("chatbot_id") or "ddi", principal)
    stamp = check_historical_scope(
        run, principal, bot, bots.active_workbook_ids(bot, principal.user_id)
    )
    if database.get(AnswerSnapshotModel, run.id):
        return {"item": _summary(_authorized(database, bots, principal, run.id))}
    answer = database.scalar(
        select(ChatMessageModel.content)
        .where(ChatMessageModel.run_id == run.id, ChatMessageModel.role == "assistant")
        .order_by(ChatMessageModel.created_at.desc())
        .limit(1)
    )
    charts = []
    for event in database.scalars(
        select(RunEventModel)
        .where(
            RunEventModel.run_id == run.id,
            RunEventModel.event_type.in_(("agent.done", "chart.ready")),
        )
        .order_by(RunEventModel.cursor)
    ):
        if event.event_type == "agent.done":
            answer = answer or event.payload.get("answer")
        else:
            bundle = dict(event.payload)
            view = source.views.get(str(event.cursor))
            if view and view.chart_type in {chart["type"] for chart in bundle.get("charts", [])}:
                bundle["default_type"] = view.chart_type
                bundle["saved_show_values"] = view.show_values
                bundle["saved_detail_mode"] = view.table_view == "details"
            charts.append(bundle)
    if not answer and not charts:
        raise Conflict("此回答没有可保存的结果")
    report = SqlAlchemyArtifactRepository(database).latest(run_id=run.id, kind="bi_report")
    row = AnswerSnapshotModel(
        run_id=run.id,
        owner_id=principal.user_id,
        chatbot_id=bot["id"],
        access_stamp=stamp,
        question=run.question,
        payload={
            "answer": answer or "",
            "charts": charts,
            "report": report,
            "report_state": source.report_state,
            "answered_at": run.updated_at.isoformat(),
        },
    )
    database.add(row)
    database.flush()
    return {"item": _summary(row)}


@router.get("")
def list_snapshots(
    principal: CurrentPrincipal, database: DbSession, bots: StoreDep, chatbot_id: str = "ddi"
):
    bot = bots.require(chatbot_id, principal)
    stamp = access_stamp(principal, bot, bots.active_workbook_ids(bot, principal.user_id))
    rows = database.execute(
        select(
            AnswerSnapshotModel.run_id,
            AnswerSnapshotModel.chatbot_id,
            AnswerSnapshotModel.question,
            AnswerSnapshotModel.created_at,
        )
        .where(
            AnswerSnapshotModel.owner_id == principal.user_id,
            AnswerSnapshotModel.chatbot_id == chatbot_id,
            AnswerSnapshotModel.access_stamp == stamp,
        )
        .order_by(AnswerSnapshotModel.created_at.desc())
    )
    return {"items": [_summary(row) for row in rows]}


@router.get("/{run_id}")
def read_snapshot(run_id: str, principal: CurrentPrincipal, database: DbSession, bots: StoreDep):
    row = _authorized(database, bots, principal, run_id)
    return {"item": {**_summary(row), **row.payload}}


@router.delete("/{run_id}", status_code=204)
def remove_snapshot(run_id: str, principal: CurrentPrincipal, database: DbSession):
    row = database.get(AnswerSnapshotModel, run_id)
    if not row or row.owner_id != principal.user_id:
        raise NotFound("结果快照不存在")
    database.delete(row)
