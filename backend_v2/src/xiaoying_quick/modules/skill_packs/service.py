"""Skill pack use cases."""

from __future__ import annotations

import hashlib
from dataclasses import replace
from datetime import datetime, timezone
from pathlib import Path

from xiaoying_quick.modules.skill_packs.contracts import (
    SkillPackRecord,
    SkillPackStatus,
    SkillPackType,
)
from xiaoying_quick.modules.skill_packs.ports import SkillPackRepository
from xiaoying_quick.shared.errors import Conflict, NotFound, ValidationFailed
from xiaoying_quick.shared.ids import new_id

DDI_REPORT_SKILL_ID = "ddi_sales_report"
REPORT_NAME = "IMS 业绩分析报告"
REPORT_BLURB = (
    "按 IMS 业绩分析模板核验实际、计划与同比，下钻 BU、产品线、省份和医院，"
    "结合日表看本月进度与下期跟进。"
)
# 吉利德时期的 DDI 报告默认内容：库里还是这些、没被管理员改过时，启动时升级成 IMS 版。
# 模板按去掉首尾空白后的 sha256 前 16 位比对，覆盖历史上出现过的每个版本
_LEGACY_REPORT_PROMPTS = frozenset({"b4d4daa104134505", "d3d2e12c0e609278"})
_LEGACY_REPORT_NAMES = frozenset({"吉利德销售业绩分析报告", "强生中国销售业绩分析报告"})
_LEGACY_REPORT_BLURBS = frozenset({
    "按销售业绩报告模板分析已结算销售、增长与缺口、DDI 日纯销和下期跟进。",
})


def read_pack_template(folder: str) -> str:
    return (Path(__file__).parent / "templates" / folder / "SKILL.md").read_text(encoding="utf-8")


def _prompt_digest(prompt: str) -> str:
    return hashlib.sha256(prompt.strip().encode("utf-8")).hexdigest()[:16]


