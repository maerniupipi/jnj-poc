"""语义层版本快照的 SQLAlchemy 仓库。"""

from __future__ import annotations

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from xiaoying_quick.modules.semantic.service import SemanticRevision

from ..models.semantic import SemanticLayerRevisionModel


class SqlAlchemySemanticLayerRepository:
    def __init__(self, session: Session) -> None:
        self._session = session

    def list_all(self) -> list[SemanticRevision]:
        rows = self._session.scalars(select(SemanticLayerRevisionModel)).all()
        return [_record(row) for row in rows]

    def get_by_status(self, status: str) -> SemanticRevision | None:
        row = self._session.scalar(
            select(SemanticLayerRevisionModel)
            .where(SemanticLayerRevisionModel.status == status)
            .order_by(SemanticLayerRevisionModel.version.desc())
            .limit(1)
        )
        return _record(row) if row is not None else None

    def get_by_version(self, version: int) -> SemanticRevision | None:
        row = self._session.scalar(
            select(SemanticLayerRevisionModel).where(SemanticLayerRevisionModel.version == version)
        )
        return _record(row) if row is not None else None

    def max_version(self) -> int:
        return int(self._session.scalar(select(func.max(SemanticLayerRevisionModel.version))) or 0)

    def add(self, revision: SemanticRevision) -> None:
        self._session.add(
            SemanticLayerRevisionModel(
                id=revision.id,
                version=revision.version,
                status=revision.status,
                content=dict(revision.content),
                note=revision.note,
                created_by=revision.created_by,
                published_at=revision.published_at,
                created_at=revision.created_at,
            )
        )
        self._session.flush()

    def save(self, revision: SemanticRevision) -> None:
        row = self._session.get(SemanticLayerRevisionModel, revision.id)
        if row is None:
            self.add(revision)
            return
        row.status = revision.status
        row.content = dict(revision.content)
        row.note = revision.note
        row.created_by = revision.created_by
        row.published_at = revision.published_at
        self._session.flush()

    def delete(self, revision_id: str) -> None:
        row = self._session.get(SemanticLayerRevisionModel, revision_id)
        if row is not None:
            self._session.delete(row)
            self._session.flush()


def _record(row: SemanticLayerRevisionModel) -> SemanticRevision:
    return SemanticRevision(
        id=row.id,
        version=row.version,
        status=row.status,
        content=row.content or {},
        note=row.note or "",
        created_by=row.created_by,
        created_at=row.created_at,
        published_at=row.published_at,
    )
