"""Serializable principal snapshots for durable background jobs."""

from __future__ import annotations

from typing import Any, Mapping

from xiaoying_quick.modules.identity.contracts import (
    AuthenticatedPrincipal,
    AuthType,
    Role,
)
from xiaoying_quick.shared.errors import ValidationFailed


def principal_to_snapshot(principal: AuthenticatedPrincipal) -> dict[str, Any]:
    return {
        "user_id": principal.user_id,
        "username": principal.username,
        "display_name": principal.display_name,
        "role": principal.role.value,
        "auth_type": principal.auth_type.value,
        "auth_info": dict(principal.auth_info),
    }


def principal_from_snapshot(value: Mapping[str, Any] | None) -> AuthenticatedPrincipal:
    if not isinstance(value, Mapping):
        raise ValidationFailed("principal snapshot is missing")
    try:
        auth_info = value.get("auth_info") or {}
        if not isinstance(auth_info, dict):
            raise ValueError("auth_info must be an object")
        return AuthenticatedPrincipal(
            user_id=str(value["user_id"]),
            username=str(value["username"]),
            display_name=str(value["display_name"]),
            role=Role(str(value["role"])),
            auth_type=AuthType(str(value.get("auth_type") or AuthType.ADMIN.value)),
            auth_info=dict(auth_info),
        )
    except (KeyError, TypeError, ValueError) as exc:
        raise ValidationFailed("principal snapshot is invalid") from exc
