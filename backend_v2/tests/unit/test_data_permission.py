"""行级数据权限：范围解析、权限组服务、query_db 两条取数路径的强制执行。"""

from __future__ import annotations

import asyncio
import itertools
import sqlite3
from dataclasses import dataclass

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from xiaoying_quick.application.agent_run.tools import build_query_db_tool
from xiaoying_quick.application.analysis_access import access_stamp, register_scope_provider
from xiaoying_quick.infrastructure.persistence.base import Base
from xiaoying_quick.infrastructure.persistence.models.data_permission import (
    DataPermissionGroupModel,
    DataPermissionMemberModel,
)
from xiaoying_quick.infrastructure.persistence.repositories.data_permission import (
    SqlAlchemyDataPermissionRepository,
)
from xiaoying_quick.modules.agent import AgentToolContext
from xiaoying_quick.modules.data_permission import (
    DataPermissionService,
    PermissionGroup,
    scope_from_groups,
)
from xiaoying_quick.modules.identity.contracts import AuthenticatedPrincipal, Role
from xiaoying_quick.modules.semantic import ScopeGrant, ScopeRule, SemanticScope, parse_layer
from xiaoying_quick.shared.errors import Conflict, ValidationFailed

# ---------------------------------------------------------------- 范围解析


def _group(name, *, all_data=False, rules=()):
    return PermissionGroup(id=name, name=name, all_data=all_data, rules=tuple(rules))


ORG_RULE = {"dimension": "org", "op": "in", "values": ["10101"]}


def test_admin_roles_are_unrestricted() -> None:
    assert scope_from_groups(Role.ADMIN, []) is None
    assert scope_from_groups(Role.DATA_SOURCE_ADMIN, []) is None


def test_user_without_groups_is_denied() -> None:
    scope = scope_from_groups(Role.USER, [])
    assert scope is not None and scope.denied


def test_all_data_group_lifts_restriction() -> None:
    assert scope_from_groups(Role.USER, [_group("a", rules=[ORG_RULE]), _group("b", all_data=True)]) is None


def test_groups_become_unioned_grants_and_empty_groups_grant_nothing() -> None:
    scope = scope_from_groups(
        Role.KNOWLEDGE_REVIEWER,
        [_group("华东", rules=[ORG_RULE]), _group("空组"),
         _group("华西", rules=[{"dimension": "org", "op": "prefix", "values": ["102"]}])],
    )
    assert [g.label for g in scope.grants] == ["华东", "华西"]
    assert scope.grants[1].rules[0] == ScopeRule("org", "prefix", ("102",))


# ---------------------------------------------------------------- 服务 + 仓库


@pytest.fixture
def service():
    engine = create_engine("sqlite://")
    Base.metadata.create_all(
        engine, tables=[DataPermissionGroupModel.__table__, DataPermissionMemberModel.__table__]
    )
    with Session(engine) as session:
        counter = itertools.count(1)
        yield DataPermissionService(SqlAlchemyDataPermissionRepository(session), lambda: f"g{next(counter)}")


def test_service_crud_and_membership(service: DataPermissionService) -> None:
    east = service.create(name="华东一区", rules=[ORG_RULE], member_ids=["u1", "u2", "u1"])
    assert east.member_ids == ("u1", "u2")
    service.create(name="经理", rules=[{"dimension": "org", "op": "prefix", "values": ["101", " "]}],
                   member_ids=["u1"])
    scope = service.scope_for("u1", Role.USER)
    assert {g.label for g in scope.grants} == {"华东一区", "经理"}
    assert service.scope_for("u3", Role.USER).denied
    service.update(east.id, member_ids=["u2"], name="华东 1 区")
    assert [g.label for g in service.scope_for("u1", Role.USER).grants] == ["经理"]
    assert service.get(east.id).name == "华东 1 区"
    service.delete(east.id)
    assert service.scope_for("u2", Role.USER).denied


def test_service_validation(service: DataPermissionService) -> None:
    service.create(name="A", rules=[ORG_RULE])
    with pytest.raises(Conflict):
        service.create(name="A")
    with pytest.raises(ValidationFailed):
        service.create(name="B", rules=[{"dimension": "org", "op": "like", "values": ["1"]}])
    with pytest.raises(ValidationFailed):
        service.create(name=" ")


