"""按当前用户解析行级数据范围，供问答链路、历史结果复用和看板分享使用。"""

from __future__ import annotations

from collections.abc import Iterable
from typing import Any

from sqlalchemy.orm import Session

from xiaoying_quick.infrastructure.persistence.repositories.data_permission import (
    SqlAlchemyDataPermissionRepository,
)
from xiaoying_quick.modules.data_permission import DataPermissionService
from xiaoying_quick.modules.semantic import SemanticLayer, SemanticScope
from xiaoying_quick.shared.ids import new_id


def permission_service(database: Session) -> DataPermissionService:
    return DataPermissionService(SqlAlchemyDataPermissionRepository(database), lambda: new_id("perm"))


def resolve_scope(database: Session, principal: Any) -> SemanticScope | None:
    """None = 不受限；grants 为空 = 无权限。"""

    if principal is None:
        return None
    return permission_service(database).scope_for(principal.user_id, principal.role)


def scope_fingerprint(scope: SemanticScope | None) -> str:
    if scope is None:
        return "all"
    return "deny" if scope.denied else scope.fingerprint()


def scope_note(
    scope: SemanticScope | None, layer: SemanticLayer | None, model_ids: Iterable[str]
) -> tuple[str, list[str]]:
    """给结果头部的一句说明，以及其中公开数据模型的名称。

    公开数据不按范围过滤；只写「已按数据范围过滤」会让人把全国数当成自己辖区的数。
    """

    if scope is None or layer is None:
        return "", []
    public, filtered = [], []
    for model_id in dict.fromkeys(model_ids):
        model = layer.model(model_id)
        if model is None:
            continue
        (public if model.public else filtered).append(model.label or model.id)
    parts = []
    if filtered or not public:
        parts.append(f"已按数据范围过滤（{scope_summary(scope, layer)['description']}）。")
    if public:
        parts.append(
            f"其中「{'、'.join(public)}」是公开数据，不按数据范围过滤，为全量数字，回答时请向用户说明。"
        )
    return "".join(parts), public


def scope_summary(scope: SemanticScope | None, layer: SemanticLayer | None = None) -> dict[str, Any]:
    """写进 query_db payload 的审计信息：这次查询按什么范围算的。"""

    if scope is None:
        return {"mode": "all", "description": "不受限"}

    def label(dimension_id: str) -> str:
        dimension = layer.dimension(dimension_id) if layer else None
        return dimension.label if dimension else dimension_id

    return {
        "mode": "deny" if scope.denied else "restricted",
        "fingerprint": scope_fingerprint(scope),
        "groups": [g.label for g in scope.grants],
        "description": scope.describe(label),
    }


def scope_prompt(scope: SemanticScope | None, layer: SemanticLayer | None = None) -> str:
    if scope is None:
        return ""
    # 公开数据不按范围过滤：没有权限组的账号也能查，受限账号查到的是全量
    public = [m.label or m.id for m in (layer.models if layer else ()) if m.public]
    public_text = "、".join(public)
    if scope.denied:
        if not public:
            return (
                "\n\n## 数据范围\n当前账号**尚未获得数据范围授权**，不能查询任何业务数据。"
                "遇到取数问题，直接告诉用户需要管理员在「数据权限」中分配范围，不要调用 query_db。"
            )
        return (
            "\n\n## 数据范围（系统强制执行）\n当前账号**尚未获得数据范围授权**，"
            f"只能查询公开数据：{public_text}（全量数字，不分组织）。"
            "问到其他业务数据时，系统会拒绝，如实告诉用户需要管理员在「数据权限」中分配范围，不要尝试绕过。"
        )
    summary = scope_summary(scope, layer)
    public_note = (
        f"例外：{public_text} 是公开数据，不按范围过滤，查到的是全量，回答时说明这一点，不要说成用户自己范围内的数。"
        if public else ""
    )
    return (
        "\n\n## 数据范围（系统强制执行）\n"
        f"当前账号只能看到：{summary['description']}。"
        "所有查数结果都已由系统按此范围过滤，回答取数类问题时注明「以下为你数据范围内的数据」。"
        f"{public_note}"
        "不要尝试绕过；语义层返回「forbidden」（该数据无法按你的范围过滤）时，如实告知用户，"
        "并建议联系管理员，不要改走其他取数方式。"
    )


def scope_for_user_id(database: Session, user_id: str) -> SemanticScope | None:
    from xiaoying_quick.infrastructure.persistence.repositories.identity import (
        SqlAlchemyUserRepository,
    )

    user = SqlAlchemyUserRepository(database).get_by_id(user_id)
    if user is None:
        return SemanticScope(grants=())
    return permission_service(database).scope_for(user.id, user.role)


def share_blockers(database: Session, owner_id: str, member_ids: list[str]) -> list[str]:
    """看板分享的是创建者查出来的数据快照：被分享人范围不受限或与创建者完全相同才放行。"""

    owner_fp = scope_fingerprint(scope_for_user_id(database, owner_id))
    return [
        member_id
        for member_id in member_ids
        if (fp := scope_fingerprint(scope_for_user_id(database, member_id))) not in ("all", owner_fp)
    ]
