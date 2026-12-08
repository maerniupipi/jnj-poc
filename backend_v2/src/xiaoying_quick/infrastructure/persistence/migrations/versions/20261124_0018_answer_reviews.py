"""Keep administrative review and repair decisions separate from user feedback."""

import sqlalchemy as sa
from alembic import op

revision = "20261124_0018"
down_revision = "20261124_0017"
branch_labels = None
depends_on = None


def upgrade():
    op.create_index(
        "ix_chat_messages_run_role_created", "chat_messages", ["run_id", "role", "created_at"]
    )
    op.create_table(
        "answer_reviews",
        sa.Column("question_key", sa.String(68), primary_key=True),
        sa.Column("run_id", sa.String(64), sa.ForeignKey("runs.id", ondelete="CASCADE")),
        sa.Column(
            "message_id", sa.String(64), sa.ForeignKey("chat_messages.id", ondelete="CASCADE")
        ),
        sa.Column("verdict", sa.String(16), nullable=False),
        sa.Column("repair_status", sa.String(16), nullable=False),
        sa.Column("note", sa.Text(), nullable=False),
        sa.Column("reviewer", sa.String(128), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("version", sa.Integer(), nullable=False),
    )


def downgrade():
    op.drop_index("ix_chat_messages_run_role_created", table_name="chat_messages")
    op.drop_table("answer_reviews")