def test_access_stamp_changes_only_for_restricted_users() -> None:
    principal = AuthenticatedPrincipal(user_id="u1", username="u1", display_name="u1", role=Role.USER)
    bot = {"id": "ddi", "lab_ids": []}
    try:
        register_scope_provider(None)
        baseline = access_stamp(principal, bot, [])
        register_scope_provider(lambda p: "all")
        assert access_stamp(principal, bot, []) == baseline
        register_scope_provider(lambda p: "abc")
        restricted = access_stamp(principal, bot, [])
        register_scope_provider(lambda p: "def")
        assert restricted != baseline != access_stamp(principal, bot, [])
    finally:
        register_scope_provider(None)


# ---------------------------------------------------------------- query_db 强制执行

LAYER, _ = parse_layer({
    "data_boundaries": {"sales": "2026-02"},
    "models": [
        {"id": "sales", "label": "销售", "table": "sales", "time": {"expr": "{t}.ym"},
         "measures": [{"id": "amt", "agg": "sum", "expr": "{t}.amt"}]},
        {"id": "nts", "label": "NTS", "table": "nts", "time": {"expr": "{t}.ym"},
         "measures": [{"id": "nts", "agg": "sum", "expr": "{t}.nts"}]},
    ],
    "dimensions": [{"id": "org", "label": "组织", "bindings": {"sales": {"expr": "{t}.org_id"}}}],
    "metrics": [
        {"id": "act", "type": "simple", "label": "实际", "model": "sales", "measure": "amt"},
        {"id": "nts", "type": "simple", "label": "NTS", "model": "nts", "measure": "nts"},
    ],
})
ORG_SCOPE = SemanticScope(grants=(ScopeGrant(rules=(ScopeRule("org", "in", ("10101",)),), label="华东"),))


def _executor():
    db = sqlite3.connect(":memory:", check_same_thread=False)
    db.executescript(
        "CREATE TABLE sales (ym TEXT, org_id TEXT, amt REAL);"
        "INSERT INTO sales VALUES ('2026-01','10101',100),('2026-01','10201',900);"
        "CREATE TABLE nts (ym TEXT, nts REAL); INSERT INTO nts VALUES ('2026-01', 5);"
    )

    def execute(sql, max_rows):
        cur = db.execute(sql)
        return tuple(c[0] for c in cur.description), tuple(cur.fetchall()[:max_rows]), False, 1

    return execute


@dataclass(frozen=True)
class _Exec:
    execute: object
    dialect: str = "sqlite"
    label: str = "测试库"


def _run(arguments, *, scope, provider="local", layer=True, semantic=True):
    execute = _executor()
    extras = {
        "lab_provider": provider,
        "lab_mock_enabled": False,
        "query_db": execute,
        "semantic_layer": (LAYER, 3) if layer else None,
        "semantic_executor": _Exec(execute=execute),
        "data_scope": scope,
    }
    context = AgentToolContext(run_id="r", session_id="s", actor_id="u", emit=lambda *_: None, extras=extras)
    return asyncio.run(build_query_db_tool(semantic=semantic).executor(context, arguments))


SEMANTIC_ACT = {"semantic": {"metrics": ["act"], "time": {"window": "ytd", "anchor": "2026-02"}}}


def test_semantic_path_is_filtered_and_audited() -> None:
    result = _run(SEMANTIC_ACT, scope=ORG_SCOPE)
    assert result.ok, result.output
    assert result.payload["rows"] == [[100.0]]
    assert result.payload["data_scope"]["mode"] == "restricted"
    assert "已按数据范围过滤" in result.output
    assert _run(SEMANTIC_ACT, scope=None).payload["rows"] == [[1000.0]]


def test_semantic_forbidden_has_no_fallback_hint() -> None:
    result = _run({"semantic": {"metrics": ["nts"], "time": {"anchor": "2026-02"}}}, scope=ORG_SCOPE)
    assert not result.ok
    assert "数据范围限制" in result.output and "不要改用其他方式取数" in result.output
    assert "实验室" not in result.output


