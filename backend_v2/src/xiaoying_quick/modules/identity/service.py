"""Identity use cases independent of HTTP and persistence technology."""

from __future__ import annotations

import unicodedata
from datetime import datetime
from typing import Any

from xiaoying_quick.modules.identity.auth_identity import normalize_auth_identity
from xiaoying_quick.modules.identity.contracts import (
    AuthenticatedPrincipal,
    AuthType,
    Role,
    UserRecord,
)
from xiaoying_quick.modules.identity.ports import IdentityAuditSink, UserRepository
from xiaoying_quick.modules.identity.security import HMACTokenService, PasswordHasher
from xiaoying_quick.shared.clock import Clock, SystemClock
from xiaoying_quick.shared.errors import (
    AuthenticationFailed,
    Conflict,
    Forbidden,
    NotFound,
    ValidationFailed,
)
from xiaoying_quick.shared.ids import new_id


def normalize_username(username: str) -> tuple[str, str]:
    normalized = unicodedata.normalize("NFKC", username).strip()
    if not 1 <= len(normalized) <= 64:
        raise ValidationFailed("username must contain between 1 and 64 characters")
    if any(
        character.isspace() or unicodedata.category(character).startswith("C")
        for character in normalized
    ):
        raise ValidationFailed("username cannot contain whitespace or control characters")
    return normalized, normalized.casefold()


class IdentityService:
    def __init__(
        self,
        repository: UserRepository,
        password_hasher: PasswordHasher,
        token_service: HMACTokenService,
        *,
        clock: Clock | None = None,
        audit: IdentityAuditSink | None = None,
    ) -> None:
        self._repository = repository
        self._password_hasher = password_hasher
        self._token_service = token_service
        self._clock = clock or SystemClock()
        self._audit = audit

    def create_user(
        self,
        *,
        username: str,
        password: str,
        display_name: str | None = None,
        role: Role = Role.USER,
        auth_type: AuthType | str = AuthType.ADMIN,
        auth_info: dict[str, Any] | None = None,
    ) -> UserRecord:
        username, username_key = normalize_username(username)
        if self._repository.get_by_username_key(username_key):
            raise Conflict("username already exists")
        clean_display_name = unicodedata.normalize("NFKC", display_name or username).strip()
        if not 1 <= len(clean_display_name) <= 128:
            raise ValidationFailed("display_name must contain between 1 and 128 characters")
        try:
            normalized_type, normalized_info = normalize_auth_identity(auth_type, auth_info)
        except ValueError as exc:
            raise ValidationFailed(str(exc)) from exc
        user = UserRecord(
            id=new_id("usr"),
            username=username,
            username_key=username_key,
            display_name=clean_display_name,
            password_digest=self._password_hasher.hash(password),
            role=role,
            is_active=True,
            created_at=self._clock.now(),
            auth_type=normalized_type,
            auth_info=normalized_info,
        )
        return self._repository.add(user)

    def bootstrap_first_admin(
        self,
        *,
        username: str,
        password: str,
        display_name: str | None = None,
    ) -> UserRecord:
        if self._repository.count() > 0:
            raise Conflict("administrator already exists")
        return self.create_user(
            username=username,
            password=password,
            display_name=display_name,
            role=Role.ADMIN,
            auth_type=AuthType.ADMIN,
        )

    def get_by_username(self, username: str) -> UserRecord | None:
        _, username_key = normalize_username(username)
        return self._repository.get_by_username_key(username_key)

    def list_users(self, *, actor: AuthenticatedPrincipal) -> tuple[UserRecord, ...]:
        self._require_admin(actor)
        return self._repository.list_all()

    def update_auth_identity(
        self,
        *,
        actor: AuthenticatedPrincipal,
        user_id: str,
        auth_type: AuthType | str,
        auth_info: dict[str, Any] | None,
    ) -> UserRecord:
        self._require_admin(actor)
        try:
            normalized_type, normalized_info = normalize_auth_identity(auth_type, auth_info)
        except ValueError as exc:
            raise ValidationFailed(str(exc)) from exc
        updated = self._repository.update_auth_identity(
            user_id,
            normalized_type,
            normalized_info,
            updated_at=self._clock.now(),
        )
        if updated is None:
            raise NotFound("user not found")
        if self._audit is not None:
            self._audit.record(
                actor_id=actor.user_id,
                action="identity.auth_identity_updated",
                resource_id=user_id,
                metadata={
                    "auth_type": updated.auth_type.value,
                    "auth_info": updated.auth_info,
                },
            )
        return updated

    def update_role(self, *, actor: AuthenticatedPrincipal, user_id: str, role: Role) -> UserRecord:
        """改角色。不允许改自己：管理员把自己降级后就没人能再改回来。

        角色写在登录令牌里，用户重新登录后才生效。
        """

        self._require_admin(actor)
        if actor.user_id == user_id:
            raise ValidationFailed("不能修改自己的角色")
        updated = self._repository.update_role(user_id, role, updated_at=self._clock.now())
        if updated is None:
            raise NotFound("user not found")
        if self._audit is not None:
            self._audit.record(
                actor_id=actor.user_id,
                action="identity.role_updated",
                resource_id=user_id,
                metadata={"role": role.value},
            )
        return updated

    def deactivate_user(self, *, actor: AuthenticatedPrincipal, user_id: str) -> UserRecord:
        self._require_admin(actor)
        updated = self._repository.deactivate(user_id, updated_at=self._clock.now())
        if updated is None:
            raise NotFound("user not found")
        if self._audit is not None:
            self._audit.record(
                actor_id=actor.user_id,
                action="identity.user_deactivated",
                resource_id=user_id,
                metadata={},
            )
        return updated

    def authenticate(
        self, *, username: str, password: str
    ) -> tuple[str, UserRecord, datetime | None]:
        try:
            _, username_key = normalize_username(username)
        except ValidationFailed as exc:
            raise AuthenticationFailed("invalid username or password") from exc
        user = self._repository.get_by_username_key(username_key)
        if not user or not user.is_active:
            raise AuthenticationFailed("invalid username or password")
        if not self._password_hasher.verify(password, user.password_digest):
            raise AuthenticationFailed("invalid username or password")
        principal = self.principal_from_user(user)
        token, expires_at = self._token_service.issue(principal)
        return token, user, expires_at

    def issue_principal(
        self,
        principal: AuthenticatedPrincipal,
        *,
        expires_by: datetime | None = None,
    ) -> tuple[str, datetime | None]:
        return self._token_service.issue(principal, expires_by=expires_by, sso=True)

    def resolve_principal(self, token: str) -> AuthenticatedPrincipal:
        claims = self._token_service.verify(token)
        if claims.sso:
            return AuthenticatedPrincipal(
                user_id=claims.subject,
                username=claims.username,
                display_name=claims.display_name,
                role=claims.role,
                auth_type=claims.auth_type,
                auth_info=dict(claims.auth_info),
            )
        user = self._repository.get_by_id(claims.subject)
        if not user or not user.is_active:
            raise AuthenticationFailed("account is unavailable")
        return self.principal_from_user(user)

    @staticmethod
    def principal_from_user(user: UserRecord) -> AuthenticatedPrincipal:
        return AuthenticatedPrincipal(
            user_id=user.id,
            username=user.username,
            display_name=user.display_name,
            role=user.role,
            auth_type=user.auth_type,
            auth_info=dict(user.auth_info),
        )

    @staticmethod
    def _require_admin(actor: AuthenticatedPrincipal) -> None:
        if actor.role is not Role.ADMIN:
            raise Forbidden("only an administrator can manage accounts")
