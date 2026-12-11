"""权限组的维护，以及「这个用户能看哪些行」的解析。

有效范围的规则：
- 管理员、数据源管理员不受限；
- 任一所属组开了「全部数据」不受限；
- 否则每个有规则的组是一条授权，组与组之间 OR、组内规则 AND；
- 没有任何有效授权 = 无权限（一行都不能看）。宁可少给，不能多给。
"""

from __future__ import annotations

from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass, field, replace
from datetime import datetime, timezone
from typing import Any, Protocol

from xiaoying_quick.modules.identity import Role
from xiaoying_quick.modules.semantic import ScopeGrant, ScopeRule, SemanticScope
from xiaoying_quick.shared.errors import Conflict, NotFound, ValidationFailed

UNRESTRICTED_ROLES = frozenset({Role.ADMIN, Role.DATA_SOURCE_ADMIN})
RULE_OPS = frozenset({"in", "prefix"})
MAX_VALUES = 2000


@dataclass(frozen=True)
class PermissionGroup:
    id: str
    name: str
    description: str = ""
    all_data: bool = False
    rules: tuple[Mapping[str, Any], ...] = ()
    member_ids: tuple[str, ...] = ()
    created_at: datetime | None = None
    updated_at: datetime | None = None

    def public(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "name": self.name,
            "description": self.description,
            "all_data": self.all_data,
            "rules": [dict(r) for r in self.rules],
            "member_ids": list(self.member_ids),
            "updated_at": self.updated_at.isoformat() if self.updated_at else None,
        }


class PermissionGroupRepository(Protocol):
    def list_groups(self) -> list[PermissionGroup]: ...

    def get(self, group_id: str) -> PermissionGroup | None: ...

    def name_exists(self, name: str, *, exclude_id: str | None = None) -> bool: ...

    def save(self, group: PermissionGroup) -> None: ...

    def delete(self, group_id: str) -> None: ...

    def groups_for_user(self, user_id: str) -> list[PermissionGroup]: ...


def clean_rules(raw: Any) -> tuple[dict[str, Any], ...]:
    if raw is None:
        return ()
    if not isinstance(raw, list):
        raise ValidationFailed("rules 必须是数组")
    rules = []
    for item in raw:
        if not isinstance(item, Mapping):
            raise ValidationFailed("每条规则须形如 {dimension, op, values}")
        dimension = str(item.get("dimension") or "").strip()
        op = str(item.get("op") or "in").strip()
        values = item.get("values") or []
        if not dimension:
            raise ValidationFailed("规则缺少 dimension")
        if op not in RULE_OPS:
            raise ValidationFailed(f"规则 op「{op}」不支持，可选 in / prefix")
        if not isinstance(values, list):
            raise ValidationFailed("规则 values 必须是数组")
        cleaned = list(dict.fromkeys(str(v).strip() for v in values if str(v).strip()))
        if len(cleaned) > MAX_VALUES:
            raise ValidationFailed(f"单条规则最多 {MAX_VALUES} 个取值")
        rules.append({"dimension": dimension, "op": op, "values": cleaned})
    return tuple(rules)


def scope_from_groups(role: Role, groups: Iterable[PermissionGroup]) -> SemanticScope | None:
    """None = 不受限；grants 为空 = 无权限。"""

    if role in UNRESTRICTED_ROLES:
        return None
    grants = []
    for group in sorted(groups, key=lambda g: g.name):
        if group.all_data:
            return None
        rules = tuple(
            ScopeRule(str(r["dimension"]), str(r.get("op") or "in"), tuple(r.get("values") or ()))
            for r in group.rules
        )
        if rules:
            grants.append(ScopeGrant(rules=rules, label=group.name))
    return SemanticScope(grants=tuple(grants))


class DataPermissionService:
    def __init__(
        self,
        repository: PermissionGroupRepository,
        new_id: Callable[[], str],
        clock: Callable[[], datetime] | None = None,
    ) -> None:
        self._repository = repository
        self._new_id = new_id
        self._clock = clock or (lambda: datetime.now(timezone.utc))

    def list_groups(self) -> list[PermissionGroup]:
        return sorted(self._repository.list_groups(), key=lambda g: g.name)

    def get(self, group_id: str) -> PermissionGroup:
        group = self._repository.get(group_id)
        if group is None:
            raise NotFound("权限组不存在")
        return group

    def create(
        self,
        *,
        name: str,
        description: str = "",
        all_data: bool = False,
        rules: Any = None,
        member_ids: Sequence[str] = (),
    ) -> PermissionGroup:
        name = name.strip()
        if not name:
            raise ValidationFailed("请填写权限组名称")
        if self._repository.name_exists(name):
            raise Conflict(f"已有同名权限组「{name}」")
        now = self._clock()
        group = PermissionGroup(
            id=self._new_id(),
            name=name,
            description=description.strip(),
            all_data=all_data,
            rules=clean_rules(rules),
            member_ids=tuple(dict.fromkeys(member_ids)),
            created_at=now,
            updated_at=now,
        )
        self._repository.save(group)
        return group

    def update(self, group_id: str, **changes: Any) -> PermissionGroup:
        group = self.get(group_id)
        if "name" in changes:
            name = str(changes["name"] or "").strip()
            if not name:
                raise ValidationFailed("请填写权限组名称")
            if self._repository.name_exists(name, exclude_id=group_id):
                raise Conflict(f"已有同名权限组「{name}」")
            changes["name"] = name
        if "rules" in changes:
            changes["rules"] = clean_rules(changes["rules"])
        if "member_ids" in changes:
            changes["member_ids"] = tuple(dict.fromkeys(changes["member_ids"] or ()))
        if "description" in changes:
            changes["description"] = str(changes["description"] or "").strip()
        updated = replace(group, **changes, updated_at=self._clock())
        self._repository.save(updated)
        return updated

    def delete(self, group_id: str) -> None:
        self.get(group_id)
        self._repository.delete(group_id)

    def groups_for_user(self, user_id: str) -> list[PermissionGroup]:
        return self._repository.groups_for_user(user_id)

    def scope_for(self, user_id: str, role: Role) -> SemanticScope | None:
        if role in UNRESTRICTED_ROLES:
            return None
        return scope_from_groups(role, self._repository.groups_for_user(user_id))