def test_direct_sql_is_rewritten_for_restricted_user() -> None:
    result = _run({"sql": "SELECT SUM(amt) AS total FROM sales"}, scope=ORG_SCOPE, semantic=False)
    assert result.ok, result.output
    assert result.payload["rows"] == [[100.0]]
    assert "org_id IN ('10101')" in result.payload["sql"]
    assert result.payload["data_scope"]["groups"] == ["华东"]


def test_direct_sql_on_unscoped_fact_table_is_refused() -> None:
    result = _run({"sql": "SELECT SUM(nts) FROM nts"}, scope=ORG_SCOPE, semantic=False)
    assert not result.ok and "NTS" in result.output


def test_bootcamp_sql_is_refused_for_restricted_user() -> None:
    result = _run({"sql": "SELECT SUM(amt) FROM sales"}, scope=ORG_SCOPE, provider="bootcamp", semantic=False)
    assert not result.ok and "只能通过语义层查询" in result.output


def test_denied_user_cannot_query_at_all() -> None:
    denied = SemanticScope(grants=())
    assert "尚未获得数据范围授权" in _run({"sql": "SELECT 1"}, scope=denied, semantic=False).output
    assert "尚未获得数据范围授权" in _run(SEMANTIC_ACT, scope=denied).output


def test_restricted_sql_without_semantic_layer_is_refused() -> None:
    result = _run({"sql": "SELECT SUM(amt) FROM sales"}, scope=ORG_SCOPE, layer=False, semantic=False)
    assert not result.ok and "需要已发布的语义层" in result.output


def test_unrestricted_sql_untouched() -> None:
    result = _run({"sql": "SELECT SUM(amt) AS total FROM sales"}, scope=None, semantic=False)
    assert result.payload["rows"] == [[1000.0]] and "data_scope" not in result.payload


def test_public_model_is_labelled_as_unfiltered() -> None:
    import dataclasses

    public_layer = dataclasses.replace(
        LAYER, models=tuple(dataclasses.replace(m, public=m.id == "nts") for m in LAYER.models)
    )
    execute = _executor()
    extras = {
        "lab_provider": "local", "lab_mock_enabled": False, "query_db": execute,
        "semantic_layer": (public_layer, 3), "semantic_executor": _Exec(execute=execute), "data_scope": ORG_SCOPE,
    }
    context = AgentToolContext(run_id="r", session_id="s", actor_id="u", emit=lambda *_: None, extras=extras)
    run = lambda args: asyncio.run(build_query_db_tool(semantic=True).executor(context, args))  # noqa: E731

    only_public = run({"semantic": {"metrics": ["nts"], "time": {"window": "ytd", "anchor": "2026-02"}}})
    assert only_public.ok, only_public.output
    assert only_public.payload["rows"] == [[5.0]]
    # 只有公开数据时不能说「已按数据范围过滤」，要说明是全量
    assert "已按数据范围过滤" not in only_public.output
    assert "「NTS」是公开数据" in only_public.output and "全量" in only_public.output
    assert only_public.payload["data_scope"]["public_models"] == ["NTS"]

    mixed = run({"semantic": {"metrics": ["act", "nts"], "time": {"window": "ytd", "anchor": "2026-02"}}})
    assert mixed.ok, mixed.output
    assert "已按数据范围过滤" in mixed.output and "「NTS」是公开数据" in mixed.output


def test_scope_prompt_mentions_public_data() -> None:
    import dataclasses

    from xiaoying_quick.application.data_scope import scope_prompt

    public_layer = dataclasses.replace(
        LAYER, models=tuple(dataclasses.replace(m, public=m.id == "nts") for m in LAYER.models)
    )
    denied = scope_prompt(SemanticScope(grants=()), public_layer)
    # 没有权限组也能查公开数据，其他的照样拒绝
    assert "只能查询公开数据" in denied and "NTS" in denied and "不要调用 query_db" not in denied
    assert "不要调用 query_db" in scope_prompt(SemanticScope(grants=()), LAYER)
    restricted = scope_prompt(ORG_SCOPE, public_layer)
    assert "NTS" in restricted and "全量" in restricted
    assert "全量" not in scope_prompt(ORG_SCOPE, LAYER)
