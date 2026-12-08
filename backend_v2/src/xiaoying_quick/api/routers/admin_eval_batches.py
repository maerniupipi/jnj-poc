"""Administrator-only server-side evaluation batches."""

from __future__ import annotations

import json
from datetime import datetime
from typing import Annotated, Any
from urllib.parse import quote

from fastapi import APIRouter, Depends, File, Query, Request, UploadFile, status
from fastapi.responses import Response
from pydantic import BaseModel, ConfigDict, Field, ValidationError

from xiaoying_quick.api.audit_logging import record_event
from xiaoying_quick.api.dependencies import CurrentPrincipal, DbSession, require_roles
from xiaoying_quick.api.routers.chatbots import get_chatbot_store
from xiaoying_quick.infrastructure.eval_xlsx import (
    MAX_WORKBOOK_BYTES,
    dump_xlsx,
    parse_xlsx,
    workbook_from_payload,
)
from xiaoying_quick.infrastructure.persistence.repositories.eval_results import (
    SqlAlchemyEvalResultRepository,
)
from xiaoying_quick.modules.identity.contracts import Role
from xiaoying_quick.modules.identity.principal_snapshot import principal_to_snapshot
from xiaoying_quick.shared.errors import Conflict, NotFound, ValidationFailed

router = APIRouter(prefix="/api/v2/admin/eval-batches", tags=["admin-eval"])
AdminPrincipal = Annotated[CurrentPrincipal, Depends(require_roles(Role.ADMIN))]
MAX_CONCURRENCY = 8
MAX_FAILURE_RETRY_LIMIT = 3


