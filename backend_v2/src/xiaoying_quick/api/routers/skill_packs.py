"""Skill pack admin CRUD and chat-facing mountable list."""

from __future__ import annotations

from collections import defaultdict
from dataclasses import replace
from datetime import timezone
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Request, status
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select

from xiaoying_quick.api.dependencies import (
    CurrentPrincipal,
    DbSession,
    RunServiceDep,
    require_roles,
)
from xiaoying_quick.application.analysis_access import check_historical_scope
from xiaoying_quick.application.skill_drafts import draft_answer_skill, draft_session_skill
from xiaoying_quick.bootstrap.container import build_model_registry
from xiaoying_quick.infrastructure.persistence.models.runs import RunEventModel, RunModel
from xiaoying_quick.infrastructure.persistence.repositories.artifacts import (
    SqlAlchemyArtifactRepository,
)
from xiaoying_quick.infrastructure.persistence.repositories.chat import SqlAlchemyChatRepository
from xiaoying_quick.infrastructure.persistence.repositories.runs import SqlAlchemyRunRepository
from xiaoying_quick.infrastructure.persistence.repositories.skill_packs import (
    SqlAlchemySkillPackRepository,
)
from xiaoying_quick.modules.chat.contracts import ChatMessage, MessageRole
from xiaoying_quick.modules.identity.contracts import AuthenticatedPrincipal, Role
from xiaoying_quick.modules.runs.contracts import RunStatus
from xiaoying_quick.modules.skill_packs import (
    SkillPackService,
    SkillPackStatus,
    SkillPackType,
)
from xiaoying_quick.modules.usage import UsageAttribution, bind_usage_attribution
from xiaoying_quick.shared.errors import Conflict, Forbidden, NotFound

from .chatbots import StoreDep

admin_router = APIRouter(prefix="/api/v2/admin/skill-packs", tags=["skill-packs-admin"])
public_router = APIRouter(prefix="/api/v2/skill-packs", tags=["skill-packs"])
AdminPrincipal = Annotated[AuthenticatedPrincipal, Depends(require_roles(Role.ADMIN))]


class StrictRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class SkillPackCreateRequest(StrictRequest):
    name: str = Field(min_length=1, max_length=160)
    chatbot_id: str | None = Field(default=None, max_length=64)
    type: Literal["data_insight"] = "data_insight"
    prompt: str = Field(min_length=1, max_length=50_000)
    blurb: str = Field(default="", max_length=2000)


class SkillPackUpdateRequest(StrictRequest):
    chatbot_id: str | None = Field(default=None, max_length=64)
    name: str | None = Field(default=None, min_length=1, max_length=160)
    prompt: str | None = Field(default=None, min_length=1, max_length=50_000)
    blurb: str | None = Field(default=None, max_length=2000)
    status: Literal["active", "disabled"] | None = None


def get_skill_pack_service(session: DbSession) -> SkillPackService:
    return SkillPackService(SqlAlchemySkillPackRepository(session))


SkillPackServiceDep = Annotated[SkillPackService, Depends(get_skill_pack_service)]


@admin_router.post("/from-run/{run_id}/draft", status_code=status.HTTP_200_OK)
async def draft_from_answer(
    run_id: str,
    request: Request,
    principal: AdminPrincipal,
    database: DbSession,
    runs: RunServiceDep,
) -> dict[str, object]:
    """Generate a reviewable draft; saving uses the existing skill pack CRUD."""
    run = runs.get_run(principal=principal, run_id=run_id)
    if run.status != RunStatus.COMPLETED:
        raise Conflict("请等待回答完成后再沉淀技能。")
    events = SqlAlchemyRunRepository(database).list_events(run_id=run_id, after=0, limit=1000)
    answer = next(
        (
            str(e.payload.get("answer") or "")
            for e in reversed(events.items)
            if e.event_type == "agent.done"
        ),
        "",
    )
    if not answer.strip():
        raise Conflict("当前回答没有可沉淀的正文。")
    method = []
    for event in events.items:
        if event.event_type != "tool.call":
            continue
        name = event.payload.get("name")
        args = event.payload.get("arguments") or {}
        if name in {"ask_lab", "update_ledger", "knowledge_read"}:
            method.append(
                {
                    "tool": name,
                    "arguments": {
                        key: str(args[key])[:1500]
                        for key in ("question", "remark", "key", "kind", "text", "path")
                        if key in args
                    },
                }
            )
    report = SqlAlchemyArtifactRepository(database).latest(run_id=run_id, kind="bi_report")
    client = build_model_registry(database, request.app).active_client()
    if client is None:
        raise Conflict("请先配置可用模型，再生成技能草稿。")
    try:
        with bind_usage_attribution(
            UsageAttribution(
                user_id=principal.user_id,
                username=principal.username,
                display_name=principal.display_name,
                run_id=run.id,
                session_id=run.session_id,
                mode=run.mode.value,
                question=run.question,
            )
        ):
            draft = await draft_answer_skill(
                client,
                question=run.question,
                answer=answer,
                method=method,
                report=report,
            )
    finally:
        await client.aclose()
    return {"draft": draft.model_dump(), "source_run_id": run.id}


