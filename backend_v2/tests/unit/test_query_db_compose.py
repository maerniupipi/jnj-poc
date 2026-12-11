"""query_db(compose=...)：子问题各自经语义层编译并验证，再拼成一条 SQL 一次执行。"""

from __future__ import annotations

import asyncio
import json
from dataclasses import dataclass

from semantic_fixtures import layer_raw, sqlite_db

from xiaoying_quick.application.agent_run.loop import _fact_text
from xiaoying_quick.application.agent_run.semantic_compose import COMPOSE_PARAMETER
from xiaoying_quick.application.agent_run.tools import build_query_db_tool
from xiaoying_quick.modules.agent import AgentToolContext
from xiaoying_quick.modules.semantic import parse_layer


@dataclass(frozen=True)
class _Executor:
    execute: object
    dialect: str = "sqlite"
    label: str = "测试库"


def _sqlite_execute():
    db = sqlite_db()
    # 三家医院的逐月序列（夹具的数据边界到 2026-03）：H9 逐月严格递增，H8 第二期回落，H7 第三期回落
    series = {"H9": [10, 20, 30], "H8": [40, 20, 30], "H7": [5, 6, 5]}
    for hospital, amounts in series.items():
        for month, amount in enumerate(amounts, start=1):
            db.execute(
                "INSERT INTO sales VALUES (?, 'P1', ?, 'EN', 'Non-VBP', ?, 0, 1, 1)",
                (f"2026-{month:02}", hospital, amount),
            )
    db.execute("CREATE TABLE hospital_name (customer_code TEXT, customer_name TEXT)")
    db.executemany(
        "INSERT INTO hospital_name VALUES (?, ?)",
        [("H9", "第九医院"), ("H8", "第八医院"), ("H7", "第七医院")],
    )

    def execute(sql: str, max_rows: int):
        cursor = db.execute(sql)
        columns = tuple(c[0] for c in cursor.description)
        rows = tuple(cursor.fetchall()[:max_rows])
        return columns, rows, False, 3

    return execute


def _context(*, layer=True, executor=True) -> AgentToolContext:
    parsed, _ = parse_layer(layer_raw())
    extras = {
        "lab_provider": "bootcamp",
        "lab_mock_enabled": False,
        "query_db": lambda sql, n: (_ for _ in ()).throw(AssertionError("不该走证据回放")),
    }
    if layer:
        extras["semantic_layer"] = (parsed, 7)
    if executor:
        extras["semantic_executor"] = _Executor(execute=_sqlite_execute())
    return AgentToolContext(
        run_id="run-1", session_id="s-1", actor_id="u-1", emit=lambda *_: None, extras=extras
    )


def _run(arguments, **kwargs):
    tool = build_query_db_tool(semantic=True)
    return asyncio.run(tool.executor(_context(**kwargs), arguments))


_MONTHLY = {
    "name": "monthly",
    "metrics": ["act"],
    "dimensions": ["hospital", "month"],
    "time": {"start": "2026-01", "end": "2026-03"},
}
_YTD = {
    "name": "ytd",
    "metrics": ["act"],
    "dimensions": ["hospital"],
    "time": {"window": "ytd", "anchor": "2026-03"},
}


def test_parts_are_joined_by_outer_sql_and_run_once() -> None:
    result = _run(
        {
            "compose": {
                "parts": [_MONTHLY, _YTD],
                "sql": "SELECT ytd.hospital, ytd.act FROM monthly "
                "JOIN ytd ON ytd.hospital = monthly.hospital WHERE monthly.month = '2026-03' "
                "ORDER BY ytd.act",
            }
        }
    )
    assert result.ok, result.output
    assert result.output.startswith("语义层 v7 拼接查询：2 个子查询")
    assert "结果集：monthly(hospital, month, act)；ytd(hospital, act)" in result.output
    payload = result.payload
    assert payload["lab_provider"] == "semantic"
    sql = payload["sql"]
    assert sql.count("WITH ") == 1 and " sub_1_q0 AS " in sql and " sub_2_q0 AS " in sql
    assert "monthly AS (" in sql and "ytd AS (" in sql
    assert payload["semantic"]["compose"]["result_sets"][0] == {
        "name": "monthly",
        "columns": ["hospital", "month", "act"],
    }
    assert payload["semantic"]["metrics"] == ["act"]
    assert [tuple(row) for row in payload["rows"]] == [
        ("H4", 0.0),
        ("H7", 16.0),
        ("H9", 60.0),
        ("H8", 90.0),
        ("H3", 300.0),
    ]