class BatchOptions(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    chatbot_id: str = Field(min_length=1, max_length=64)
    concurrency: int = Field(default=1, ge=1, le=MAX_CONCURRENCY)
    failure_retry_limit: int = Field(default=0, ge=0, le=MAX_FAILURE_RETRY_LIMIT)


def _audit(
    request: Request,
    principal: CurrentPrincipal,
    action: str,
    batch_id: str,
    **metadata: Any,
) -> None:
    record_event(
        request.app.state.session_factory,
        actor_id=principal.user_id,
        action=action,
        resource_id=batch_id,
        metadata=metadata,
    )


def _wake(request: Request) -> None:
    wake = getattr(getattr(request.app.state, "admin_eval_runtime", None), "wake", None)
    if callable(wake):
        wake()


@router.post("/import", status_code=status.HTTP_201_CREATED)
async def import_batch(
    request: Request,
    database: DbSession,
    admin: AdminPrincipal,
    options: Annotated[str, Query()],
    file: Annotated[UploadFile, File()],
) -> dict[str, Any]:
    try:
        parsed = BatchOptions.model_validate_json(options)
    except (ValidationError, ValueError) as exc:
        raise ValidationFailed("跑批参数无效") from exc
    filename = (file.filename or "评测.xlsx").strip()
    if not filename.lower().endswith(".xlsx"):
        raise ValidationFailed("请上传 .xlsx 工作簿")
    content = await file.read(MAX_WORKBOOK_BYTES + 1)
    if not content or len(content) > MAX_WORKBOOK_BYTES:
        raise ValidationFailed("工作簿为空或超过 12MB 上限")
    try:
        workbook = parse_xlsx(content, filename=filename)
    except ValueError as exc:
        raise ValidationFailed(str(exc)) from exc
    get_chatbot_store(request).require(parsed.chatbot_id, admin)
    items: list[dict[str, Any]] = []
    for sheet in workbook.sheets:
        if "问题" not in sheet.headers or "metadata" not in sheet.headers:
            raise ValidationFailed(f"工作表「{sheet.name}」必须包含「问题」和「metadata」列")
        for row in sheet.rows:
            question = row.values.get("问题", "").strip()
            if not question:
                continue
            raw_metadata = row.values.get("metadata", "").strip()
            try:
                metadata = json.loads(raw_metadata)
            except json.JSONDecodeError as exc:
                raise ValidationFailed(
                    f"工作表「{sheet.name}」第 {row.row_number} 行 metadata 必须是 JSON object"
                ) from exc
            if not isinstance(metadata, dict) or not metadata:
                raise ValidationFailed(
                    f"工作表「{sheet.name}」第 {row.row_number} 行 metadata 必须是非空 JSON object"
                )
            items.append(
                {
                    "sheet": sheet.name,
                    "row_number": row.row_number,
                    "question": question[:10_000],
                    "category": row.values.get("问题分类", "")[:200],
                    "headers": list(sheet.headers),
                    "extra_values": dict(row.values),
                    "metadata": metadata,
                }
            )
    if not items:
        raise ValidationFailed("工作簿没有可执行的问题")
    repo = SqlAlchemyEvalResultRepository(database)
    batch = repo.create_batch(
        owner_user_id=admin.user_id,
        filename=filename[:200],
        chatbot_id=parsed.chatbot_id,
        concurrency=parsed.concurrency,
        failure_retry_limit=parsed.failure_retry_limit,
        principal_snapshot=principal_to_snapshot(admin),
    )
    repo.add_items(batch.id, items)
    _audit(
        request,
        admin,
        "admin.eval_batch.import",
        batch.id,
        item_count=len(items),
        chatbot_id=batch.chatbot_id,
    )
    return _batch(batch, item_count=len(items))


@router.get("")
def list_batches(
    database: DbSession,
    admin: AdminPrincipal,
    limit: Annotated[int, Query(ge=1, le=100)] = 20,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> dict[str, Any]:
    repo = SqlAlchemyEvalResultRepository(database)
    batches = repo.list_batches(admin.user_id, limit=limit, offset=offset)
    return {"items": [_batch(row, len(repo.list_summaries(row.id))) for row in batches]}


@router.get("/{batch_id}")
def get_batch(batch_id: str, database: DbSession, admin: AdminPrincipal) -> dict[str, Any]:
    repo = SqlAlchemyEvalResultRepository(database)
    batch = _owned(repo, batch_id, admin)
    return _batch(batch, len(repo.list_summaries(batch.id)))


@router.get("/{batch_id}/items")
def list_items(batch_id: str, database: DbSession, admin: AdminPrincipal) -> dict[str, Any]:
    repo = SqlAlchemyEvalResultRepository(database)
    batch = _owned(repo, batch_id, admin)
    items = repo.list_summaries(batch.id)
    return {"batch": _batch(batch, len(items)), "items": [_item(row) for row in items]}


@router.post("/{batch_id}/start")
def start(
    batch_id: str,
    request: Request,
    database: DbSession,
    admin: AdminPrincipal,
) -> dict[str, Any]:
    repo = SqlAlchemyEvalResultRepository(database)
    batch = _owned(repo, batch_id, admin)
    if batch.status not in {"draft", "paused", "stopped", "completed"}:
        raise Conflict("批次当前不能启动")
    repo.update_batch_status(batch.id, status="running")
    _audit(request, admin, "admin.eval_batch.start", batch.id)
    _wake(request)
    return _batch(batch, len(repo.list_summaries(batch.id)))


@router.post("/{batch_id}/pause")
def pause(
    batch_id: str,
    request: Request,
    database: DbSession,
    admin: AdminPrincipal,
) -> dict[str, Any]:
    repo = SqlAlchemyEvalResultRepository(database)
    batch = _owned(repo, batch_id, admin)
    if batch.status != "running":
        raise Conflict("仅运行中的批次可以暂停")
    repo.update_batch_status(batch.id, status="paused")
    _audit(request, admin, "admin.eval_batch.pause", batch.id)
    return _batch(batch, len(repo.list_summaries(batch.id)))


@router.post("/{batch_id}/resume")
def resume(
    batch_id: str,
    request: Request,
    database: DbSession,
    admin: AdminPrincipal,
) -> dict[str, Any]:
    repo = SqlAlchemyEvalResultRepository(database)
    batch = _owned(repo, batch_id, admin)
    if batch.status != "paused":
        raise Conflict("仅暂停的批次可以继续")
    repo.update_batch_status(batch.id, status="running")
    _audit(request, admin, "admin.eval_batch.resume", batch.id)
    _wake(request)
    return _batch(batch, len(repo.list_summaries(batch.id)))


@router.post("/{batch_id}/stop")
def stop(
    batch_id: str,
    request: Request,
    database: DbSession,
    admin: AdminPrincipal,
) -> dict[str, Any]:
    repo = SqlAlchemyEvalResultRepository(database)
    batch = _owned(repo, batch_id, admin)
    if batch.status not in {"running", "paused"}:
        raise Conflict("批次当前不能停止")
    repo.update_batch_status(batch.id, status="stopped")
    _audit(request, admin, "admin.eval_batch.stop", batch.id)
    return _batch(batch, len(repo.list_summaries(batch.id)))


@router.post("/{batch_id}/rerun-failed")
def rerun_failed(
    batch_id: str,
    request: Request,
    database: DbSession,
    admin: AdminPrincipal,
) -> dict[str, Any]:
    repo = SqlAlchemyEvalResultRepository(database)
    batch = _owned(repo, batch_id, admin)
    reset = repo.reset_failed(batch.id)
    if not reset:
        raise ValidationFailed("批次没有失败题目")
    repo.update_batch_status(batch.id, status="running")
    _audit(request, admin, "admin.eval_batch.rerun_failed", batch.id, item_count=reset)
    _wake(request)
    return {**_batch(batch, len(repo.list_summaries(batch.id))), "rerun_count": reset}


@router.get("/{batch_id}/export")
def export_batch(batch_id: str, database: DbSession, admin: AdminPrincipal) -> Response:
    repo = SqlAlchemyEvalResultRepository(database)
    batch = _owned(repo, batch_id, admin)
    rows = repo.list_summaries(batch.id)
    headers = [
        "问题",
        "metadata",
        "状态",
        "回答",
        "开始时间",
        "结束时间",
        "耗时",
        "尝试次数",
        "失败原因",
        "run id",
        "trace 标识",
    ]
    payload = {
        "filename": batch.filename,
        "sheets": [
            {
                "name": "完整结果",
                "headers": headers,
                "rows": [
                    {
                        "row": index + 2,
                        "values": {
                            "问题": row.question,
                            "metadata": json.dumps(row.metadata_json, ensure_ascii=False),
                            "状态": row.status,
                            "回答": row.answer,
                            "开始时间": _time(row.started_at),
                            "结束时间": _time(row.finished_at),
                            "耗时": row.duration,
                            "尝试次数": str(row.attempt_count),
                            "失败原因": row.error,
                            "run id": row.run_id,
                            "trace 标识": row.run_id,
                        },
                    }
                    for index, row in enumerate(rows)
                ],
            }
        ],
    }
    return Response(
        content=dump_xlsx(workbook_from_payload(payload)),
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": f"attachment; filename*=UTF-8''{quote(batch.filename)}"},
    )


def _owned(
    repo: SqlAlchemyEvalResultRepository,
    batch_id: str,
    principal: CurrentPrincipal,
) -> Any:
    batch = repo.get_batch(batch_id, owner_user_id=principal.user_id)
    if batch is None:
        raise NotFound("评测批次不存在")
    return batch


def _batch(batch: Any, item_count: int) -> dict[str, Any]:
    return {
        "id": batch.id,
        "filename": batch.filename,
        "chatbot_id": batch.chatbot_id,
        "status": batch.status,
        "concurrency": batch.concurrency,
        "failure_retry_limit": batch.failure_retry_limit,
        "item_count": item_count,
        "created_at": _time(batch.created_at),
        "started_at": _time(batch.started_at),
        "finished_at": _time(batch.finished_at),
    }


def _item(row: Any) -> dict[str, Any]:
    return {
        "sheet": row.sheet,
        "row": row.row_number,
        "question": row.question,
        "metadata": row.metadata_json,
        "status": row.status,
        "answer": row.answer,
        "run_id": row.run_id,
        "trace_id": row.run_id,
        "error": row.error,
        "attempt_count": row.attempt_count,
        "started_at": _time(row.started_at),
        "finished_at": _time(row.finished_at),
        "duration": row.duration,
    }


def _time(value: datetime | None) -> str:
    return value.isoformat() if value else ""
