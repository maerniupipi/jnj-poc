"""Database-level append-only protection for audit records."""

from __future__ import annotations

from sqlalchemy import text
from sqlalchemy.engine import Engine

_UPDATE_TRIGGER = "trg_audit_events_no_update"
_DELETE_TRIGGER = "trg_audit_events_no_delete"


def ensure_audit_event_immutability(engine: Engine) -> None:
    """Install database triggers that reject audit event updates and deletes."""

    dialect = engine.dialect.name
    with engine.begin() as connection:
        if dialect == "sqlite":
            connection.execute(
                text(
                    "CREATE TRIGGER IF NOT EXISTS trg_audit_events_no_update "
                    "BEFORE UPDATE ON audit_events "
                    "BEGIN SELECT RAISE(ABORT, 'audit events are immutable'); END"
                )
            )
            connection.execute(
                text(
                    "CREATE TRIGGER IF NOT EXISTS trg_audit_events_no_delete "
                    "BEFORE DELETE ON audit_events "
                    "BEGIN SELECT RAISE(ABORT, 'audit events are immutable'); END"
                )
            )
        elif dialect in {"mysql", "mariadb"}:
            existing = set(
                connection.execute(
                    text(
                        "SELECT trigger_name FROM information_schema.triggers "
                        "WHERE trigger_schema = DATABASE() "
                        "AND event_object_table = 'audit_events'"
                    )
                ).scalars()
            )
            if _UPDATE_TRIGGER not in existing:
                connection.execute(
                    text(
                        "CREATE TRIGGER trg_audit_events_no_update "
                        "BEFORE UPDATE ON audit_events FOR EACH ROW "
                        "SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT = 'audit events are immutable'"
                    )
                )
            if _DELETE_TRIGGER not in existing:
                connection.execute(
                    text(
                        "CREATE TRIGGER trg_audit_events_no_delete "
                        "BEFORE DELETE ON audit_events FOR EACH ROW "
                        "SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT = 'audit events are immutable'"
                    )
                )
        elif dialect == "postgresql":
            connection.execute(
                text(
                    "CREATE OR REPLACE FUNCTION prevent_audit_event_mutation() "
                    "RETURNS trigger LANGUAGE plpgsql AS $$ "
                    "BEGIN RAISE EXCEPTION 'audit events are immutable'; END; $$"
                )
            )
            for trigger in (_UPDATE_TRIGGER, _DELETE_TRIGGER):
                connection.execute(
                    text(
                        "DO $$ BEGIN IF NOT EXISTS ("
                        "SELECT 1 FROM pg_trigger WHERE tgname = '"
                        + trigger
                        + "' AND tgrelid = 'audit_events'::regclass) THEN "
                        "CREATE TRIGGER "
                        + trigger
                        + " BEFORE "
                        + ("UPDATE" if trigger == _UPDATE_TRIGGER else "DELETE")
                        + " ON audit_events FOR EACH ROW "
                        "EXECUTE FUNCTION prevent_audit_event_mutation(); "
                        "END IF; END $$"
                    )
                )
