"""权限组仓库：组和成员一起读写，成员按整组替换。"""

from __future__ import annotations

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from xiaoying_quick.modules.data_permission import PermissionGroup

from ..models.data_permission import DataPermissionGroupModel, DataPermissionMemberModel


class SqlAlchemyDataPermissionRepository:
    def __init__(self, session: Session) -> None:
        self._session = session

    def _members(self, group_ids: list[str]) -> dict[str, list[str]]:
        if not group_ids:
            return {}
        rows = self._session.execute(
            select(DataPermissionMemberModel.group_id, DataPermissionMemberModel.user_id).where(
                DataPermissionMemberModel.group_id.in_(group_ids)
            )
        ).all()
        members: dict[str, list[str]] = {}
        for group_id, user_id in rows:
            members.setdefault(group_id, []).append(user_id)
        return members

    def _records(self, rows) -> list[PermissionGroup]:
        members = self._members([row.id for row in rows])
        return [
            PermissionGroup(
                id=row.id,
                name=row.name,
                description=row.description or "",
                all_data=bool(row.all_data),
                rules=tuple(row.rules or ()),
                member_ids=tuple(sorted(members.get(row.id, []))),
                created_at=row.created_at,
                updated_at=row.updated_at,
            )
            for row in rows
        ]

    def list_groups(self) -> list[PermissionGroup]:
        return self._records(self._session.scalars(select(DataPermissionGroupModel)).all())

    def get(self, group_id: str) -> PermissionGroup | None:
        row = self._session.get(DataPermissionGroupModel, group_id)
        return self._records([row])[0] if row is not None else None

    def name_exists(self, name: str, *, exclude_id: str | None = None) -> bool:
        statement = select(DataPermissionGroupModel.id).where(DataPermissionGroupModel.name == name)
        if exclude_id:
            statement = statement.where(DataPermissionGroupModel.id != exclude_id)
        return self._session.scalar(statement) is not None

    def save(self, group: PermissionGroup) -> None:
        row = self._session.get(DataPermissionGroupModel, group.id)
        if row is None:
            row = DataPermissionGroupModel(id=group.id, created_at=group.created_at)
            self._session.add(row)
        row.name = group.name
        row.description = group.description
        row.all_data = group.all_data
        row.rules = [dict(r) for r in group.rules]
        if group.updated_at is not None:
            row.updated_at = group.updated_at
        self._session.flush()
        self._session.execute(
            delete(DataPermissionMemberModel).where(DataPermissionMemberModel.group_id == group.id)
        )
        for user_id in group.member_ids:
            self._session.add(DataPermissionMemberModel(group_id=group.id, user_id=user_id))
        self._session.flush()

    def delete(self, group_id: str) -> None:
        self._session.execute(
            delete(DataPermissionMemberModel).where(DataPermissionMemberModel.group_id == group_id)
        )
        row = self._session.get(DataPermissionGroupModel, group_id)
        if row is not None:
            self._session.delete(row)
        self._session.flush()

    def groups_for_user(self, user_id: str) -> list[PermissionGroup]:
        ids = list(
            self._session.scalars(
                select(DataPermissionMemberModel.group_id).where(
                    DataPermissionMemberModel.user_id == user_id
                )
            ).all()
        )
        if not ids:
            return []
        rows = self._session.scalars(
            select(DataPermissionGroupModel).where(DataPermissionGroupModel.id.in_(ids))
        ).all()
        return self._records(rows)
