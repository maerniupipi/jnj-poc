"""行级数据权限管理 API：权限组、成员、用户有效范围预览、可选的组织编码。仅管理员。"""

from __future__ import annotations

import re
from collections.abc import Iterable
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Depends, Request, status
from pydantic import BaseModel, ConfigDict, Field

from xiaoying_quick.api.dependencies import DbSession, require_roles
from xiaoying_quick.application.data_scope import permission_service, resolve_scope, scope_summary
from xiaoying_quick.bootstrap.container import build_semantic_executor
from xiaoying_quick.infrastructure.persistence.repositories.identity import SqlAlchemyUserRepository
from xiaoying_quick.modules.identity.contracts import AuthenticatedPrincipal, Role
from xiaoying_quick.shared.errors import NotFound

from .semantic import semantic_service

router = APIRouter(prefix="/api/v2/admin/data-permissions", tags=["data-permissions"])
AdminPrincipal = Annotated[AuthenticatedPrincipal, Depends(require_roles(Role.ADMIN))]
_SIMPLE_COLUMN = re.compile(r"^\{t\}\.([A-Za-z_][A-Za-z0-9_]*)$")
_MAX_OPTIONS = 2000


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class RuleInput(_Strict):
    dimension: str = Field(min_length=1, max_length=64)
    op: Literal["in", "prefix"] = "in"
    values: list[str] = Field(default_factory=list, max_length=_MAX_OPTIONS)


class GroupInput(_Strict):
    name: str = Field(min_length=1, max_length=128)
    description: str = Field(default="", max_length=1000)
    all_data: bool = False
    rules: list[RuleInput] = Field(default_factory=list, max_length=20)
    member_ids: list[str] = Field(default_factory=list, max_length=5000)


def _published_layer(database):
    published = semantic_service(database).published_layer()
    return published[0] if published else None


@router.get("/groups")
def list_groups(database: DbSession, _admin: AdminPrincipal) -> dict[str, Any]:
    return {"items": [g.public() for g in permission_service(database).list_groups()]}


@router.post("/groups", status_code=status.HTTP_201_CREATED)
def create_group(body: GroupInput, database: DbSession, _admin: AdminPrincipal) -> dict[str, Any]:
    group = permission_service(database).create(
        name=body.name,
        description=body.description,
        all_data=body.all_data,
        rules=[r.model_dump() for r in body.rules],
        member_ids=body.member_ids,
    )
    return {"item": group.public()}


@router.put("/groups/{group_id}")
def update_group(
    group_id: str, body: GroupInput, database: DbSession, _admin: AdminPrincipal
) -> dict[str, Any]:
    group = permission_service(database).update(
        group_id,
        name=body.name,
        description=body.description,
        all_data=body.all_data,
        rules=[r.model_dump() for r in body.rules],
        member_ids=body.member_ids,
    )
    return {"item": group.public()}


@router.delete("/groups/{group_id}")
def delete_group(group_id: str, database: DbSession, _admin: AdminPrincipal) -> dict[str, Any]:
    permission_service(database).delete(group_id)
    return {"ok": True}


@router.get("/users/{user_id}/scope")
def user_scope(user_id: str, database: DbSession, _admin: AdminPrincipal) -> dict[str, Any]:
    user = SqlAlchemyUserRepository(database).get_by_id(user_id)
    if user is None:
        raise NotFound("用户不存在")
    principal = AuthenticatedPrincipal(
        user_id=user.id, username=user.username, display_name=user.display_name, role=user.role
    )
    scope = resolve_scope(database, principal)
    groups = permission_service(database).groups_for_user(user_id)
    reason = (
        "管理员 / 数据源管理员不受数据范围限制"
        if user.role in (Role.ADMIN, Role.DATA_SOURCE_ADMIN)
        else "所属权限组开启了「全部数据」"
        if scope is None
        else "没有加入任何有规则的权限组"
        if scope.denied
        else ""
    )
    return {
        "user": {"id": user.id, "username": user.username, "display_name": user.display_name,
                 "role": user.role.value},
        "groups": [{"id": g.id, "name": g.name, "all_data": g.all_data} for g in groups],
        "scope": scope_summary(scope, _published_layer(database)),
        "reason": reason,
    }


@router.get("/dimensions")
def rule_dimensions(database: DbSession, _admin: AdminPrincipal) -> dict[str, Any]:
    """可用于权限规则的维度：语义层里绑定了模型的维度，并标出覆盖了哪些模型、哪些模型套不上。"""

    layer = _published_layer(database)
    if layer is None:
        return {"items": [], "note": "语义层尚未发布"}
    items = []
    for dimension in layer.dimensions:
        if not dimension.bindings:
            continue
        bound = [m for m in layer.models if m.id in dimension.bindings]
        unbound = [m for m in layer.models if m.id not in dimension.bindings]
        items.append({
            "id": dimension.id,
            "label": dimension.label,
            "models": [{"id": m.id, "label": m.label} for m in bound],
            "uncovered_models": [
                {"id": m.id, "label": m.label, "public": m.public} for m in unbound
            ],
        })
    return {"items": items}


def merge_option_rows(
    values: dict[str, dict[str, Any]], rows: Iterable[tuple[Any, Any]], value_map: dict[str, str]
) -> None:
    """业务库读到的是表内原始代码（如 EN），按 value_map 归回业务取值（BIO）再累加行数。

    少了这一步，界面会把 EN 和 BIO 并列列出；管理员勾了 EN，规则在存 BIO 的表上一行都匹配不到。
    映射之外的代码原样列出，不丢数据。
    """
    inverse = {raw: business for business, raw in (value_map or {}).items()}
    for raw, count in rows:
        key = inverse.get(str(raw), str(raw))
        entry = values.setdefault(key, {"value": key, "label": "", "rows": None})
        entry["rows"] = (entry["rows"] or 0) + int(count)


@router.get("/options")
def dimension_options(
    request: Request, database: DbSession, _admin: AdminPrincipal, dimension: str = "org"
) -> dict[str, Any]:
    """规则可选的取值：先用语义层里列举的取值，再从业务库读实际出现过的值。"""

    layer = _published_layer(database)
    target = layer.dimension(dimension) if layer else None
    if target is None:
        raise NotFound(f"语义层里没有维度 {dimension}")
    values: dict[str, dict[str, Any]] = {
        v.value: {"value": v.value, "label": v.label or "", "rows": None} for v in target.values
    }
    note = ""
    executor = build_semantic_executor(request.app, database)
    column = None
    value_map: dict[str, str] = {}
    for model in layer.models:
        binding = target.bindings.get(model.id)
        match = _SIMPLE_COLUMN.match(binding.expr) if binding else None
        if match:
            column = (model.table, match.group(1))
            value_map = dict(binding.value_map or {})
            break
    if executor is None:
        note = "未配置业务库直连，只列出语义层里登记的取值"
    elif column is None:
        note = "该维度没有简单列绑定，无法从业务库读取取值"
    else:
        table, col = column
        sql = (
            f"SELECT {col} AS v, COUNT(*) AS n FROM {table} WHERE {col} IS NOT NULL "
            f"GROUP BY {col} ORDER BY {col} LIMIT {_MAX_OPTIONS}"
        )
        try:
            _, rows, _, _ = executor.execute(sql, _MAX_OPTIONS)
            merge_option_rows(values, rows, value_map)
        except Exception as exc:  # noqa: BLE001 — 读不到就只给语义层里的取值
            note = f"读取业务库取值失败：{str(exc)[:200]}"
    return {"dimension": {"id": target.id, "label": target.label}, "items": list(values.values()), "note": note}
