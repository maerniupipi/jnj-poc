"""Skill pack service rules."""

from __future__ import annotations

from dataclasses import replace
from datetime import datetime, timezone

import pytest

from xiaoying_quick.modules.skill_packs.contracts import (
    SkillPackRecord,
    SkillPackStatus,
    SkillPackType,
)
from xiaoying_quick.modules.skill_packs.service import SkillPackService
from xiaoying_quick.shared.errors import NotFound, ValidationFailed


class _MemoryRepo:
    def __init__(self) -> None:
        self._items: dict[str, SkillPackRecord] = {}

    def get(self, pack_id: str) -> SkillPackRecord | None:
        return self._items.get(pack_id)

    def list_all(
        self, *, visibility="system", owner=None, submitted=False
    ) -> tuple[SkillPackRecord, ...]:
        return tuple(
            item
            for item in self._items.values()
            if item.visibility == visibility
            and (owner is None or item.created_by == owner)
            and (not submitted or item.submitted)
        )

    def list_by_type(
        self, pack_type: SkillPackType, *, active_only: bool = False, user_id=None, chatbot_id=None
    ) -> tuple[SkillPackRecord, ...]:
        items = [
            item
            for item in self._items.values()
            if item.type is pack_type
            and (
                item.visibility == "system"
                or (user_id and item.visibility == "personal" and item.created_by == user_id)
            )
            and (not item.chatbot_id or item.chatbot_id == chatbot_id)
        ]
        if active_only:
            items = [item for item in items if item.status is SkillPackStatus.ACTIVE]
        return tuple(items)

    def add(self, record: SkillPackRecord) -> SkillPackRecord:
        self._items[record.id] = record
        return record

    def save(self, record: SkillPackRecord) -> SkillPackRecord:
        self._items[record.id] = record
        return record

    def delete(self, pack_id: str) -> None:
        self._items.pop(pack_id, None)


def test_seed_catalog_contains_only_the_sales_performance_report() -> None:
    service = SkillPackService(_MemoryRepo())
    service.ensure_seeded()
    packs = service.list_packs()
    assert [(pack.id, pack.name) for pack in packs] == [
        ("ddi_sales_report", "强生中国销售业绩分析报告")
    ]


def test_create_only_data_insight() -> None:
    service = SkillPackService(_MemoryRepo())
    created = service.create(
        name="区域洞察",
        pack_type=SkillPackType.DATA_INSIGHT,
        prompt="关注达成与风险",
        blurb="测试",
    )
    assert created.type is SkillPackType.DATA_INSIGHT
    try:
        service.create(
            name="bad",
            pack_type=SkillPackType.SQL_GENERATE,
            prompt="x",
        )
        raise AssertionError("expected ValidationFailed")
    except ValidationFailed:
        pass


def test_retired_prompt_is_resolved_only_for_existing_runs_with_the_same_chatbot() -> None:
    repository = _MemoryRepo()
    service = SkillPackService(repository)
    report = service.get("ddi_sales_report")
    retired = replace(report, id="legacy", visibility="retired", chatbot_id="ddi")
    repository.add(retired)
    assert [record.id for record in service.list_mountable_insight(chatbot_id="ddi")] == [
        "ddi_sales_report"
    ]
    with pytest.raises(NotFound):
        service.managed("legacy")
    assert service.retired_for_accepted_run("legacy", "ddi") == retired
    assert service.retired_for_accepted_run("legacy", "behavior") is None


def test_mountable_filters_active_insight_only() -> None:
    repo = _MemoryRepo()
    now = datetime.now(timezone.utc)
    repo.add(
        SkillPackRecord(
            id="i1",
            name="A",
            type=SkillPackType.DATA_INSIGHT,
            prompt="p",
            blurb="",
            status=SkillPackStatus.ACTIVE,
            created_by=None,
            created_at=now,
            updated_at=now,
        )
    )
    repo.add(
        SkillPackRecord(
            id="i2",
            name="B",
            type=SkillPackType.DATA_INSIGHT,
            prompt="p",
            blurb="",
            status=SkillPackStatus.DISABLED,
            created_by=None,
            created_at=now,
            updated_at=now,
        )
    )
    service = SkillPackService(repo)
    service.ensure_seeded()
    mountable = service.list_mountable_insight()
    assert [item.id for item in mountable] == [
        "i1",
        "ddi_sales_report",
    ]
