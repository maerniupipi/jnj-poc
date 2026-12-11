"""拼接查询也要套上行级数据范围：子问题、手写结果集、外层 SQL 三条入口都不能绕过。"""

from __future__ import annotations

import asyncio

from test_query_db_compose import _YTD, _context

from xiaoying_quick.application.agent_run.tools import build_query_db_tool
from xiaoying_quick.modules.semantic import ScopeGrant, ScopeRule, SemanticScope

ONLY_H9 = SemanticScope(grants=(ScopeGrant(rules=(ScopeRule("hospital", "in", ("H9",)),), label="只看 H9"),))


def _run(arguments, scope):
    context = _context()
    context._extras["data_scope"] = scope
    tool = build_query_db_tool(semantic=True)
    return asyncio.run(tool.executor(context, arguments))


def test_parts_are_compiled_with_the_scope() -> None:
    result = _run({"compose": {"parts": [_YTD], "sql": "SELECT hospital, act FROM ytd ORDER BY hospital"}}, ONLY_H9)
    assert result.ok, result.output
    assert [tuple(row) for row in result.payload["rows"]] == [("H9", 60.0)]
    assert "已按数据范围过滤" in result.output
    assert result.payload["data_scope"]["mode"] == "restricted"


def test_unrestricted_compose_is_unchanged() -> None:
    result = _run({"compose": {"parts": [_YTD], "sql": "SELECT hospital FROM ytd"}}, None)
    assert result.ok, result.output
    assert len(result.payload["rows"]) > 1
    assert "已按数据范围过滤" not in result.output


def test_sql_parts_are_rewritten_to_the_scope() -> None:
    result = _run(
        {"compose": {
            "sql_parts": [{"name": "raw", "sql": "SELECT customer_code, SUM(amount) AS amt FROM sales GROUP BY customer_code"}],
            "sql": "SELECT customer_code FROM raw ORDER BY customer_code",
        }},
        ONLY_H9,
    )
    assert result.ok, result.output
    assert [tuple(row) for row in result.payload["rows"]] == [("H9",)]


def test_cte_shadowing_a_fact_table_is_refused() -> None:
    # 起一个和业务表同名的 CTE，想让改写把里面的真表当成 CTE 跳过
    shadow = "WITH sales AS (SELECT * FROM sales) SELECT customer_code FROM sales"
    result = _run({"compose": {"sql_parts": [{"name": "raw", "sql": shadow}], "sql": "SELECT * FROM raw"}}, ONLY_H9)
    assert not result.ok
    assert result.payload["semantic_error"]["kind"] == "forbidden"
    outer = _run(
        {"compose": {"parts": [_YTD], "sql": "WITH sales AS (SELECT * FROM sales) SELECT * FROM ytd"}},
        ONLY_H9,
    )
    assert not outer.ok


def test_no_grants_refuses_compose() -> None:
    result = _run({"compose": {"parts": [_YTD], "sql": "SELECT * FROM ytd"}}, SemanticScope(grants=()))
    assert not result.ok
    assert result.payload["semantic_error"]["kind"] == "forbidden"
    assert "数据范围限制" in result.output
