"""add registered tool source labels and logical deletion

Revision ID: 20261130_0024
Revises: 20261130_0023
Create Date: 2026-11-30
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "20261130_0024"
down_revision: str | Sequence[str] | None = "20261130_0023"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "registered_tools",
        sa.Column("source_name", sa.String(length=160), nullable=False, server_default=""),
    )
    op.add_column(
        "registered_tools",
        sa.Column("source_description", sa.Text(), nullable=True),
    )
    op.add_column(
        "registered_tools",
        sa.Column("is_deleted", sa.Boolean(), nullable=False, server_default=sa.false()),
    )
    op.execute(
        "UPDATE registered_tools SET source_description = '' "
        "WHERE source_description IS NULL"
    )
    with op.batch_alter_table("registered_tools") as batch_op:
        batch_op.alter_column(
            "source_description",
            existing_type=sa.Text(),
            nullable=False,
        )
        batch_op.drop_column("tool_description")


def downgrade() -> None:
    op.add_column(
        "registered_tools",
        sa.Column("tool_description", sa.Text(), nullable=True),
    )
    op.execute(
        "UPDATE registered_tools SET tool_description = '' "
        "WHERE tool_description IS NULL"
    )
    with op.batch_alter_table("registered_tools") as batch_op:
        batch_op.alter_column(
            "tool_description",
            existing_type=sa.Text(),
            nullable=False,
        )
        batch_op.drop_column("source_description")
        batch_op.drop_column("source_name")
        batch_op.drop_column("is_deleted")
