"""Personal methods, opt-in publication and frozen answer snapshots."""

import sqlalchemy as sa
from alembic import op

revision = "20261124_0017"
down_revision = "20261121_0016"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column(
        "skill_packs",
        sa.Column("visibility", sa.String(16), nullable=False, server_default="system"),
    )
    op.add_column("skill_packs", sa.Column("chatbot_id", sa.String(64)))
    op.add_column(
        "skill_packs",
        sa.Column("submitted", sa.Boolean(), nullable=False, server_default=sa.false()),
    )
    op.create_table(
        "answer_snapshots",
        sa.Column(
            "run_id", sa.String(64), sa.ForeignKey("runs.id", ondelete="CASCADE"), primary_key=True
        ),
        sa.Column("owner_id", sa.String(64), nullable=False),
        sa.Column("chatbot_id", sa.String(64), nullable=False),
        sa.Column("access_stamp", sa.String(64), nullable=False),
        sa.Column("question", sa.Text(), nullable=False),
        sa.Column("payload", sa.JSON(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_answer_snapshots_owner_id", "answer_snapshots", ["owner_id"])


def downgrade():
    op.drop_table("answer_snapshots")
    for field in ("submitted", "chatbot_id", "visibility"):
        op.drop_column("skill_packs", field)
