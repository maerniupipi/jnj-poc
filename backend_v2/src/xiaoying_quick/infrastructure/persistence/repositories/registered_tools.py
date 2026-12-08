"""SQLAlchemy persistence for administrator-registered tools."""

from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..models.registered_tools import RegisteredToolModel


class SqlAlchemyRegisteredToolRepository:
    def __init__(self, session: Session) -> None:
        self._session = session

    def list_all(self) -> tuple[RegisteredToolModel, ...]:
        return tuple(
            self._session.scalars(
                select(RegisteredToolModel).where(
                    RegisteredToolModel.is_deleted.is_(False)
                )
            ).all()
        )

    def get_by_name(self, name: str) -> RegisteredToolModel | None:
        return self._session.scalar(
            select(RegisteredToolModel).where(
                RegisteredToolModel.name == name,
                RegisteredToolModel.is_deleted.is_(False),
            )
        )

    def name_exists(self, name: str, *, exclude_id: str | None = None) -> bool:
        statement = select(RegisteredToolModel.id).where(RegisteredToolModel.name == name)
        if exclude_id:
            statement = statement.where(RegisteredToolModel.id != exclude_id)
        return self._session.scalar(statement) is not None

    def add(self, model: RegisteredToolModel) -> RegisteredToolModel:
        self._session.add(model)
        self._session.flush()
        return model

    def save(self, model: RegisteredToolModel) -> RegisteredToolModel:
        self._session.add(model)
        self._session.flush()
        return model
