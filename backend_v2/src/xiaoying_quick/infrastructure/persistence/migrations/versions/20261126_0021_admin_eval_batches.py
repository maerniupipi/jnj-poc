"""extend eval tables for administrator batch execution

Revision ID: 20261126_0021
Revises: 20261126_0020, 20261125_0018
Create Date: 2026-11-26
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "20261126_0021"
down_revision: str | Sequence[str] | None = ("20261126_0020", "20261125_0018")
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    json_default = (
        sa.text("('{}')")
        if op.get_bind().dialect.name in {"mysql", "mariadb"}
        else sa.text("'{}'")
    )
    with op.batch_alter_table("eval_batches") as batch:
        batch.add_column(
            sa.Column("chatbot_id", sa.String(length=64), nullable=False, server_default="ddi")
        )
        batch.add_column(
            sa.Column("status", sa.String(length=24), nullable=False, server_default="draft")
        )
        batch.add_column(
            sa.Column("concurrency", sa.Integer(), nullable=False, server_default="1")
        )
        batch.add_column(
            sa.Column("failure_retry_limit", sa.Integer(), nullable=False, server_default="0")
        )
        batch.add_column(sa.Column("started_at", sa.DateTime(), nullable=True))
        batch.add_column(sa.Column("finished_at", sa.DateTime(), nullable=True))
    with op.batch_alter_table("eval_results") as batch:
        batch.add_column(
            sa.Column("metadata_json", sa.JSON(), nullable=False, server_default=json_default)
        )
        batch.add_column(
            sa.Column("attempt_count", sa.Integer(), nullable=False, server_default="0")
        )
        batch.add_column(sa.Column("started_at", sa.DateTime(), nullable=True))
        batch.add_column(sa.Column("finished_at", sa.DateTime(), nullable=True))
        batch.add_column(
            sa.Column("claimed_by", sa.String(length=128), nullable=False, server_default="")
        )
        batch.create_index("ix_eval_results_claim", ["batch_id", "status", "updated_at"])


def downgrade() -> None:
    with op.batch_alter_table("eval_results") as batch:
        batch.drop_index("ix_eval_results_claim")
        batch.drop_column("claimed_by")
        batch.drop_column("finished_at")
        batch.drop_column("started_at")
        batch.drop_column("attempt_count")
        batch.drop_column("metadata_json")
    with op.batch_alter_table("eval_batches") as batch:
        batch.drop_column("finished_at")
        batch.drop_column("started_at")
        batch.drop_column("failure_retry_limit")
        batch.drop_column("concurrency")
        batch.drop_column("status")
        batch.drop_column("chatbot_id")
