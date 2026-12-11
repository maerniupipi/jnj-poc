"""行级数据范围：编译注入与直连 SQL 改写，都在 SQLite 上真跑核对数值。"""

from __future__ import annotations

import sqlite3

import pytest

from xiaoying_quick.modules.semantic import (
    ScopeDenied,
    ScopeGrant,
    ScopeRule,
    SemanticScope,
    compile_query,
    parse_layer,
    resolve_query,
    rewrite_sql_with_scope,
)

LAYER = {
    "dialect": "mysql",
    "data_boundaries": {"sales": "2026-02", "plan": "2026-02", "lt": "2026-02"},
    "models": [
        {"id": "sales", "label": "销售", "table": "sales", "time": {"expr": "{t}.ym"},
         "joins": [{"id": "org_dim", "table": "org_dim", "on": "{org_dim}.org_id = {t}.org_id"}],
         "measures": [{"id": "amt", "agg": "sum", "expr": "{t}.amt"},
                      {"id": "qty", "agg": "sum", "expr": "{t}.qty"}]},
        {"id": "plan", "label": "计划", "table": "plan", "time": {"expr": "{t}.ym"},
         "measures": [{"id": "bp", "agg": "sum", "expr": "{t}.bp"}]},
        {"id": "lt", "label": "LT 整体", "table": "lt", "time": {"expr": "{t}.ym"},
         "measures": [{"id": "lt", "agg": "sum", "expr": "{t}.lt"}]},
        {"id": "nts", "label": "NTS", "table": "nts", "time": {"expr": "{t}.ym"},
         "measures": [{"id": "nts", "agg": "sum", "expr": "{t}.nts"}]},
    ],
    "dimensions": [
        {"id": "org", "label": "组织", "bindings": {
            "sales": {"expr": "{t}.org_id"}, "plan": {"expr": "{t}.org_id"}}},
        {"id": "region", "label": "大区", "bindings": {"sales": {"expr": "{org_dim}.region"}}},
    ],
    "metrics": [
        {"id": "act", "type": "simple", "label": "实际", "model": "sales", "measure": "amt"},
        {"id": "bp", "type": "simple", "label": "计划", "model": "plan", "measure": "bp"},
        {"id": "achi", "type": "derived", "label": "达成率", "expr": "{act} / NULLIF({bp}, 0)"},
        {"id": "lt", "type": "simple", "label": "LT", "model": "lt", "measure": "lt"},
        {"id": "nts", "type": "simple", "label": "NTS", "model": "nts", "measure": "nts"},
        {"id": "avg_price", "type": "template", "label": "均价", "model": "sales", "dimensions": ["org"],
         "sql": "SELECT {{dims_select}}SUM({{t}}.amt) / NULLIF(SUM({{t}}.qty), 0) AS `avg_price` "
                "FROM sales {{t}} {{joins}} WHERE {{t}}.ym BETWEEN {{time_start}} AND {{time_end}} "
                "{{filters}} {{group_by}}"},
        {"id": "no_filter_tpl", "type": "template", "label": "无过滤模板", "model": "sales",
         "sql": "SELECT SUM({{t}}.amt) AS `no_filter_tpl` FROM sales {{t}} "
                "WHERE {{t}}.ym BETWEEN {{time_start}} AND {{time_end}}"},
    ],
}


def _db() -> sqlite3.Connection:
    db = sqlite3.connect(":memory:")
    db.executescript(
        """
        CREATE TABLE org_dim (org_id TEXT, region TEXT);
        INSERT INTO org_dim VALUES ('10101', '东'), ('10102', '东'), ('10201', '西');
        CREATE TABLE sales (ym TEXT, org_id TEXT, amt REAL, qty REAL);
        INSERT INTO sales VALUES ('2026-01','10101',100,10),('2026-02','10101',50,5),
          ('2026-01','10102',200,10),('2026-02','10201',400,40);
        CREATE TABLE plan (ym TEXT, org_id TEXT, bp REAL);
        INSERT INTO plan VALUES ('2026-01','10101',100),('2026-02','10101',100),
          ('2026-01','10102',100),('2026-02','10201',500);
        CREATE TABLE lt (ym TEXT, lt REAL);
        INSERT INTO lt VALUES ('2026-01', 1000), ('2026-02', 1000);
        CREATE TABLE nts (ym TEXT, nts REAL);
        INSERT INTO nts VALUES ('2026-01', 9), ('2026-02', 9);
        """
    )
    return db


