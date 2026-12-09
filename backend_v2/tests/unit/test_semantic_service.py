from __future__ import annotations

import itertools

import pytest
from semantic_fixtures import layer_raw
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from xiaoying_quick.infrastructure.persistence.base import Base
from xiaoying_quick.infrastructure.persistence.models.semantic import SemanticLayerRevisionModel
from xiaoying_quick.infrastructure.persistence.repositories.semantic import (
    SqlAlchemySemanticLayerRepository,
)
from xiaoying_quick.modules.semantic.service import (
    SemanticLayerService,
    SemanticValidationFailed,
)
from xiaoying_quick.shared.errors import NotFound


@pytest.fixture
def service():
    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine, tables=[SemanticLayerRevisionModel.__table__])
    with Session(engine) as session:
        counter = itertools.count(1)
        yield SemanticLayerService(
            SqlAlchemySemanticLayerRepository(session), lambda: f"sem_{next(counter)}"
        )


def _statuses(service: SemanticLayerService) -> dict[int, str]:
    return {r.version: r.status for r in service.history()}


def test_seed_only_once(service: SemanticLayerService) -> None:
    first = service.seed_if_empty(layer_raw())
    assert first is not None and first.status == "published" and first.version == 1
    changed = layer_raw()
    changed["metrics"][0]["label"] = "改过的名字"
    service.save_draft(changed, note="编辑", actor="admin")
    assert service.seed_if_empty(layer_raw()) is None
    assert service.draft().content["metrics"][0]["label"] == "改过的名字"


def test_save_draft_overwrites_existing_draft(service: SemanticLayerService) -> None:
    service.seed_if_empty(layer_raw())
    a = service.save_draft(layer_raw(), note="一", actor="admin")
    b = service.save_draft(layer_raw(), note="二", actor="admin")
    assert a.id == b.id and b.version == 2
    assert service.draft().note == "二"


def test_save_draft_rejects_structure_errors(service: SemanticLayerService) -> None:
    raw = layer_raw()
    raw["metrics"].append({"id": "bad", "type": "derived", "expr": "{nope}"})
    with pytest.raises(SemanticValidationFailed) as info:
        service.save_draft(raw, note="", actor="admin")
    assert "nope" in info.value.report.issues[0].message


def test_publish_archives_previous(service: SemanticLayerService) -> None:
    service.seed_if_empty(layer_raw())
    service.save_draft(layer_raw(), note="v2", actor="admin")
    published = service.publish(dialect="sqlite")
    assert published.version == 2
    assert _statuses(service) == {1: "archived", 2: "published"}
    assert service.draft() is None
    layer, version = service.published_layer()
    assert version == 2 and layer.metric("act") is not None


def test_publish_blocked_by_compile_error(service: SemanticLayerService) -> None:
    service.seed_if_empty(layer_raw())
    raw = layer_raw()
    raw["dimensions"][1]["bindings"]["sales"]["expr"] = "{ghost}.line"
    service.save_draft(raw, note="坏", actor="admin")
    with pytest.raises(SemanticValidationFailed) as info:
        service.publish(dialect="sqlite")
    assert any("ghost" in i.message for i in info.value.report.issues)
    assert _statuses(service) == {1: "published", 2: "draft"}


def test_publish_without_draft(service: SemanticLayerService) -> None:
    with pytest.raises(NotFound):
        service.publish()


def test_rollback_creates_new_published_version(service: SemanticLayerService) -> None:
    service.seed_if_empty(layer_raw())
    changed = layer_raw()
    changed["metrics"][0]["label"] = "v2 名字"
    service.save_draft(changed, note="", actor="admin")
    service.publish(dialect="sqlite")
    service.save_draft(layer_raw(), note="未发布", actor="admin")
    rolled = service.rollback(1, dialect="sqlite", actor="admin")
    # 未发布的草稿 v3 被回滚丢弃，版本号复用，历史保持连续
    assert rolled.version == 3 and rolled.note == "回滚自 v1"
    assert _statuses(service) == {1: "archived", 2: "archived", 3: "published"}
    assert service.published().content["metrics"][0]["label"] == "实际销售额"


def test_history_desc_and_missing_version(service: SemanticLayerService) -> None:
    service.seed_if_empty(layer_raw())
    service.save_draft(layer_raw(), note="", actor="admin")
    assert [r.version for r in service.history()] == [2, 1]
    with pytest.raises(NotFound):
        service.revision(9)
