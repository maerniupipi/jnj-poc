"""语义层版本快照：整份定义存一行 JSON，按版本号追加。"""

from __future__ import annotations

from datetime import datetime
from typing import Any, Optional

from sqlalchemy import JSON, DateTime, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from ..base import Base, TimestampMixin


class SemanticLayerRevisionModel(TimestampMixin, Base):
    __tablename__ = "semantic_layer_revisions"

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    version: Mapped[int] = mapped_column(Integer, nullable=False, unique=True, index=True)
    # draft / published / archived；同一时刻至多一个 draft、一个 published，由服务层在事务内保证
    status: Mapped[str] = mapped_column(String(16), nullable=False, index=True)
    content: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False)
    note: Mapped[str] = mapped_column(Text, nullable=False, default="")
    created_by: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    published_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