def test_consecutive_growth_template_pick_hospitals_and_feed_the_next_step() -> None:
    result = _run(
        {
            "compose": {
                "parts": [_MONTHLY],
                "templates": [
                    {
                        "name": "growing",
                        "use": "consecutive_growth",
                        "input": "monthly",
                        "entity": "hospital",
                        "period": "month",
                        "value": "act",
                        "periods": ["2026-01", "2026-02", "2026-03"],
                    }
                ],
                "sql": "SELECT hospital FROM growing ORDER BY hospital",
            }
        }
    )
    assert result.ok, result.output
    assert [row[0] for row in result.payload["rows"]] == ["H9"]
    assert "growing(hospital)" in result.output


def test_share_template_adds_ratio_within_partition() -> None:
    result = _run(
        {
            "compose": {
                "parts": [_MONTHLY],
                "templates": [
                    {"name": "sized", "use": "share", "input": "monthly", "value": "act",
                     "partition_by": ["month"]}
                ],
                "sql": "SELECT hospital, month, act_share FROM sized WHERE month = '2026-01' ORDER BY hospital",
            }
        }
    )
    assert result.ok, result.output
    rows = result.payload["rows"]
    assert abs(sum(row[2] for row in rows) - 1) < 1e-9
    assert all(0 < row[2] < 1 for row in rows)


def test_lab_truth_sql_joins_in_as_a_result_set() -> None:
    result = _run(
        {
            "compose": {
                "parts": [_YTD],
                "sql_parts": [
                    {"name": "names", "sql": "SELECT customer_code AS hospital, customer_name FROM hospital_name"}
                ],
                "sql": "SELECT names.customer_name, ytd.act FROM ytd "
                "JOIN names ON names.hospital = ytd.hospital ORDER BY ytd.act",
            }
        }
    )
    assert result.ok, result.output
    assert [tuple(row) for row in result.payload["rows"]] == [
        ("第七医院", 16.0),
        ("第九医院", 60.0),
        ("第八医院", 90.0),
    ]


def test_outer_sql_cannot_reach_base_tables_directly() -> None:
    result = _run({"compose": {"parts": [_MONTHLY], "sql": "SELECT * FROM sales"}})
    assert not result.ok
    assert "未定义的表：sales" in result.output
    assert "只能引用结果集" in result.output
    assert result.payload["semantic_error"]["kind"] == "compose"


def test_outer_sql_may_define_its_own_ctes() -> None:
    result = _run(
        {
            "compose": {
                "parts": [_MONTHLY],
                "sql": "WITH latest AS (SELECT hospital, act FROM monthly WHERE month = '2026-03') "
                "SELECT hospital FROM latest WHERE act >= 30 ORDER BY hospital",
            }
        }
    )
    assert result.ok, result.output
    assert [row[0] for row in result.payload["rows"]] == ["H3", "H8", "H9"]
    assert result.payload["sql"].count("WITH ") == 1


def test_failing_part_is_named_and_nothing_is_executed_as_a_whole() -> None:
    bad = {"compose": {"parts": [_MONTHLY], "sql_parts": [{"name": "bad", "sql": "SELECT nope FROM sales"}],
                       "sql": "SELECT 1"}}
    result = _run(bad)
    assert not result.ok
    assert "子查询 bad 在数据源上执行失败" in result.output
    assert result.payload["semantic_error"]["part"] == "bad"
    assert "rows" not in result.payload


def test_outer_sql_column_mistake_reports_available_columns() -> None:
    result = _run({"compose": {"parts": [_MONTHLY], "sql": "SELECT hospital, revenue FROM monthly"}})
    assert not result.ok
    assert "SQL 执行失败" in result.output
    assert "可用列：monthly(hospital, month, act)" in result.output


