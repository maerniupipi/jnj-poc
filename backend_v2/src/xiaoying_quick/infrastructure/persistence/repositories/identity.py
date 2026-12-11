"""SQLAlchemy implementation of the identity repository port."""

from __future__ import annotations

from datetime import datetime
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from xiaoying_quick.infrastructure.persistence.models.identity import IdentityUserModel
from xiaoying_quick.infrastructure.persistence.session import optional_nested_transaction
from xiaoying_quick.modules.identity.contracts import AuthType, Role, UserRecord
from xiaoying_quick.shared.errors import Conflict


class SqlAlchemyUserRepository:
    def __init__(self, session: Session) -> None:
        self._session = session

    def count(self) -> int:
        return int(self._session.scalar(select(func.count()).select_from(IdentityUserModel)) or 0)

    def get_by_id(self, user_id: str) -> UserRecord | None:
        model = self._session.get(IdentityUserModel, user_id)
        return self._to_record(model) if model else None

    def get_by_username_key(self, username_key: str) -> UserRecord | None:
        model = self._session.scalar(
            select(IdentityUserModel).where(IdentityUserModel.username_key == username_key)
        )
        return self._to_record(model) if model else None

    def list_all(self) -> tuple[UserRecord, ...]:
        users = self._session.scalars(
            select(IdentityUserModel).order_by(IdentityUserModel.created_at.desc())
        ).all()
        return tuple(self._to_record(user) for user in users)

    def add(self, user: UserRecord) -> UserRecord:
        model = IdentityUserModel(
            id=user.id,
            username=user.username,
            username_key=user.username_key,
            display_name=user.display_name,
            password_digest=user.password_digest,
            role=user.role.value,
            auth_type=user.auth_type.value,
            auth_info=dict(user.auth_info) or None,
            is_active=user.is_active,
            created_at=user.created_at,
            updated_at=user.created_at,
        )
        try:
            with optional_nested_transaction(self._session):
                self._session.add(model)
                self._session.flush()
        except IntegrityError as exc:
            raise Conflict("username already exists") from exc
        return self._to_record(model)

    def update_auth_identity(
        self,
        user_id: str,
        auth_type: AuthType,
        auth_info: dict[str, Any],
        *,
        updated_at: datetime,
    ) -> UserRecord | None:
        model = self._session.get(IdentityUserModel, user_id)
        if model is None:
            return None
        model.auth_type = auth_type.value
        model.auth_info = dict(auth_info) or None
        model.updated_at = updated_at
        self._session.flush()
        return self._to_record(model)

    def update_role(self, user_id: str, role: Role, *, updated_at: datetime) -> UserRecord | None:
        model = self._session.get(IdentityUserModel, user_id)
        if model is None:
            return None
        model.role = role.value
        model.updated_at = updated_at
        self._session.flush()
        return self._to_record(model)

    def deactivate(self, user_id: str, *, updated_at: datetime) -> UserRecord | None:
        model = self._session.get(IdentityUserModel, user_id)
        if model is None:
            return None
        model.is_active = False
        model.updated_at = updated_at
        self._session.flush()
        return self._to_record(model)

    @staticmethod
    def _to_record(model: IdentityUserModel) -> UserRecord:
        return UserRecord(
            id=model.id,
            username=model.username,
            username_key=model.username_key,
            display_name=model.display_name,
            password_digest=model.password_digest,
            role=Role(model.role),
            is_active=model.is_active,
            created_at=model.created_at,
            auth_type=AuthType(model.auth_type or AuthType.ADMIN.value),
            auth_info=dict(model.auth_info or {}),
        )
