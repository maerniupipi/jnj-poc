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
        ("ddi_sales_report", "IMS 业绩分析报告")
    ]


def _legacy_report(prompt: str, name: str = "强生中国销售业绩分析报告"):
    from datetime import datetime, timezone

    from xiaoying_quick.modules.skill_packs.contracts import SkillPackRecord, SkillPackStatus

    now = datetime(2026, 12, 1, tzinfo=timezone.utc)
    return SkillPackRecord(
        id="ddi_sales_report", name=name, type=SkillPackType.DATA_INSIGHT, prompt=prompt,
        blurb="按销售业绩报告模板分析已结算销售、增长与缺口、DDI 日纯销和下期跟进。",
        status=SkillPackStatus.ACTIVE, created_by=None, created_at=now, updated_at=now,
    )


def _legacy_prompt() -> str:
    from pathlib import Path

    fixture = Path(__file__).parent / "fixtures" / "ddi_sales_report_legacy.md"
    return fixture.read_text(encoding="utf-8")


def test_untouched_ddi_report_is_upgraded_to_ims() -> None:
    repo = _MemoryRepo()
    repo.add(_legacy_report(_legacy_prompt()))
    SkillPackService(repo).ensure_seeded()
    upgraded = repo.get("ddi_sales_report")
    assert upgraded.name == "IMS 业绩分析报告"
    assert "ims_act" in upgraded.prompt and "sales_target_ai4bi" not in upgraded.prompt
    assert "DDI" not in upgraded.blurb


def test_admin_edited_report_is_left_alone() -> None:
    repo = _MemoryRepo()
    repo.add(_legacy_report("管理员自己写的模板", name="华东专用报告"))
    SkillPackService(repo).ensure_seeded()
    kept = repo.get("ddi_sales_report")
    assert kept.prompt == "管理员自己写的模板" and kept.name == "华东专用报告"


def test_ims_template_only_uses_metrics_the_semantic_layer_has() -> None:
    import json
    import re
    from pathlib import Path

    from xiaoying_quick.modules.skill_packs.service import read_pack_template

    template = read_pack_template("ddi-sales-report")
    seed_path = Path(__file__).resolve().parents[3] / "knowledge_gilead/semantic/surgery.json"
    seed = json.loads(seed_path.read_text(encoding="utf-8"))
    metrics = {m["id"] for m in seed["metrics"]}
    dimensions = {d["id"] for d in seed["dimensions"]}
    used = set(re.findall(r"\b(ims_[a-z_]+)\b", template))
    assert used and used <= metrics, used - metrics
    assert {"bu", "product_line", "province", "hospital"} <= dimensions
    assert "sales_target_ai4bi" not in template and "DDI" not in template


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
