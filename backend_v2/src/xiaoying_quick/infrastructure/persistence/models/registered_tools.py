"""Tools registered from the capability center or a third-party endpoint."""

from __future__ import annotations

from typing import Any, Optional

from sqlalchemy import JSON, Boolean, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from ..base import Base, TimestampMixin


class RegisteredToolModel(TimestampMixin, Base):
    __tablename__ = "registered_tools"

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    name: Mapped[str] = mapped_column(String(64), nullable=False, unique=True, index=True)
    label: Mapped[str] = mapped_column(String(160), nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False, default="")
    source_type: Mapped[str] = mapped_column(String(24), nullable=False)
    source_id: Mapped[Optional[str]] = mapped_column(String(160), nullable=True)
    source_name: Mapped[str] = mapped_column(String(160), nullable=False, default="")
    source_description: Mapped[str] = mapped_column(Text, nullable=False, default="")
    binding: Mapped[str] = mapped_column(String(32), nullable=False, default="")
    parameters: Mapped[list[dict[str, Any]]] = mapped_column(JSON, nullable=False, default=list)
    request_config: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)
    is_deleted: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    created_by: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
