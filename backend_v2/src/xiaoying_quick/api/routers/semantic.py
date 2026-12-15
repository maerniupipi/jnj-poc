"""语义层管理 API：草稿、校验、发布、回滚、试算。权限同知识库（管理员 / 知识审核员）。"""

from __future__ import annotations

from typing import Annotated, Any, Literal

import sqlglot
from fastapi import APIRouter, BackgroundTasks, Depends, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.orm import Session

from xiaoying_quick.api.dependencies import DbSession, require_roles
from xiaoying_quick.bootstrap.container import build_semantic_executor
from xiaoying_quick.infrastructure.persistence.repositories.semantic import (
    SqlAlchemySemanticLayerRepository,
)
from xiaoying_quick.infrastructure.search.semantic_index import index_semantic_revision
from xiaoying_quick.modules.identity.contracts import AuthenticatedPrincipal, Role
from xiaoying_quick.modules.semantic import (
    SemanticCompileError,
    SemanticQueryError,
    TimeSpecError,
    compile_query,
    formula_text,
    parse_layer,
    resolve_query,
    supported_dimensions,
)
from xiaoying_quick.modules.semantic.service import (
    SemanticLayerService,
    SemanticRevision,
    SemanticValidationFailed,
)
from xiaoying_quick.shared.errors import NotFound, ValidationFailed
from xiaoying_quick.shared.ids import new_id

router = APIRouter(prefix="/api/v2/semantic", tags=["semantic"])
EditorPrincipal = Annotated[
    AuthenticatedPrincipal,
    Depends(require_roles(Role.ADMIN, Role.KNOWLEDGE_REVIEWER)),
]
_PREVIEW_ROWS = 200


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class DraftRequest(_Strict):
    content: dict[str, Any]
    note: str = Field(default="", max_length=500)


class ValidateRequest(_Strict):
    source: Literal["draft", "published", "inline"] = "draft"
    content: dict[str, Any] | None = None
    # 编辑时的实时检查只编译不探测，免得每停顿一次就对业务库发几百条 LIMIT 0
    probe: bool = True


class PreviewRequest(_Strict):
    source: Literal["draft", "published", "inline"] = "draft"
    content: dict[str, Any] | None = None
    query: dict[str, Any]
    execute: bool = True


def semantic_service(database: Session) -> SemanticLayerService:
    return SemanticLayerService(SqlAlchemySemanticLayerRepository(database), lambda: new_id("sem"))


def _detail(revision: SemanticRevision | None) -> dict[str, Any] | None:
    if revision is None:
        return None
    return {**revision.summary(), "content": revision.content}


def _content(service: SemanticLayerService, source: str, inline: dict[str, Any] | None):
    if source == "inline":
        if inline is None:
            raise ValidationFailed("source=inline 时须提供 content")
        return inline
    revision = service.draft() if source == "draft" else service.published()
    if revision is None:
        # 没有草稿时退回已发布版本，方便界面直接试算
        revision = service.published() if source == "draft" else None
    if revision is None:
        raise NotFound("没有可用的语义层版本")
    return revision.content


def _validation_error(exc: SemanticValidationFailed) -> JSONResponse:
    return JSONResponse(
        status_code=422,
        content={"error": {"code": exc.code, "message": exc.message}, "report": exc.report.as_dict()},
    )


def _probe(request: Request, database: Session):
    executor = build_semantic_executor(request.app, database)
    if executor is None:
        return None, None

    def probe(sql: str) -> None:
        executor.execute(sql, 1)

    return probe, executor.dialect


@router.get("/layer")
def get_layer(database: DbSession, _principal: EditorPrincipal) -> dict[str, Any]:
    service = semantic_service(database)
    published = service.published()
    derived: dict[str, Any] = {}
    if published is not None:
        layer, _ = parse_layer(published.content)
        if layer is not None:
            # 界面展示用：每个指标的可拆维度和人能读的公式，免得前端重写一遍编译规则
            derived = {
                metric.id: {
                    "dimensions": list(supported_dimensions(layer, metric.id)),
                    "formula": formula_text(layer, metric),
                }
                for metric in layer.metrics
            }
    return {"published": _detail(published), "draft": _detail(service.draft()), "derived": derived}


@router.get("/revisions")
def list_revisions(database: DbSession, _principal: EditorPrincipal) -> dict[str, Any]:
    return {"items": [r.summary() for r in semantic_service(database).history()]}


@router.get("/revisions/{version}")
def get_revision(version: int, database: DbSession, _principal: EditorPrincipal) -> dict[str, Any]:
    return {"item": _detail(semantic_service(database).revision(version))}


