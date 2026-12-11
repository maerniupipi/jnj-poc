"""行级数据权限：权限组与组成员。"""

from __future__ import annotations

from typing import Any, Optional

from sqlalchemy import JSON, Boolean, ForeignKey, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from ..base import Base, TimestampMixin


class DataPermissionGroupModel(TimestampMixin, Base):
    __tablename__ = "data_permission_groups"

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    name: Mapped[str] = mapped_column(String(128), nullable=False, unique=True, index=True)
    description: Mapped[str] = mapped_column(Text, nullable=False, default="")
    all_data: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    # [{dimension, op, values}]：组内多条规则是 AND
    rules: Mapped[list[dict[str, Any]]] = mapped_column(JSON, nullable=False, default=list)
    created_by: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)


class DataPermissionMemberModel(Base):
    __tablename__ = "data_permission_members"

    group_id: Mapped[str] = mapped_column(
        String(64), ForeignKey("data_permission_groups.id", ondelete="CASCADE"), primary_key=True
    )
    user_id: Mapped[str] = mapped_column(
        String(64), ForeignKey("identity_users.id", ondelete="CASCADE"), primary_key=True, index=True
    )
