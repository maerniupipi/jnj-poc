"""SQLAlchemy persistence for eval batches and per-item results."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from sqlalchemy import func, select, update
from sqlalchemy.orm import Session

from xiaoying_quick.infrastructure.persistence.models.eval_results import (
    EvalBatchModel,
    EvalResultModel,
)
from xiaoying_quick.shared.clock import SystemClock
from xiaoying_quick.shared.ids import new_id


def _preview(text: str, limit: int = 120) -> str:
    clean = (text or "").strip()
    return clean if len(clean) <= limit else f"{clean[:limit]}…"


def _utc(value: datetime) -> datetime:
    """SQLite 取回的是裸时间，写入方给的是带时区时间；相减前统一成 UTC。"""

    return value if value.tzinfo is not None else value.replace(tzinfo=timezone.utc)


class SqlAlchemyEvalResultRepository:
    def __init__(self, session: Session) -> None:
        self._session = session
        self._clock = SystemClock()

    def create_batch(
        self,
        *,
        owner_user_id: str,
        filename: str,
        chatbot_id: str = "ddi",
        concurrency: int = 1,
        failure_retry_limit: int = 0,
        principal_snapshot: dict[str, Any] | None = None,
    ) -> EvalBatchModel:
        row = EvalBatchModel(
            id=new_id("evalb"),
            owner_user_id=owner_user_id,
            filename=filename[:200],
            chatbot_id=chatbot_id[:64],
            concurrency=concurrency,
            failure_retry_limit=failure_retry_limit,
            principal_snapshot=dict(principal_snapshot) if principal_snapshot else None,
        )
        self._session.add(row)
        self._session.flush()
        return row

    def list_batches(self, owner_user_id: str, *, limit: int, offset: int) -> list[EvalBatchModel]:
        statement = (
            select(EvalBatchModel)
            .where(EvalBatchModel.owner_user_id == owner_user_id)
            .order_by(EvalBatchModel.created_at.desc())
            .limit(limit)
            .offset(offset)
        )
        return list(self._session.scalars(statement))

    def get_batch(self, batch_id: str, *, owner_user_id: str) -> EvalBatchModel | None:
        row = self._session.get(EvalBatchModel, batch_id)
        return row if row is not None and row.owner_user_id == owner_user_id else None

    def get_batch_any_owner(self, batch_id: str) -> EvalBatchModel | None:
        return self._session.get(EvalBatchModel, batch_id)

    def list_running_batch_ids(self, *, limit: int = 100) -> list[str]:
        statement = (
            select(EvalBatchModel.id)
            .where(EvalBatchModel.status == "running")
            .order_by(EvalBatchModel.updated_at)
            .limit(limit)
        )
        return list(self._session.scalars(statement))

    def update_batch_status(self, batch_id: str, *, status: str) -> EvalBatchModel | None:
        row = self._session.get(EvalBatchModel, batch_id)
        if row is None:
            return None
        now = self._clock.now()
        row.status = status
        if status == "running" and row.started_at is None:
            row.started_at = now
        if status == "stopped":
            row.finished_at = now
        row.updated_at = now
        self._session.flush()
        return row

    def add_items(self, batch_id: str, rows: list[dict[str, Any]]) -> None:
        for value in rows:
            self._session.add(
                EvalResultModel(
                    id=new_id("evali"),
                    batch_id=batch_id,
                    sheet=value["sheet"],
                    row_number=value["row_number"],
                    question=value["question"],
                    category=value.get("category", ""),
                    status="pending",
                    headers=value["headers"],
                    extra_values=value.get("extra_values", {}),
                    metadata_json=value["metadata"],
                )
            )
        self._session.flush()

    def claim_next(self, batch_id: str, *, worker_id: str) -> EvalResultModel | None:
        batch = self._session.scalar(
            select(EvalBatchModel).where(EvalBatchModel.id == batch_id).with_for_update()
        )
        if batch is None or batch.status != "running":
            return None
        running_count = self._session.scalar(
            select(func.count(EvalResultModel.id)).where(
                EvalResultModel.batch_id == batch_id,
                EvalResultModel.status == "running",
            )
        )
        if int(running_count or 0) >= batch.concurrency:
            return None
        row = self._session.scalar(
            select(EvalResultModel)
            .where(
                EvalResultModel.batch_id == batch_id,
                EvalResultModel.status == "pending",
            )
            .order_by(EvalResultModel.sheet, EvalResultModel.row_number)
            .with_for_update(skip_locked=True)
        )
        if row is None:
            self._mark_completed_if_drained(batch)
            return None
        now = self._clock.now()
        row.status = "running"
        row.claimed_by = worker_id[:128]
        row.attempt_count += 1
        row.started_at = now
        row.finished_at = None
        row.error = ""
        row.updated_at = now
        self._session.flush()
        return row

    def attach_run(self, item_id: str, *, run_id: str) -> None:
        row = self._session.get(EvalResultModel, item_id)
        if row is not None:
            row.run_id = run_id[:64]
            row.updated_at = self._clock.now()
            self._session.flush()

    def finalize_execution(
        self,
        item_id: str,
        *,
        answer: str,
        error: str,
        finished_at: datetime,
    ) -> None:
        row = self._session.get(EvalResultModel, item_id)
        if row is None or row.status != "running":
            return
        batch = self._session.get(EvalBatchModel, row.batch_id)
        row.answer = answer[:200_000]
        row.answer_preview = _preview(answer or error)
        row.finished_at = finished_at
        row.duration = (
            f"{(_utc(finished_at) - _utc(row.started_at)).total_seconds():.3f}s"
            if row.started_at is not None
            else ""
        )
        row.claimed_by = ""
        row.updated_at = finished_at
        if error and batch is not None and row.attempt_count <= batch.failure_retry_limit:
            row.status = "pending"
            row.error = ""
        else:
            row.status = "failed" if error else "done"
            row.error = error[:2_000]
        if batch is not None:
            self._mark_completed_if_drained(batch)
        self._session.flush()

    def fail_unstarted_item(self, item_id: str, *, error: str, finished_at: datetime) -> None:
        self.finalize_execution(item_id, answer="", error=error, finished_at=finished_at)

    def reset_failed(self, batch_id: str) -> int:
        result = self._session.execute(
            update(EvalResultModel)
            .where(EvalResultModel.batch_id == batch_id, EvalResultModel.status == "failed")
            .values(
                status="pending",
                error="",
                answer="",
                answer_preview="",
                run_id="",
                started_at=None,
                finished_at=None,
                claimed_by="",
                duration="",
            )
        )
        self._session.flush()
        return int(result.rowcount or 0)

    def save_execution(
        self,
        item_id: str,
        *,
        run_id: str,
        answer: str,
        error: str,
        finished_at: datetime,
    ) -> None:
        row = self._session.get(EvalResultModel, item_id)
        if row is None:
            return
        row.run_id = run_id[:64]
        row.answer = answer[:200_000]
        row.answer_preview = _preview(answer or error)
        row.error = error[:2_000]
        row.status = "done" if not error else "failed"
        row.finished_at = finished_at
        if row.started_at is not None:
            row.duration = f"{(finished_at - row.started_at).total_seconds():.3f}s"
        row.claimed_by = ""
        row.updated_at = finished_at
        self._session.flush()

    def upsert_result(self, **kwargs: Any) -> EvalResultModel:
        existing = self.get_result(
            kwargs["batch_id"], sheet=kwargs["sheet"], row_number=kwargs["row_number"]
        )
        preview = _preview(kwargs["answer"] or kwargs["error"])
        if existing is None:
            existing = EvalResultModel(id=new_id("evali"), answer_preview=preview, **kwargs)
            self._session.add(existing)
        else:
            for field, value in kwargs.items():
                setattr(existing, field, value)
            existing.answer_preview = preview
            existing.updated_at = self._clock.now()
        self._session.flush()
        return existing

    def list_summaries(self, batch_id: str) -> list[EvalResultModel]:
        statement = (
            select(EvalResultModel)
            .where(EvalResultModel.batch_id == batch_id)
            .order_by(EvalResultModel.sheet, EvalResultModel.row_number)
        )
        return list(self._session.scalars(statement).all())

    def get_item(self, item_id: str) -> EvalResultModel | None:
        return self._session.get(EvalResultModel, item_id)

    def list_running_item_ids(self, batch_id: str) -> list[str]:
        statement = select(EvalResultModel.id).where(
            EvalResultModel.batch_id == batch_id,
            EvalResultModel.status == "running",
            EvalResultModel.run_id != "",
        )
        return list(self._session.scalars(statement))

    def get_result(self, batch_id: str, *, sheet: str, row_number: int) -> EvalResultModel | None:
        return self._session.scalar(
            select(EvalResultModel).where(
                EvalResultModel.batch_id == batch_id,
                EvalResultModel.sheet == sheet,
                EvalResultModel.row_number == row_number,
            )
        )

    def _mark_completed_if_drained(self, batch: EvalBatchModel) -> None:
        active = self._session.scalar(
            select(EvalResultModel.id).where(
                EvalResultModel.batch_id == batch.id,
                EvalResultModel.status.in_(("pending", "running")),
            ).limit(1)
        )
        if active is None and batch.status == "running":
            now = self._clock.now()
            batch.status = "completed"
            batch.finished_at = now
            batch.updated_at = now