def _layer(public=()):
    raw = {**LAYER, "models": [dict(m, public=m["id"] in public) for m in LAYER["models"]]}
    layer, errors = parse_layer(raw)
    assert errors == []
    return layer


def _scope(*grants):
    return SemanticScope(grants=tuple(
        ScopeGrant(rules=tuple(ScopeRule(d, op, tuple(v)) for d, op, v in g)) for g in grants))


ORG_10101 = _scope([("org", "in", ["10101"])])
YTD = {"window": "ytd", "anchor": "2026-02"}


def _run(payload, scope, public=()):
    layer = _layer(public)
    compiled = compile_query(layer, resolve_query(layer, payload), dialect="sqlite", scope=scope)
    cur = _db().execute(compiled.sql)
    cols = [c[0] for c in cur.description]
    return [dict(zip(cols, r)) for r in cur.fetchall()]


def test_unrestricted_sees_everything() -> None:
    assert _run({"metrics": ["act"], "time": YTD}, None) == [{"act": 750}]


def test_org_scope_filters_every_subquery() -> None:
    rows = _run({"metrics": ["act", "bp", "achi"], "time": YTD}, ORG_10101)
    assert rows == [{"act": 150, "bp": 200, "achi": pytest.approx(0.75)}]


def test_prefix_scope_covers_children() -> None:
    manager = _scope([("org", "prefix", ["101"])])
    assert _run({"metrics": ["act"], "time": YTD}, manager) == [{"act": 350}]


def test_grants_are_unioned() -> None:
    two = _scope([("org", "in", ["10101"])], [("org", "in", ["10201"])])
    rows = _run({"metrics": ["act"], "dimensions": ["org"], "time": YTD}, two)
    assert {r["org"]: r["act"] for r in rows} == {"10101": 150, "10201": 400}


def test_rules_in_one_grant_are_anded_and_joins_follow() -> None:
    east_10102 = _scope([("org", "prefix", ["10"]), ("region", "in", ["东"])])
    assert _run({"metrics": ["act"], "time": YTD}, east_10102) == [{"act": 350}]


def test_template_gets_scope_through_filters_slot() -> None:
    rows = _run({"metrics": ["avg_price"], "time": YTD}, ORG_10101)
    assert rows == [{"avg_price": pytest.approx(10.0)}]


def test_template_without_filters_slot_is_refused() -> None:
    with pytest.raises(ScopeDenied, match="filters"):
        _run({"metrics": ["no_filter_tpl"], "time": YTD}, ORG_10101)


def test_model_without_scope_dimension_is_refused_unless_public() -> None:
    with pytest.raises(ScopeDenied) as info:
        _run({"metrics": ["nts"], "time": YTD}, ORG_10101)
    assert info.value.kind == "forbidden" and "NTS" in info.value.message
    assert _run({"metrics": ["lt"], "time": YTD}, ORG_10101, public=("lt",)) == [{"lt": 2000}]


def test_grant_with_unbound_dimension_does_not_leak() -> None:
    # 大区只绑定在销售表上，计划表套不上这条授权 → 拒绝而不是放出全量计划
    east = _scope([("region", "in", ["东"])])
    with pytest.raises(ScopeDenied, match="计划"):
        _run({"metrics": ["achi"], "time": YTD}, east)


def test_no_grants_means_no_data() -> None:
    with pytest.raises(ScopeDenied, match="尚未获得数据范围授权"):
        _run({"metrics": ["act"], "time": YTD}, SemanticScope(grants=()))
    # 公开数据对无权限用户也放行
    assert _run({"metrics": ["lt"], "time": YTD}, SemanticScope(grants=()), public=("lt",)) == [{"lt": 2000}]