@admin_router.get("", status_code=status.HTTP_200_OK)
def admin_list_packs(
    service: SkillPackServiceDep,
    principal: AdminPrincipal,
) -> dict[str, object]:
    del principal
    return {"items": [item.to_public_record() for item in service.list_packs()]}


@admin_router.post("", status_code=status.HTTP_201_CREATED)
def admin_create_pack(
    bots: StoreDep,
    body: SkillPackCreateRequest,
    service: SkillPackServiceDep,
    principal: AdminPrincipal,
) -> dict[str, object]:
    if body.chatbot_id:
        bots.require(body.chatbot_id, principal)
    record = service.create(
        chatbot_id=body.chatbot_id or None,
        name=body.name,
        pack_type=SkillPackType.DATA_INSIGHT,
        prompt=body.prompt,
        blurb=body.blurb,
        created_by=principal.user_id,
    )
    return {"item": record.to_public_record()}


@admin_router.patch("/{pack_id}", status_code=status.HTTP_200_OK)
def admin_update_pack(
    bots: StoreDep,
    pack_id: str,
    body: SkillPackUpdateRequest,
    service: SkillPackServiceDep,
    principal: AdminPrincipal,
) -> dict[str, object]:
    service.managed(pack_id)
    if body.chatbot_id:
        bots.require(body.chatbot_id, principal)
    status_value = SkillPackStatus(body.status) if body.status else None
    record = service.update(
        pack_id,
        name=body.name,
        prompt=body.prompt,
        blurb=body.blurb,
        status=status_value,
        chatbot_id=body.chatbot_id,
    )
    return {"item": record.to_public_record()}


@admin_router.delete("/{pack_id}", status_code=status.HTTP_204_NO_CONTENT)
def admin_delete_pack(
    pack_id: str,
    service: SkillPackServiceDep,
    principal: AdminPrincipal,
) -> None:
    del principal
    service.managed(pack_id)
    service.delete(pack_id)


@public_router.get("/mountable", status_code=status.HTTP_200_OK)
def list_mountable_insight_packs(
    service: SkillPackServiceDep,
    principal: CurrentPrincipal,
    bots: StoreDep,
    chatbot_id: str = "ddi",
) -> dict[str, object]:
    bots.require(chatbot_id, principal)
    return {
        "items": [
            item.to_public_record()
            for item in service.list_mountable_insight(principal.user_id, chatbot_id)
        ]
    }


@public_router.get("/mine")
def list_mine(principal: CurrentPrincipal, service: SkillPackServiceDep):
    return {"items": [item.to_public_record() for item in service.personal(principal.user_id)]}


@public_router.post("/mine", status_code=201)
def create_mine(
    body: SkillPackCreateRequest,
    principal: CurrentPrincipal,
    service: SkillPackServiceDep,
    bots: StoreDep,
):
    if body.chatbot_id:
        bots.require(body.chatbot_id, principal)
    record = service.create(
        name=body.name,
        prompt=body.prompt,
        blurb=body.blurb,
        pack_type=body.type,
        created_by=principal.user_id,
        personal=True,
        chatbot_id=body.chatbot_id or None,
    )
    return {"item": record.to_public_record()}