def test_template_mistakes_point_at_the_columns() -> None:
    wrong_column = {"compose": {"parts": [_MONTHLY], "templates": [
        {"name": "g", "use": "consecutive_growth", "input": "monthly", "entity": "hospital",
         "period": "month", "value": "revenue", "periods": ["2026-01", "2026-02"]}], "sql": "SELECT 1"}}
    assert "列 revenue 不在结果集 monthly 中" in _run(wrong_column).output
    one_period = {"compose": {"parts": [_MONTHLY], "templates": [
        {"name": "g", "use": "consecutive_growth", "input": "monthly", "entity": "hospital",
         "period": "month", "value": "act", "periods": ["2026-01"]}], "sql": "SELECT 1"}}
    assert "至少给两期" in _run(one_period).output
    unknown_input = {"compose": {"parts": [_MONTHLY], "templates": [
        {"name": "g", "use": "share", "input": "nope", "value": "act"}], "sql": "SELECT 1"}}
    assert "不是已定义的结果集：'nope'" in _run(unknown_input).output


def test_out_of_scope_part_can_be_answered_separately() -> None:
    part = {"name": "robots", "metrics": ["Robotics 手术量"]}
    result = _run({"compose": {"parts": [part], "sql": "SELECT 1"}})
    assert not result.ok
    assert "子问题 robots" in result.output
    assert "sql_parts" in result.output and "单独回答" in result.output


def test_compose_is_exclusive_with_other_modes_and_needs_the_semantic_layer() -> None:
    both = {"compose": {"sql": "SELECT 1"}, "semantic": {"metrics": ["act"]}}
    assert "不能与 sql / semantic 同时使用" in _run(both).output
    assert "不能与 sql / semantic 同时使用" in _run({"sql": "SELECT 1", "compose": {"sql": "SELECT 1"}}).output
    assert "未启用" in _run({"compose": {"parts": [_MONTHLY], "sql": "SELECT 1"}}, layer=False).output
    assert "直连数据源" in _run({"compose": {"parts": [_MONTHLY], "sql": "SELECT 1"}}, executor=False).output
    assert "缺少最外层 sql" in _run({"compose": {"parts": [_MONTHLY]}}).output


def test_bad_names_are_rejected() -> None:
    dup = {"compose": {"parts": [_MONTHLY, _YTD, dict(_YTD)], "sql": "SELECT 1"}}
    assert "重复" in _run(dup).output
    reserved = {"compose": {"parts": [dict(_MONTHLY, name="sub_1_q0")], "sql": "SELECT 1"}}
    assert "不能以 sub_ 开头" in _run(reserved).output
    untitled = {"compose": {"parts": [_MONTHLY], "sql_parts": [{"sql": "SELECT 1"}], "sql": "SELECT 1"}}
    assert "每一项都要有 name" in _run(untitled).output


def test_compose_is_exposed_only_with_the_semantic_layer_and_keeps_payload_contract() -> None:
    on = build_query_db_tool(semantic=True).parameters
    off = build_query_db_tool().parameters
    assert set(on["properties"]) == {"semantic", "compose", "sql"} and "required" not in on
    assert "compose" not in off["properties"] and off["required"] == ["sql"]
    assert set(COMPOSE_PARAMETER["properties"]) == {"parts", "sql_parts", "templates", "sql"}
    assert COMPOSE_PARAMETER["properties"]["templates"]["items"]["properties"]["use"]["enum"] == [
        "consecutive_growth",
        "share",
    ]
    result = _run({"compose": {"parts": [_MONTHLY], "sql": "SELECT hospital, act FROM monthly LIMIT 1"}})
    semantic = result.payload["semantic"]
    assert semantic["version"] == 7 and semantic["query"]["compose"]["sql"].startswith("SELECT")
    text = _fact_text(json.dumps({"compose": {}}), result.payload)
    assert "语义层 v7：指标 实际销售额，窗口 2026-01 至 2026-03" in text
