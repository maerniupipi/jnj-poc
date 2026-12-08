"""Validation and normalization for simulated sales identities."""

from __future__ import annotations

import unicodedata
from collections.abc import Mapping
from typing import Any

from xiaoying_quick.modules.identity.contracts import AuthType

SALES_LEVELS = ("TS", "SAM", "RD")
_NON_SALES_FIELDS = ("teri_code", "ta", "prov")


def normalize_auth_identity(
    auth_type: AuthType | str,
    auth_info: Mapping[str, Any] | None,
) -> tuple[AuthType, dict[str, Any]]:
    """Return the persisted shape for one simulated identity."""

    try:
        kind = auth_type if isinstance(auth_type, AuthType) else AuthType(str(auth_type))
    except ValueError as exc:
        raise ValueError("auth_type is invalid") from exc

    if kind is AuthType.ADMIN:
        return AuthType.ADMIN, {}

    if not isinstance(auth_info, Mapping):
        raise ValueError("auth_info is required for a simulated identity")

    if kind is AuthType.SALES:
        level = _clean_text(auth_info.get("lvl"), "lvl", max_length=8).upper()
        if level not in SALES_LEVELS:
            raise ValueError("sales level must be TS, SAM, or RD")
        employee_id = _clean_text(auth_info.get("id"), "id", max_length=128)
        return AuthType.SALES, {"lvl": level, "id": employee_id}

    normalized: dict[str, Any] = {}
    for field in _NON_SALES_FIELDS:
        normalized[field] = _clean_values(auth_info.get(field), field)
    return AuthType.NON_SALES, normalized


def _clean_values(raw: Any, field: str) -> list[str]:
    if raw is None:
        return []
    if isinstance(raw, str):
        values = raw.split(",")
    elif isinstance(raw, (list, tuple)):
        values = list(raw)
    else:
        raise ValueError(f"{field} must be a list of strings")
    cleaned: list[str] = []
    for value in values:
        text = _clean_text(value, field, max_length=128, allow_empty=True)
        if text and text not in cleaned:
            cleaned.append(text)
    if len(cleaned) > 128:
        raise ValueError(f"{field} contains too many values")
    return cleaned


def _clean_text(raw: Any, field: str, *, max_length: int, allow_empty: bool = False) -> str:
    if not isinstance(raw, str):
        if raw is None and allow_empty:
            return ""
        raise ValueError(f"{field} must be a string")
    text = unicodedata.normalize("NFKC", raw).strip()
    if not text:
        if allow_empty:
            return ""
        raise ValueError(f"{field} is required")
    if len(text) > max_length:
        raise ValueError(f"{field} is too long")
    if any(unicodedata.category(character).startswith("C") for character in text):
        raise ValueError(f"{field} contains invalid characters")
    return text