def test_scope_describe_and_fingerprint() -> None:
    a = _scope([("org", "in", ["10102", "10101"])])
    b = _scope([("org", "in", ["10101", "10102"])])
    assert a.fingerprint() == b.fingerprint() != ORG_10101.fingerprint()
    assert "组织属于「10102、10101」" in a.describe(lambda d: {"org": "组织"}[d])
    assert SemanticScope(grants=()).describe() == "无数据权限"


# ---------------------------------------------------------------- 直连 SQL 改写


def _rewrite_run(sql, scope, public=()):
    layer = _layer(public)
    rewritten = rewrite_sql_with_scope(sql, layer, scope, dialect="sqlite")
    return rewritten, _db().execute(rewritten).fetchall()


def test_rewrite_plain_and_aliased_tables() -> None:
    sql, rows = _rewrite_run("SELECT SUM(amt) FROM sales", ORG_10101)
    assert rows == [(150,)] and "org_id IN ('10101')" in sql
    _, rows = _rewrite_run("SELECT SUM(s.amt) FROM sales s JOIN org_dim d ON d.org_id = s.org_id", ORG_10101)
    assert rows == [(150,)]


def test_rewrite_keeps_table_qualified_columns_working() -> None:
    _, rows = _rewrite_run("SELECT SUM(sales.amt) FROM sales WHERE sales.ym = '2026-01'", ORG_10101)
    assert rows == [(100,)]


def test_rewrite_handles_subqueries_and_ignores_cte_names() -> None:
    sql = ("WITH sales_cte AS (SELECT org_id, SUM(amt) a FROM sales GROUP BY org_id) "
           "SELECT SUM(a) FROM sales_cte WHERE org_id IN (SELECT org_id FROM plan)")
    _, rows = _rewrite_run(sql, ORG_10101)
    assert rows == [(150,)]


def test_rewrite_refuses_fact_table_without_scope_column() -> None:
    with pytest.raises(ScopeDenied, match="NTS"):
        _rewrite_run("SELECT SUM(nts) FROM nts", ORG_10101)
    _, rows = _rewrite_run("SELECT SUM(lt) FROM lt", ORG_10101, public=("lt",))
    assert rows == [(2000,)]


def test_rewrite_leaves_non_fact_tables_and_unrestricted_alone() -> None:
    sql, rows = _rewrite_run("SELECT COUNT(*) FROM org_dim", ORG_10101)
    assert rows == [(3,)] and "WHERE" not in sql
    assert rewrite_sql_with_scope("SELECT 1 FROM sales", _layer(), None) == "SELECT 1 FROM sales"


def test_rewrite_refuses_join_based_binding() -> None:
    # 大区绑定要经过关联表，直连改写不支持，按套不上处理
    with pytest.raises(ScopeDenied):
        _rewrite_run("SELECT SUM(amt) FROM sales", _scope([("region", "in", ["东"])]))


def test_same_dimension_rules_in_one_grant_are_ored() -> None:
    # 指定组织 10201 + 前缀 1010（覆盖 10101、10102）同组：应是并集
    mixed = _scope([("org", "in", ["10201"]), ("org", "prefix", ["1010"])])
    assert _run({"metrics": ["act"], "time": YTD}, mixed) == [{"act": 750}]
    narrow = _scope([("org", "in", ["10201"]), ("org", "prefix", ["1010"]), ("region", "in", ["东"])])
    # 再叠加一个不同维度（大区=东）就是交集：10101、10102
    assert _run({"metrics": ["act"], "time": YTD}, narrow) == [{"act": 350}]


def test_rewrite_refuses_cte_named_like_a_fact_table() -> None:
    # CTE 和事实表同名时，里面的真表会被误认成 CTE 而漏掉范围条件，只能整条拒绝
    with pytest.raises(ScopeDenied, match="同名"):
        _rewrite_run("WITH sales AS (SELECT * FROM sales) SELECT SUM(amt) FROM sales", ORG_10101)
