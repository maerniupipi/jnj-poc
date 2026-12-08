"""Admin-only question history, including unanswered questions and independent quality review."""

from datetime import datetime
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, Field
from sqlalchemy import and_, case, func, literal, or_, select, union_all, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import aliased

from xiaoying_quick.api.dependencies import DbSession, require_roles
from xiaoying_quick.infrastructure.persistence.base import utc_now
from xiaoying_quick.infrastructure.persistence.models.chat import ChatMessageModel as Message
from xiaoying_quick.infrastructure.persistence.models.chat import ChatSessionModel as Chat
from xiaoying_quick.infrastructure.persistence.models.feedback import AnswerFeedbackModel as Vote
from xiaoying_quick.infrastructure.persistence.models.feedback import AnswerReviewModel as Review
from xiaoying_quick.infrastructure.persistence.models.identity import IdentityUserModel as User
from xiaoying_quick.infrastructure.persistence.models.runs import RunModel as Run
from xiaoying_quick.modules.identity.contracts import AuthenticatedPrincipal, Role
from xiaoying_quick.shared.errors import Conflict, NotFound, ValidationFailed

router = APIRouter(prefix="/api/v2/admin/history", tags=["conversation review"])
Admin = Annotated[AuthenticatedPrincipal, Depends(require_roles(Role.ADMIN))]
Verdict = Literal["unreviewed", "correct", "incorrect"]
Repair = Literal["not_applicable", "pending", "in_progress", "fixed"]


class ReviewChange(BaseModel):
    verdict: Verdict
    repair_status: Repair
    note: str = Field(default="", max_length=4000)
    version: int = Field(ge=0)


def _turns(trajectory: bool):
    # A run can predate message persistence. Never use votes or completed answers as the index.
    candidate = aliased(Message)
    first_message = (
        select(candidate.id)
        .where(
            candidate.run_id == Run.id,
            candidate.session_id == Run.session_id,
            candidate.role == "user",
        )
        .order_by(candidate.created_at, candidate.id)
        .limit(1)
        .correlate(Run)
        .scalar_subquery()
    )
    runs = (
        select(
            (literal("r:") + Run.id).label("key"),
            Run.id.label("run_id"),
            Message.id.label("message_id"),
            Chat.id.label("session_id"),
            Run.owner_user_id.label("owner_id"),
            Chat.title.label("title"),
            func.coalesce(Message.content, Run.question).label("question"),
            Run.status,
            func.coalesce(Run.insight_meta["chatbot_id"].as_string(), "ddi").label("chatbot_id"),
            func.coalesce(Message.created_at, Run.created_at).label("asked_at"),
        )
        .select_from(Run)
        .join(Chat, Chat.id == Run.session_id, isouter=trajectory)
        .outerjoin(Message, Message.id == first_message)
        .where(or_(Run.parent_run_id.is_(None), Message.id.is_not(None)))
    )
    if trajectory:
        return runs.subquery()
    session_bot = (
        select(Run.insight_meta["chatbot_id"].as_string())
        .where(Run.session_id == Chat.id)
        .order_by(Run.created_at, Run.id)
        .limit(1)
        .correlate(Chat)
        .scalar_subquery()
    )
    extra_messages = (
        select(
            literal("m:") + Message.id,
            Message.run_id,
            Message.id,
            Chat.id,
            Chat.owner_id,
            Chat.title,
            Message.content,
            func.coalesce(Run.status, "no_run"),
            func.coalesce(Run.insight_meta["chatbot_id"].as_string(), session_bot, "ddi"),
            Message.created_at,
        )
        .select_from(Message)
        .join(Chat, Chat.id == Message.session_id)
        .outerjoin(Run, Run.id == Message.run_id)
        .where(Message.role == "user", or_(Run.id.is_(None), Message.id != first_message))
    )
    return union_all(runs, extra_messages).subquery()


def _catalog(trajectory: bool = False):
    turn = _turns(trajectory)
    return (
        select(
            turn,
            User.username,
            User.display_name,
            func.coalesce(Vote.rating, "none").label("rating"),
            Vote.comment.label("feedback_note"),
            func.coalesce(Review.verdict, "unreviewed").label("verdict"),
            func.coalesce(Review.repair_status, "not_applicable").label("repair_status"),
            func.coalesce(Review.note, "").label("note"),
            Review.reviewer,
            Review.updated_at.label("reviewed_at"),
            func.coalesce(Review.version, 0).label("version"),
        )
        .join(User, User.id == turn.c.owner_id)
        .outerjoin(Vote, and_(Vote.run_id == turn.c.run_id, Vote.user_id == turn.c.owner_id))
        .outerjoin(Review, Review.question_key == turn.c.key)
        .subquery()
    )