@public_router.patch("/mine/{pack_id}")
def update_mine(
    pack_id: str,
    body: SkillPackUpdateRequest,
    principal: CurrentPrincipal,
    service: SkillPackServiceDep,
    bots: StoreDep,
    database: DbSession,
):
    SqlAlchemySkillPackRepository(database).lock(pack_id)
    service.managed(pack_id, principal.user_id)
    if body.chatbot_id:
        bots.require(body.chatbot_id, principal)
    return {
        "item": service.update(pack_id, **body.model_dump(exclude_unset=True)).to_public_record()
    }


@public_router.delete("/mine/{pack_id}", status_code=204)
def delete_mine(pack_id: str, principal: CurrentPrincipal, service: SkillPackServiceDep):
    service.managed(pack_id, principal.user_id)
    service.delete(pack_id)


@public_router.post("/mine/{pack_id}/submit")
def submit_mine(
    pack_id: str, principal: CurrentPrincipal, service: SkillPackServiceDep, database: DbSession
):
    SqlAlchemySkillPackRepository(database).lock(pack_id)
    return {"item": service.submit(pack_id, principal.user_id).to_public_record()}


@admin_router.get("/review")
def list_submissions(principal: AdminPrincipal, service: SkillPackServiceDep):
    return {"items": [item.to_public_record() for item in service.review_queue()]}


class PublicationRequest(StrictRequest):
    revision: str = Field(min_length=1, max_length=64)


@admin_router.post("/review/{pack_id}/publish")
def publish_submission(
    pack_id: str,
    body: PublicationRequest,
    principal: AdminPrincipal,
    service: SkillPackServiceDep,
    database: DbSession,
):
    SqlAlchemySkillPackRepository(database).lock(pack_id)
    return {"item": service.publish(pack_id, principal.user_id, body.revision).to_public_record()}


class SessionDraftSelection(StrictRequest):
    run_ids: list[Annotated[str, Field(min_length=1, max_length=64)]] = Field(min_length=1)


def _session_draft_source(
    session_id: str,
    through_run_id: str | None,
    principal: AuthenticatedPrincipal,
    database: DbSession,
    bots: StoreDep,
) -> tuple[dict, list[ChatMessage]]:
    repository = SqlAlchemyChatRepository(database)
    session = repository.get_session(session_id)
    if not session or session.owner_id != principal.user_id:
        raise NotFound("会话不存在")
    bot = bots.require(repository.session_chatbot_id(session_id), principal)
    messages = repository.list_messages(session_id)
    if through_run_id:
        end = next(
            (i for i, msg in enumerate(messages)
             if msg.run_id == through_run_id and msg.role == MessageRole.ASSISTANT),
            None,
        )
        if end is None:
            raise NotFound("此对话中没有该回答")
        messages = messages[: end + 1]
    return bot, messages


def _answered_questions(messages: list[ChatMessage]) -> dict[str, ChatMessage]:
    answered = {
        msg.run_id for msg in messages if msg.role == MessageRole.ASSISTANT and msg.content.strip()
    }
    return {
        msg.run_id: msg
        for msg in messages
        if msg.run_id and msg.run_id in answered and msg.role == MessageRole.USER
    }


def _draftable_runs(database: DbSession, session_id: str, run_ids: set[str]) -> dict[str, RunModel]:
    if not run_ids:
        return {}
    rows = database.scalars(
        select(RunModel).where(
            RunModel.session_id == session_id,
            RunModel.id.in_(run_ids),
            RunModel.status.in_((RunStatus.COMPLETED.value, RunStatus.PARTIAL.value)),
        )
    )
    return {run.id: run for run in rows}


@public_router.get("/from-session/{session_id}/questions")
def session_draft_questions(
    session_id: str,
    principal: CurrentPrincipal,
    database: DbSession,
    bots: StoreDep,
    through_run_id: str | None = None,
):
    bot, messages = _session_draft_source(session_id, through_run_id, principal, database, bots)
    questions = _answered_questions(messages)
    runs = _draftable_runs(database, session_id, set(questions))
    books = bots.active_workbook_ids(bot, principal.user_id)
    items = []
    for run_id, question in questions.items():
        run = runs.get(run_id)
        if run is None:
            continue
        try:
            check_historical_scope(run, principal, bot, books)
        except Forbidden:
            continue
        created_at = question.created_at
        if created_at.tzinfo is None:
            created_at = created_at.replace(tzinfo=timezone.utc)
        items.append({"run_id": run_id, "question": question.content, "created_at": created_at})
    return {"items": items}


