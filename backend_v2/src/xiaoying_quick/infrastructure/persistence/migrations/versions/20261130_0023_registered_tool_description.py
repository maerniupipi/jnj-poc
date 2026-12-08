"""add registered tool ToolSpec description

Revision ID: 20261130_0023
Revises: 20261130_0022
Create Date: 2026-11-30
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "20261130_0023"
down_revision: str | Sequence[str] | None = "20261130_0022"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "registered_tools",
        sa.Column("tool_description", sa.Text(), nullable=True),
    )
    op.execute("UPDATE registered_tools SET tool_description = '' WHERE tool_description IS NULL")
    with op.batch_alter_table("registered_tools") as batch_op:
        batch_op.alter_column(
            "tool_description",
            existing_type=sa.Text(),
            nullable=False,
        )


def downgrade() -> None:
    op.drop_column("registered_tools", "tool_description")
