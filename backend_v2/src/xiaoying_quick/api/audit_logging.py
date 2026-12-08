"""Small, failure-isolated helpers for HTTP audit events."""

from __future__ import annotations

import logging
from typing import Any

from fastapi import Request

from xiaoying_quick.infrastructure.persistence.repositories.data_sources import SqlAlchemyAuditSink
from xiaoying_quick.infrastructure.persistence.session import SessionFactory, session_scope
from xiaoying_quick.shared.errors import InvalidToken

_LOGGER = logging.getLogger(__name__)


def request_metadata(request: Request, *, status_code: int) -> dict[str, object]:
    return {
        "method": request.method,
        "path": request.url.path,
        "status_code": status_code,
        "request_id": request.state.request_id,
        "client_ip": request.client.host if request.client else None,
        "user_agent": request.headers.get("user-agent"),
    }


def bearer_subject(request: Request) -> str:
    authorization = request.headers.get("authorization", "")
    scheme, _, token = authorization.partition(" ")
    if scheme.lower() != "bearer" or not token:
        return "anonymous"
    try:
        return str(request.app.state.token_service.verify(token).subject)
    except InvalidToken:
        return "anonymous"


def record_event(
    session_factory: SessionFactory,
    *,
    actor_id: str,
    action: str,
    resource_id: str,
    metadata: dict[str, Any],
) -> None:
    try:
        with session_scope(session_factory) as session:
            SqlAlchemyAuditSink(session).record(
                actor_id=actor_id,
                action=action,
                resource_id=resource_id,
                metadata=metadata,
            )
    except Exception:
        _LOGGER.warning("audit event write failed", exc_info=True)