@router.put("/draft")
def save_draft(body: DraftRequest, database: DbSession, principal: EditorPrincipal):
    try:
        revision = semantic_service(database).save_draft(
            body.content, note=body.note, actor=principal.user_id
        )
    except SemanticValidationFailed as exc:
        return _validation_error(exc)
    return {"item": _detail(revision)}


@router.delete("/draft")
def discard_draft(database: DbSession, _principal: EditorPrincipal) -> dict[str, Any]:
    semantic_service(database).discard_draft()
    return {"ok": True}


@router.post("/validate")
def validate(
    body: ValidateRequest, request: Request, database: DbSession, _principal: EditorPrincipal
) -> dict[str, Any]:
    service = semantic_service(database)
    probe, dialect = _probe(request, database)
    if not body.probe:
        probe = None
    report = service.validate(_content(service, body.source, body.content), probe=probe, dialect=dialect)
    return {"report": report.as_dict()}


def _index_in_background(
    background: BackgroundTasks, request: Request, revision: SemanticRevision
) -> None:
    """向量索引约二十秒，放到响应之后做；没配向量模型时什么都不做。"""

    background.add_task(
        index_semantic_revision,
        request.app.state.session_factory,
        request.app.state.settings,
        revision.version,
        dict(revision.content),
    )


@router.post("/publish")
def publish(
    request: Request, background: BackgroundTasks, database: DbSession, principal: EditorPrincipal
):
    probe, dialect = _probe(request, database)
    try:
        revision = semantic_service(database).publish(
            probe=probe, dialect=dialect, actor=principal.user_id
        )
    except SemanticValidationFailed as exc:
        return _validation_error(exc)
    _index_in_background(background, request, revision)
    return {"item": _detail(revision)}


@router.post("/revisions/{version}/rollback")
def rollback(
    version: int,
    request: Request,
    background: BackgroundTasks,
    database: DbSession,
    principal: EditorPrincipal,
):
    probe, dialect = _probe(request, database)
    try:
        revision = semantic_service(database).rollback(
            version, probe=probe, dialect=dialect, actor=principal.user_id
        )
    except SemanticValidationFailed as exc:
        return _validation_error(exc)
    _index_in_background(background, request, revision)
    return {"item": _detail(revision)}


@router.post("/preview")
def preview(
    body: PreviewRequest, request: Request, database: DbSession, _principal: EditorPrincipal
) -> dict[str, Any]:
    service = semantic_service(database)
    layer, errors = parse_layer(_content(service, body.source, body.content))
    if layer is None:
        return {"error": {"kind": "invalid", "message": "；".join(errors), "candidates": []}}
    executor = build_semantic_executor(request.app, database)
    dialect = executor.dialect if executor is not None else layer.dialect
    try:
        resolved = resolve_query(layer, body.query)
        compiled = compile_query(layer, resolved, dialect=dialect)
    except SemanticQueryError as exc:
        return {"error": exc.as_payload()}
    except (SemanticCompileError, TimeSpecError) as exc:
        kind = "time" if isinstance(exc, TimeSpecError) else "definition"
        return {"error": {"kind": kind, "message": str(exc), "candidates": []}}
    result: dict[str, Any] = {
        "query": resolved.as_dict(),
        "sql": compiled.sql,
        "sql_pretty": _pretty_sql(compiled.sql, compiled.dialect),
        "dialect": compiled.dialect,
        "columns": list(compiled.columns),
        "labels": dict(compiled.labels),
        "units": dict(compiled.units),
        "time_ranges": dict(compiled.time_ranges),
        "rows": [],
        "executed": False,
        "error": None,
    }
    if not body.execute:
        return result
    if executor is None:
        result["error"] = {
            "kind": "no_executor",
            "message": "未配置直连数据源：请先在「数据源」配置业务库的只读连接，才能试算出数据",
            "candidates": [],
        }
        return result
    try:
        columns, rows, truncated, duration_ms = executor.execute(compiled.sql, _PREVIEW_ROWS)
    except Exception as exc:  # noqa: BLE001 — 数据库错误原样给管理员看
        result["error"] = {"kind": "execution", "message": str(exc)[:800], "candidates": []}
        return result
    result.update(
        columns=list(columns),
        rows=[[_cell(v) for v in row] for row in rows],
        truncated=truncated,
        duration_ms=duration_ms,
        executed=True,
        source=executor.label,
    )
    return result


def _pretty_sql(sql: str, dialect: str) -> str:
    """给界面看的换行缩进版；格式化失败就原样返回，执行用的始终是 sql 字段。"""

    try:
        return sqlglot.transpile(sql, read=dialect, write=dialect, pretty=True)[0]
    except Exception:  # noqa: BLE001 — 只影响展示
        return sql


def _cell(value: Any) -> Any:
    if value is None or isinstance(value, (int, float, str, bool)):
        return value
    return str(value)
