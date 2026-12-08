"""Remember personal session favorites without changing the last conversation activity."""

import sqlalchemy as sa
from alembic import op

revision = "20261124_0019"
down_revision = "20261124_0018"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("chat_sessions", sa.Column("favorited_at", sa.DateTime(timezone=True)))
    op.create_index(
        "ix_chat_sessions_owner_favorited", "chat_sessions", ["owner_id", "favorited_at"]
    )


def downgrade():
    op.drop_index("ix_chat_sessions_owner_favorited", table_name="chat_sessions")
    op.drop_column("chat_sessions", "favorited_at")
