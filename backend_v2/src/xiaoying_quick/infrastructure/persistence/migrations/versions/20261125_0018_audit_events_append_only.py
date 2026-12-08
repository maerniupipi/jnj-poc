"""Protect audit events from update and delete mutations."""

from __future__ import annotations

from alembic import op

revision = "20261125_0018"
down_revision = "20261124_0017"
branch_labels = None
depends_on = None


def upgrade() -> None:
    bind = op.get_bind()
    dialect = bind.dialect.name
    if dialect == "sqlite":
        op.execute(
            "CREATE TRIGGER trg_audit_events_no_update "
            "BEFORE UPDATE ON audit_events "
            "BEGIN SELECT RAISE(ABORT, 'audit events are immutable'); END"
        )
        op.execute(
            "CREATE TRIGGER trg_audit_events_no_delete "
            "BEFORE DELETE ON audit_events "
            "BEGIN SELECT RAISE(ABORT, 'audit events are immutable'); END"
        )
    elif dialect in {"mysql", "mariadb"}:
        op.execute(
            "CREATE TRIGGER trg_audit_events_no_update "
            "BEFORE UPDATE ON audit_events FOR EACH ROW "
            "SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT = 'audit events are immutable'"
        )
        op.execute(
            "CREATE TRIGGER trg_audit_events_no_delete "
            "BEFORE DELETE ON audit_events FOR EACH ROW "
            "SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT = 'audit events are immutable'"
        )
    elif dialect == "postgresql":
        op.execute(
            "CREATE OR REPLACE FUNCTION prevent_audit_event_mutation() "
            "RETURNS trigger LANGUAGE plpgsql AS $$ "
            "BEGIN RAISE EXCEPTION 'audit events are immutable'; END; $$"
        )
        op.execute(
            "CREATE TRIGGER trg_audit_events_no_update BEFORE UPDATE ON audit_events "
            "FOR EACH ROW EXECUTE FUNCTION prevent_audit_event_mutation()"
        )
        op.execute(
            "CREATE TRIGGER trg_audit_events_no_delete BEFORE DELETE ON audit_events "
            "FOR EACH ROW EXECUTE FUNCTION prevent_audit_event_mutation()"
        )


def downgrade() -> None:
    bind = op.get_bind()
    dialect = bind.dialect.name
    if dialect == "postgresql":
        op.execute("DROP TRIGGER IF EXISTS trg_audit_events_no_update ON audit_events")
        op.execute("DROP TRIGGER IF EXISTS trg_audit_events_no_delete ON audit_events")
        op.execute("DROP FUNCTION IF EXISTS prevent_audit_event_mutation()")
    else:
        op.execute("DROP TRIGGER IF EXISTS trg_audit_events_no_update")
        op.execute("DROP TRIGGER IF EXISTS trg_audit_events_no_delete")
