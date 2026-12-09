"""add semantic layer revisions

Revision ID: 20261209_0026
Revises: 20261204_0025
Create Date: 2026-12-09
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "20261209_0026"
down_revision: str | Sequence[str] | None = "20261204_0025"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "semantic_layer_revisions",
        sa.Column("id", sa.String(length=64), nullable=False),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.Column("status", sa.String(length=16), nullable=False),
        sa.Column("content", sa.JSON(), nullable=False),
        sa.Column("note", sa.Text(), nullable=False),
        sa.Column("created_by", sa.String(length=64), nullable=True),
        sa.Column("published_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "ix_semantic_layer_revisions_version", "semantic_layer_revisions", ["version"], unique=True
    )
    op.create_index(
        "ix_semantic_layer_revisions_status", "semantic_layer_revisions", ["status"], unique=False
    )


def downgrade() -> None:
    op.drop_index("ix_semantic_layer_revisions_status", table_name="semantic_layer_revisions")
    op.drop_index("ix_semantic_layer_revisions_version", table_name="semantic_layer_revisions")
    op.drop_table("semantic_layer_revisions")