class SkillPackService:
    def __init__(self, repository: SkillPackRepository) -> None:
        self._repository = repository

    def _add_seed(self, record: SkillPackRecord) -> None:
        try:
            self._repository.add(record)
        except Conflict:
            if self._repository.get(record.id) is None:
                raise

    def ensure_seeded(self) -> None:
        existing = self._repository.get(DDI_REPORT_SKILL_ID)
        if existing is not None:
            self._upgrade_legacy_report(existing)
            return
        now = datetime.now(timezone.utc)
        self._add_seed(
            SkillPackRecord(
                id=DDI_REPORT_SKILL_ID,
                name=REPORT_NAME,
                type=SkillPackType.DATA_INSIGHT,
                prompt=read_pack_template("ddi-sales-report"),
                blurb=REPORT_BLURB,
                status=SkillPackStatus.ACTIVE,
                created_by=None,
                created_at=now,
                updated_at=now,
            )
        )

    def _upgrade_legacy_report(self, record: SkillPackRecord) -> None:
        """旧 DDI 模板查的是吉利德的表，强生的库里没有。

        只升级管理员没改过的部分，改过的原样保留。
        """

        if _prompt_digest(record.prompt) not in _LEGACY_REPORT_PROMPTS:
            return
        self._repository.save(
            replace(
                record,
                prompt=read_pack_template("ddi-sales-report"),
                name=REPORT_NAME if record.name in _LEGACY_REPORT_NAMES else record.name,
                blurb=REPORT_BLURB if record.blurb in _LEGACY_REPORT_BLURBS else record.blurb,
                updated_at=datetime.now(timezone.utc),
            )
        )

    def list_packs(self) -> tuple[SkillPackRecord, ...]:
        self.ensure_seeded()
        return self._repository.list_all()

    def list_mountable_insight(
        self,
        user_id: str | None = None,
        chatbot_id: str | None = None,
    ) -> tuple[SkillPackRecord, ...]:
        self.ensure_seeded()
        return self._repository.list_by_type(
            SkillPackType.DATA_INSIGHT, active_only=True, user_id=user_id, chatbot_id=chatbot_id
        )

    def personal(self, user_id: str) -> tuple[SkillPackRecord, ...]:
        return self._repository.list_all(visibility="personal", owner=user_id)

    def review_queue(self) -> tuple[SkillPackRecord, ...]:
        return self._repository.list_all(visibility="personal", submitted=True)

    def managed(self, pack_id: str, owner: str | None = None) -> SkillPackRecord:
        record = self.get(pack_id)
        allowed = (
            record.visibility == "system"
            if owner is None
            else record.visibility == "personal" and record.created_by == owner
        )
        if not allowed:
            raise NotFound("Skill 不存在")
        return record

    def submit(self, pack_id: str, owner: str) -> SkillPackRecord:
        record = self.managed(pack_id, owner)
        return self._repository.save(replace(record, submitted=True))

    def publish(self, pack_id: str, reviewer: str, expected_revision: str) -> SkillPackRecord:
        record = self.get(pack_id)
        if record.visibility != "personal" or not record.submitted:
            raise NotFound("待审核 Skill 不存在")
        if record.updated_at.isoformat() != expected_revision:
            raise Conflict("草稿已变更，请刷新后审核")
        copy = self.create(
            name=record.name,
            pack_type=record.type,
            prompt=record.prompt,
            blurb=record.blurb,
            created_by=reviewer,
            chatbot_id=record.chatbot_id,
        )
        self._repository.save(replace(record, submitted=False))
        return copy

    def get(self, pack_id: str) -> SkillPackRecord:
        self.ensure_seeded()
        record = self._repository.get(pack_id)
        if record is None or record.visibility not in {"system", "personal"}:
            raise NotFound("skill pack not found")
        return record

    def retired_for_accepted_run(self, pack_id: str, chatbot_id: str) -> SkillPackRecord | None:
        """Resolve a retired system prompt for a run admitted before its retirement."""
        record = self._repository.get(pack_id)
        if (
            record is not None
            and record.visibility == "retired"
            and record.type is SkillPackType.DATA_INSIGHT
            and record.status is SkillPackStatus.ACTIVE
            and record.chatbot_id in (None, chatbot_id)
        ):
            return record
        return None

    def create(
        self,
        *,
        name: str,
        pack_type: SkillPackType | str,
        prompt: str,
        blurb: str = "",
        created_by: str | None = None,
        personal: bool = False,
        chatbot_id: str | None = None,
    ) -> SkillPackRecord:
        clean_name = _clean_name(name)
        typed = pack_type if isinstance(pack_type, SkillPackType) else SkillPackType(str(pack_type))
        if typed is not SkillPackType.DATA_INSIGHT:
            raise ValidationFailed("目前只能创建数据洞察技能包")
        clean_prompt = prompt.strip()
        if not clean_prompt:
            raise ValidationFailed("prompt is required")
        if len(clean_prompt) > 50_000:
            raise ValidationFailed("prompt is too long")
        now = datetime.now(timezone.utc)
        record = SkillPackRecord(
            id=new_id("skill"),
            name=clean_name,
            type=typed,
            prompt=clean_prompt,
            blurb=(blurb or "").strip()[:2000],
            status=SkillPackStatus.ACTIVE,
            created_by=created_by,
            visibility="personal" if personal else "system",
            chatbot_id=chatbot_id,
            created_at=now,
            updated_at=now,
        )
        return self._repository.add(record)

    def update(
        self,
        pack_id: str,
        *,
        name: str | None = None,
        prompt: str | None = None,
        blurb: str | None = None,
        status: SkillPackStatus | str | None = None,
        chatbot_id: str | None = None,
    ) -> SkillPackRecord:
        record = self.get(pack_id)
        if record.type is SkillPackType.SQL_GENERATE:
            # SQL placeholder: allow blurb/name/status text edits only, not prompt semantics.
            if prompt is not None and prompt.strip() != record.prompt:
                raise ValidationFailed("SQL 生成技能包的提示词不可修改")
        next_name = record.name if name is None else _clean_name(name)
        next_prompt = record.prompt if prompt is None else prompt.strip()
        if prompt is not None and not next_prompt:
            raise ValidationFailed("prompt is required")
        next_blurb = record.blurb if blurb is None else blurb.strip()[:2000]
        next_status = record.status
        if status is not None:
            next_status = (
                status if isinstance(status, SkillPackStatus) else SkillPackStatus(str(status))
            )
        updated = replace(
            record,
            submitted=False,
            chatbot_id=record.chatbot_id if chatbot_id is None else chatbot_id or None,
            name=next_name,
            prompt=next_prompt,
            blurb=next_blurb,
            status=next_status,
            updated_at=datetime.now(timezone.utc),
        )
        return self._repository.save(updated)

    def delete(self, pack_id: str) -> None:
        record = self.get(pack_id)
        if record.id == DDI_REPORT_SKILL_ID:
            # Keep the seed ID occupied so a later catalog read cannot re-create it.
            self._repository.save(
                replace(record, visibility="deleted", updated_at=datetime.now(timezone.utc))
            )
        else:
            self._repository.delete(pack_id)


def _clean_name(name: str) -> str:
    clean = name.strip()
    if not 1 <= len(clean) <= 160:
        raise ValidationFailed("name must contain between 1 and 160 characters")
    return clean
