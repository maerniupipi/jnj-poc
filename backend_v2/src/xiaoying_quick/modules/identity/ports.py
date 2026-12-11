"""Ports owned by the identity module."""

from __future__ import annotations

from datetime import datetime
from typing import Any, Protocol

from xiaoying_quick.modules.identity.contracts import AuthType, Role, UserRecord


class UserRepository(Protocol):
    def count(self) -> int: ...

    def get_by_id(self, user_id: str) -> UserRecord | None: ...

    def get_by_username_key(self, username_key: str) -> UserRecord | None: ...

    def list_all(self) -> tuple[UserRecord, ...]: ...

    def add(self, user: UserRecord) -> UserRecord: ...

    def update_auth_identity(
        self,
        user_id: str,
        auth_type: AuthType,
        auth_info: dict[str, Any],
        *,
        updated_at: datetime,
    ) -> UserRecord | None: ...

    def update_role(self, user_id: str, role: Role, *, updated_at: datetime) -> UserRecord | None: ...

    def deactivate(self, user_id: str, *, updated_at: datetime) -> UserRecord | None: ...


class IdentityAuditSink(Protocol):
    def record(
        self,
        *,
        actor_id: str,
        action: str,
        resource_id: str,
        metadata: dict[str, object],
    ) -> None: ...
