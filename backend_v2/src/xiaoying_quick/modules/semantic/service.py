"""语义层版本管理：草稿、发布、回滚、种子导入。

整份定义按版本快照存储。发布在一次事务里完成「旧 published → archived，draft → published」，
事务边界由调用方（请求作用域的 session）负责。
"""

from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import dataclass, replace
from datetime import datetime, timezone
from typing import Any, Protocol

from xiaoying_quick.shared.errors import NotFound, ValidationFailed

from .schema import SemanticLayer, parse_layer
from .validation import Probe, ValidationReport, validate_content

DRAFT = "draft"
PUBLISHED = "published"
ARCHIVED = "archived"


@dataclass(frozen=True)
class SemanticRevision:
    id: str
    version: int
    status: str
    content: Mapping[str, Any]
    note: str
    created_by: str | None
    created_at: datetime
    published_at: datetime | None = None

    def summary(self) -> dict[str, Any]:
        content = self.content if isinstance(self.content, Mapping) else {}
        return {
            "id": self.id,
            "version": self.version,
            "status": self.status,
            "note": self.note,
            "created_by": self.created_by,
            "created_at": self.created_at.isoformat(),
            "published_at": self.published_at.isoformat() if self.published_at else None,
            "counts": {
                key: len(content.get(key) or []) for key in ("models", "dimensions", "metrics")
            },
        }


class SemanticRevisionRepository(Protocol):
    def list_all(self) -> list[SemanticRevision]: ...

    def get_by_status(self, status: str) -> SemanticRevision | None: ...

    def get_by_version(self, version: int) -> SemanticRevision | None: ...

    def max_version(self) -> int: ...

    def add(self, revision: SemanticRevision) -> None: ...

    def save(self, revision: SemanticRevision) -> None: ...

    def delete(self, revision_id: str) -> None: ...


class SemanticValidationFailed(ValidationFailed):
    def __init__(self, report: ValidationReport) -> None:
        super().__init__("语义层校验未通过")
        self.report = report


class SemanticLayerService:
    def __init__(
        self,
        repository: SemanticRevisionRepository,
        new_id: Callable[[], str],
        clock: Callable[[], datetime] | None = None,
    ) -> None:
        self._repository = repository
        self._new_id = new_id
        self._clock = clock or (lambda: datetime.now(timezone.utc))

    # ---------------------------------------------------------------- 读

    def published(self) -> SemanticRevision | None:
        return self._repository.get_by_status(PUBLISHED)

    def draft(self) -> SemanticRevision | None:
        return self._repository.get_by_status(DRAFT)

    def published_layer(self) -> tuple[SemanticLayer, int] | None:
        """问答链路用：已发布版本解析成 SemanticLayer；没有或解析失败返回 None。"""

        revision = self.published()
        if revision is None:
            return None
        layer, errors = parse_layer(revision.content)
        if layer is None:
            return None
        return layer, revision.version

    def history(self) -> list[SemanticRevision]:
        return sorted(self._repository.list_all(), key=lambda r: r.version, reverse=True)

    def revision(self, version: int) -> SemanticRevision:
        revision = self._repository.get_by_version(version)
        if revision is None:
            raise NotFound(f"语义层版本 v{version} 不存在")
        return revision

    # ---------------------------------------------------------------- 写

    def save_draft(self, content: Mapping[str, Any], *, note: str, actor: str | None) -> SemanticRevision:
        _, errors = parse_layer(content)
        if errors:
            raise SemanticValidationFailed(
                ValidationReport(issues=[_issue(e) for e in errors])
            )
        current = self.draft()
        if current is not None:
            updated = replace(
                current, content=dict(content), note=note, created_by=actor, created_at=self._clock()
            )
            self._repository.save(updated)
            return updated
        revision = SemanticRevision(
            id=self._new_id(),
            version=self._repository.max_version() + 1,
            status=DRAFT,
            content=dict(content),
            note=note,
            created_by=actor,
            created_at=self._clock(),
        )
        self._repository.add(revision)
        return revision

    def discard_draft(self) -> None:
        current = self.draft()
        if current is None:
            raise NotFound("没有草稿")
        self._repository.delete(current.id)

    def validate(
        self, content: Mapping[str, Any], *, probe: Probe | None = None, dialect: str | None = None
    ) -> ValidationReport:
        _, report = validate_content(content, probe=probe, dialect=dialect)
        return report

    def publish(
        self, *, probe: Probe | None = None, dialect: str | None = None, actor: str | None = None
    ) -> SemanticRevision:
        draft = self.draft()
        if draft is None:
            raise NotFound("没有待发布的草稿")
        report = self.validate(draft.content, probe=probe, dialect=dialect)
        if not report.ok:
            raise SemanticValidationFailed(report)
        return self._promote(draft)

    def rollback(
        self,
        version: int,
        *,
        probe: Probe | None = None,
        dialect: str | None = None,
        actor: str | None = None,
    ) -> SemanticRevision:
        """以历史版本内容新建一个版本并发布；不改历史行，审计上能看到「v7 回滚自 v3」。"""

        source = self.revision(version)
        report = self.validate(source.content, probe=probe, dialect=dialect)
        if not report.ok:
            raise SemanticValidationFailed(report)
        current_draft = self.draft()
        if current_draft is not None:
            # 回滚会覆盖未发布的草稿：草稿属于基于旧版本的编辑，回滚后再保留会误导
            self._repository.delete(current_draft.id)
        revision = SemanticRevision(
            id=self._new_id(),
            version=self._repository.max_version() + 1,
            status=DRAFT,
            content=dict(source.content),
            note=f"回滚自 v{version}",
            created_by=actor,
            created_at=self._clock(),
        )
        self._repository.add(revision)
        return self._promote(revision)

    def seed_if_empty(self, content: Mapping[str, Any], *, note: str = "初始种子") -> SemanticRevision | None:
        """只在表为空时导入种子并直接发布。界面上改过的定义不能被重启覆盖。"""

        if self._repository.max_version() > 0:
            return None
        layer, errors = parse_layer(content)
        if layer is None:
            raise SemanticValidationFailed(ValidationReport(issues=[_issue(e) for e in errors]))
        revision = SemanticRevision(
            id=self._new_id(),
            version=1,
            status=DRAFT,
            content=dict(content),
            note=note,
            created_by="system-seed",
            created_at=self._clock(),
        )
        self._repository.add(revision)
        return self._promote(revision)

    def _promote(self, revision: SemanticRevision) -> SemanticRevision:
        now = self._clock()
        current = self.published()
        if current is not None and current.id != revision.id:
            self._repository.save(replace(current, status=ARCHIVED))
        promoted = replace(revision, status=PUBLISHED, published_at=now)
        self._repository.save(promoted)
        return promoted


def _issue(message: str):
    from .validation import ValidationIssue

    return ValidationIssue(message=message)