@router.get("")
def list_history(
    session: DbSession,
    admin: Admin,
    scope: Literal["history", "trajectory"] = "history",
    q: str = Query(default="", max_length=250),
    chatbot: str = Query(default="", max_length=64),
    rating: Literal["none", "up", "down"] | None = None,
    verdict: Verdict | None = None,
    repair: Repair | None = None,
    status: str = Query(default="", max_length=32),
    since: datetime | None = None,
    until: datetime | None = None,
    offset: int = Query(default=0, ge=0),
    limit: int = Query(default=25, ge=1, le=100),
) -> dict:
    items = _catalog(scope == "trajectory")
    c = items.c
    stmt = select(items)
    term = q.strip()
    if term:
        stmt = stmt.where(
            or_(
                *(
                    column.icontains(term, autoescape=True)
                    for column in (
                        c.question,
                        c.title,
                        c.username,
                        c.display_name,
                        c.run_id,
                        c.session_id,
                    )
                )
            )
        )
    for column, value in (
        (c.chatbot_id, chatbot),
        (c.rating, rating),
        (c.verdict, verdict),
        (c.repair_status, repair),
        (c.status, status),
    ):
        if value:
            stmt = stmt.where(column == value)
    if since:
        stmt = stmt.where(c.asked_at >= since)
    if until:
        stmt = stmt.where(c.asked_at < until)
    total = session.scalar(select(func.count()).select_from(stmt.subquery()))
    rows = session.execute(
        stmt.order_by(c.asked_at.desc(), c.key.desc()).offset(offset).limit(limit)
    )
    return {"items": [dict(row) for row in rows.mappings()], "total": total}


@router.get("/sessions/{session_id}")
def conversation(session_id: str, session: DbSession, admin: Admin) -> dict:
    chat = session.get(Chat, session_id)
    if chat is None:
        raise NotFound("会话不存在")
    items = _catalog()
    turns = [
        dict(row)
        for row in session.execute(
            select(items)
            .where(items.c.session_id == session_id)
            .order_by(items.c.asked_at, items.c.key)
        ).mappings()
    ]
    messages = [
        dict(row)
        for row in session.execute(
            select(Message.id, Message.run_id, Message.role, Message.content, Message.created_at)
            .where(Message.session_id == session_id)
            .order_by(Message.created_at, case((Message.role == "user", 0), else_=1), Message.id)
        ).mappings()
    ]
    return {"id": chat.id, "title": chat.title, "turns": turns, "messages": messages}


@router.get("/questions/{question_key}")
def question(question_key: str, session: DbSession, admin: Admin) -> dict:
    items = _catalog(trajectory=question_key.startswith("r:"))
    row = session.execute(select(items).where(items.c.key == question_key)).mappings().one_or_none()
    if row is None:
        raise NotFound("问题不存在")
    return dict(row)


@router.put("/questions/{question_key}/review")
def save_review(question_key: str, body: ReviewChange, session: DbSession, admin: Admin) -> dict:
    if (body.verdict == "incorrect") == (body.repair_status == "not_applicable"):
        raise ValidationFailed("只有判定为错误的回答可以设置修复进度")
    kind, _, ident = question_key.partition(":")
    turns = _turns(trajectory=kind == "r")
    if not session.scalar(select(turns.c.key).where(turns.c.key == question_key)):
        raise NotFound("问题不存在")
    values = dict(
        verdict=body.verdict,
        repair_status=body.repair_status,
        note=body.note.strip(),
        reviewer=admin.display_name or admin.username,
        updated_at=utc_now(),
        version=body.version + 1,
    )
    changed = "该复核已由其他人更新，请重新加载后再保存"
    if body.version:
        result = session.execute(
            update(Review)
            .where(Review.question_key == question_key, Review.version == body.version)
            .values(**values)
        )
        if result.rowcount != 1:
            raise Conflict(changed)
    else:
        session.add(
            Review(
                question_key=question_key,
                run_id=ident if kind == "r" else None,
                message_id=ident if kind == "m" else None,
                **values,
            )
        )
        try:
            session.flush()
        except IntegrityError as exc:
            raise Conflict(changed) from exc
    return {
        "verdict": values["verdict"],
        "repair_status": values["repair_status"],
        "note": values["note"],
        "reviewer": values["reviewer"],
        "reviewed_at": values["updated_at"],
        "version": values["version"],
    }
