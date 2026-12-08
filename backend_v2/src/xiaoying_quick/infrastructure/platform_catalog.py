"""Read-only catalog queries against the capability center database."""

from __future__ import annotations

import re
from typing import Any

from sqlalchemy import create_engine, text
from sqlalchemy.exc import SQLAlchemyError

from xiaoying_quick.bootstrap.settings import Settings

_SCHEMA = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")


class PlatformCatalogError(RuntimeError):
    """The external catalog cannot be read safely."""


def list_workflows(settings: Settings, query: str = "") -> list[dict[str, Any]]:
    pattern = f"%{str(query or '').strip()}%"
    return _query(
        settings,
        """
        SELECT a.id AS id, a.name AS name, v.name AS version_name, a.description AS description
        FROM {agent_app} a
        LEFT JOIN {agent_app_version} v ON a.id = v.agent_app_id
        WHERE v.is_output = true AND a.name LIKE :pattern
        ORDER BY a.id DESC
        """,
        {"pattern": pattern},
        {"agent_app": "agent_app", "agent_app_version": "agent_app_version"},
        id_key="id",
    )


def list_labs(settings: Settings, query: str = "") -> list[dict[str, Any]]:
    pattern = f"%{str(query or '').strip()}%"
    return _query(
        settings,
        """
        SELECT api_access_id AS id, name AS name, description AS description
        FROM {autobi_projects}
        WHERE is_deleted IS false AND name LIKE :pattern
        ORDER BY api_access_id DESC
        """,
        {"pattern": pattern},
        {"autobi_projects": "autobi_projects"},
        id_key="id",
    )


def _query(
    settings: Settings,
    statement: str,
    params: dict[str, Any],
    tables: dict[str, str],
    *,
    id_key: str,
) -> list[dict[str, Any]]:
    url = settings.platform_database_url or settings.database_url
    schema = str(settings.platform_database_schema or "").strip()
    if schema and not _SCHEMA.fullmatch(schema):
        raise PlatformCatalogError("能力中台数据库 schema 配置无效")
    engine = create_engine(url, pool_pre_ping=True)
    try:
        with engine.connect() as connection:
            names = {
                key: _qualified(connection.dialect.name, schema, table)
                for key, table in tables.items()
            }
            rows = connection.execute(text(statement.format(**names)), params).mappings().all()
    except SQLAlchemyError:
        raise PlatformCatalogError("无法读取能力中台目录，请检查数据库连接和表权限") from None
    finally:
        engine.dispose()
    records: list[dict[str, Any]] = []
    seen: set[str] = set()
    for row in rows:
        item = {key: row.get(key) for key in row.keys()}
        identity = str(item.get(id_key) or "")
        if identity and identity in seen:
            continue
        if identity:
            seen.add(identity)
        records.append(item)
    return records


def _qualified(dialect: str, schema: str, table: str) -> str:
    if not schema:
        return table
    quote = "`" if dialect == "mysql" else '"'
    return f"{quote}{schema}{quote}.{quote}{table}{quote}"
