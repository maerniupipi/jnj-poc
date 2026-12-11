"""add row-level data permission groups

Revision ID: 20261210_0027
Revises: 20261209_0026
Create Date: 2026-12-10
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "20261210_0027"
down_revision: str | Sequence[str] | None = "20261209_0026"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "data_permission_groups",
        sa.Column("id", sa.String(length=64), nullable=False),
        sa.Column("name", sa.String(length=128), nullable=False),
        sa.Column("description", sa.Text(), nullable=False),
        sa.Column("all_data", sa.Boolean(), nullable=False),
        sa.Column("rules", sa.JSON(), nullable=False),
        sa.Column("created_by", sa.String(length=64), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "ix_data_permission_groups_name", "data_permission_groups", ["name"], unique=True
    )
    op.create_table(
        "data_permission_members",
        sa.Column("group_id", sa.String(length=64), nullable=False),
        sa.Column("user_id", sa.String(length=64), nullable=False),
        sa.ForeignKeyConstraint(["group_id"], ["data_permission_groups.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["user_id"], ["identity_users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("group_id", "user_id"),
    )
    op.create_index(
        "ix_data_permission_members_user_id", "data_permission_members", ["user_id"], unique=False
    )


def downgrade() -> None:
    op.drop_index("ix_data_permission_members_user_id", table_name="data_permission_members")
    op.drop_table("data_permission_members")
    op.drop_index("ix_data_permission_groups_name", table_name="data_permission_groups")
    op.drop_table("data_permission_groups")
