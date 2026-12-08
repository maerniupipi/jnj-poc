"""Retire the existing system catalog while keeping the DDI sales report."""

import sqlalchemy as sa
from alembic import op

revision = "20261126_0020"
down_revision = "20261124_0019"
branch_labels = None
depends_on = None

packs = sa.table("skill_packs", sa.column("id", sa.String), sa.column("visibility", sa.String))


def upgrade() -> None:
    op.execute(
        packs.update()
        .where(packs.c.visibility == "system", packs.c.id != "ddi_sales_report")
        .values(visibility="retired")
    )


def downgrade() -> None:
    op.execute(packs.update().where(packs.c.visibility == "retired").values(visibility="system"))