@public_router.post("/from-session/{session_id}/draft")
async def draft_from_session(
    session_id: str,
    request: Request,
    principal: CurrentPrincipal,
    database: DbSession,
    bots: StoreDep,
    through_run_id: str | None = None,
    body: SessionDraftSelection | None = None,
):
    bot, messages = _session_draft_source(session_id, through_run_id, principal, database, bots)
    if body is not None:
        selected = set(body.run_ids)
        messages = [msg for msg in messages if msg.run_id in selected]
        questions = _answered_questions(messages)
        if selected != questions.keys():
            raise NotFound("所选问题在此对话范围内没有可用的回答，请重新选择")
        draftable = _draftable_runs(database, session_id, selected)
        if selected != draftable.keys():
            raise Conflict("请选择已有可用回答的问题")
        runs = list(draftable.values())
        turns = len(runs)
    else:
        turns = sum(message.role == MessageRole.ASSISTANT for message in messages)
        if not turns:
            raise Conflict("至少完成一轮问答后才能提炼 Skill")
        runs_query = select(RunModel).where(RunModel.session_id == session_id)
        if through_run_id:
            included_ids = {msg.run_id for msg in messages if msg.run_id}
            runs_query = runs_query.where(RunModel.id.in_(included_ids))
        runs = database.scalars(runs_query).all()
    books = bots.active_workbook_ids(bot, principal.user_id)
    for run in runs:
        if not RunStatus(run.status).is_terminal:
            raise Conflict("请等待当前回答完成")
        check_historical_scope(run, principal, bot, books)
    # Keep the method and explicit clarifications without putting raw result grids or SQL into a Skill.
    steps = defaultdict(list)
    events = database.execute(
        select(
            RunEventModel.run_id,
            RunEventModel.event_type,
            RunEventModel.payload["name"].as_string(),
            RunEventModel.payload["arguments"]["question"].as_string(),
            RunEventModel.payload["answer"].as_string(),
            RunEventModel.payload["call_id"].as_string(),
            RunEventModel.payload["ok"].as_boolean(),
        )
        .where(
            RunEventModel.run_id.in_([run.id for run in runs]),
            RunEventModel.event_type.in_(("tool.call", "tool.result", "ask_user.answered")),
        )
        .order_by(RunEventModel.run_id, RunEventModel.cursor)
    )
    calls = {}
    for run_id, kind, name, question, answer, call_id, ok in events:
        if kind == "ask_user.answered" and answer:
            steps[run_id].append("用户确认：" + answer)
        elif kind == "tool.call" and name in {
            "ask_lab",
            "recall_lab",
            "generate_sql",
            "query_db",
            "present_chart",
            "knowledge_search",
            "knowledge_read",
        }:
            calls[run_id, call_id] = name + (" · " + question if question else "")
        elif kind == "tool.result" and ok and (run_id, call_id) in calls:
            steps[run_id].append(calls.pop((run_id, call_id)))
    messages = [
        replace(m, content=m.content + "\n已核验步骤：\n" + "\n".join(steps[m.run_id]))
        if m.role.value == "assistant" and steps.get(m.run_id)
        else m
        for m in messages
    ]
    client = build_model_registry(database, request.app).active_client()
    if client is None:
        raise Conflict("请先配置可用模型")
    try:
        with bind_usage_attribution(
            UsageAttribution(
                user_id=principal.user_id,
                username=principal.username,
                display_name=principal.display_name,
                session_id=session_id,
                question="所选问答提炼为 Skill" if body is not None else "整段对话提炼为 Skill",
            )
        ):
            draft = await draft_session_skill(client, messages)
    finally:
        await client.aclose()
    return {"draft": draft.model_dump(), "turns": turns, "chatbot_id": bot["id"]}
