"""replace data scopes with simulated auth identity

Revision ID: 20261204_0025
Revises: 20261130_0024
Create Date: 2026-12-04
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "20261204_0025"
down_revision: str | Sequence[str] | None = "20261130_0024"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    with op.batch_alter_table("identity_users", schema=None) as batch_op:
        batch_op.add_column(
            sa.Column("auth_type", sa.String(length=32), nullable=False, server_default="admin")
        )
        batch_op.add_column(sa.Column("auth_info", sa.JSON(), nullable=True))
    with op.batch_alter_table("eval_batches", schema=None) as batch_op:
        batch_op.add_column(sa.Column("principal_snapshot", sa.JSON(), nullable=True))
    op.drop_table("identity_user_data_scopes")


def downgrade() -> None:
    op.create_table(
        "identity_user_data_scopes",
        sa.Column("user_id", sa.String(length=64), nullable=False),
        sa.Column("mode", sa.String(length=24), nullable=False),
        sa.Column("organizations", sa.JSON(), nullable=False),
        sa.Column("regions", sa.JSON(), nullable=False),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.Column("updated_by", sa.String(length=64), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["updated_by"], ["identity_users.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["user_id"], ["identity_users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("user_id"),
    )
    with op.batch_alter_table("eval_batches", schema=None) as batch_op:
        batch_op.drop_column("principal_snapshot")
    with op.batch_alter_table("identity_users", schema=None) as batch_op:
        batch_op.drop_column("auth_info")
        batch_op.drop_column("auth_type")
