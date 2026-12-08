"""Public identity contracts."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from typing import Any

from xiaoying_quick.shared.compat import StrEnum


class Role(StrEnum):
    USER = "user"
    ADMIN = "admin"
    DATA_SOURCE_ADMIN = "data_source_admin"
    KNOWLEDGE_REVIEWER = "knowledge_reviewer"

    def grants(self, required: Role) -> bool:
        return self is Role.ADMIN or self is required


class AuthType(StrEnum):
    ADMIN = "admin"
    SALES = "sales"
    NON_SALES = "non-sales"


@dataclass(frozen=True)
class UserRecord:
    id: str
    username: str
    username_key: str
    display_name: str
    password_digest: str
    role: Role
    is_active: bool
    created_at: datetime
    auth_type: AuthType = AuthType.ADMIN
    auth_info: dict[str, Any] = field(default_factory=dict, repr=False)


@dataclass(frozen=True)
class AuthenticatedPrincipal:
    user_id: str
    username: str
    display_name: str
    role: Role
    auth_type: AuthType = AuthType.ADMIN
    auth_info: dict[str, Any] = field(default_factory=dict, repr=False)

    def has_role(self, required: Role) -> bool:
        return self.role.grants(required)


@dataclass(frozen=True)
class TokenClaims:
    subject: str
    username: str
    role: Role
    display_name: str
    auth_type: AuthType
    auth_info: dict[str, Any]
    sso: bool
    issued_at: datetime
    expires_at: datetime | None
    token_id: str
