"""Admin-managed skill packs (prompt packs and code placeholders)."""

from __future__ import annotations

from datetime import datetime

from sqlalchemy import JSON, Boolean, DateTime, ForeignKey, Index, String, Text, false
from sqlalchemy.orm import Mapped, mapped_column

from ..base import Base, TimestampMixin, utc_now


class SkillPackModel(TimestampMixin, Base):
    __tablename__ = "skill_packs"
    __table_args__ = (Index("ix_skill_packs_type_status", "type", "status"),)

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    name: Mapped[str] = mapped_column(String(160), nullable=False)
    type: Mapped[str] = mapped_column(String(32), nullable=False)
    prompt: Mapped[str] = mapped_column(Text, nullable=False, default="")
    blurb: Mapped[str] = mapped_column(Text, nullable=False, default="")
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="active")
    created_by: Mapped[str | None] = mapped_column(String(64), nullable=True)

    visibility: Mapped[str] = mapped_column(String(16), nullable=False, server_default="system")
    chatbot_id: Mapped[str | None] = mapped_column(String(64))
    submitted: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default=false())


class AnswerSnapshotModel(Base):
    __tablename__ = "answer_snapshots"

    run_id: Mapped[str] = mapped_column(ForeignKey("runs.id", ondelete="CASCADE"), primary_key=True)
    owner_id: Mapped[str] = mapped_column(String(64), index=True, nullable=False)
    chatbot_id: Mapped[str] = mapped_column(String(64), nullable=False)
    access_stamp: Mapped[str] = mapped_column(String(64), nullable=False)
    question: Mapped[str] = mapped_column(Text, nullable=False)
    payload: Mapped[dict] = mapped_column(JSON, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utc_now
    )
