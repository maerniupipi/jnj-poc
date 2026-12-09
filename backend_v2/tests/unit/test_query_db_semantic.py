"""query_db(semantic=...)：编译后走直连执行器，结果仍是一条 query_db 记录。"""

from __future__ import annotations

import asyncio
import json
from dataclasses import dataclass
from pathlib import Path

from semantic_fixtures import layer_raw, sqlite_db

from xiaoying_quick.application.agent_run.assembly import build_primitive_tools
from xiaoying_quick.application.agent_run.loop import _fact_text
from xiaoying_quick.application.agent_run.tools import build_query_db_tool
from xiaoying_quick.modules.agent import AgentToolContext
from xiaoying_quick.modules.labs.knowledge_pack import pack_from_documents
from xiaoying_quick.modules.semantic import parse_layer


@dataclass(frozen=True)
class _Executor:
    execute: object
    dialect: str = "sqlite"
    label: str = "测试库"


def _sqlite_execute():
    db = sqlite_db()

    def execute(sql: str, max_rows: int):
        cursor = db.execute(sql)
        columns = tuple(c[0] for c in cursor.description)
        rows = tuple(cursor.fetchall()[:max_rows])
        return columns, rows, False, 3

    return execute


def _context(*, layer=True, executor=True, lab_provider="bootcamp", replay=None) -> AgentToolContext:
    parsed, _ = parse_layer(layer_raw())
    extras = {
        "lab_provider": lab_provider,
        "lab_mock_enabled": False,
        # Bootcamp 模式下 query_db 依赖是证据回放，语义查询不能走它
        "query_db": replay or (lambda sql, n: (_ for _ in ()).throw(AssertionError("不该走证据回放"))),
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


def test_semantic_query_executes_directly() -> None:
    result = _run(
        {
            "semantic": {
                "metrics": ["达成率", "实际销售额"],
                "dimensions": ["BU"],
                "time": {"window": "ytd", "anchor": "2026-03"},
            }
        }
    )
    assert result.ok, result.output
    assert result.output.startswith("语义层 v7 编译并直连执行（测试库）")
    assert "Bootcamp" not in result.output
    payload = result.payload
    assert payload["lab_provider"] == "semantic"
    assert payload["semantic"]["version"] == 7
    assert payload["semantic"]["metrics"] == ["achi", "act"]
    assert payload["semantic"]["labels"]["achi"] == "达成率"
    assert payload["columns"] == ["bu", "achi", "act"]
    assert "WITH q0 AS" in payload["sql"]
    by_bu = {row[0]: row for row in payload["rows"]}
    assert by_bu["BIO"][2] == 350


def test_unknown_metric_returns_candidates() -> None:
    result = _run({"semantic": {"metrics": ["达成"]}})
    assert not result.ok
    assert "候选：achi" in result.output
    assert result.payload["semantic_error"]["kind"] == "unknown"


def test_out_of_scope_points_to_lab_fallback() -> None:
    result = _run({"semantic": {"metrics": ["Robotics 手术量"]}})
    assert not result.ok
    assert "本次未走语义层" in result.output


def test_disabled_and_missing_executor() -> None:
    assert "未启用" in _run({"semantic": {"metrics": ["act"]}}, layer=False).output
    assert "直连数据源" in _run({"semantic": {"metrics": ["act"]}}, executor=False).output


def test_sql_and_semantic_are_exclusive() -> None:
    result = _run({"sql": "SELECT 1", "semantic": {"metrics": ["act"]}})
    assert not result.ok and "二选一" in result.output


def test_plain_sql_still_uses_original_dependency() -> None:
    calls = []

    def replay(sql, n):
        calls.append(sql)
        return ("x",), ((1,),), False, 1

    result = _run({"sql": "SELECT 1 AS x"}, replay=replay)
    assert result.ok and calls == ["SELECT 1 AS x"]


def test_parameters_expose_semantic_only_when_enabled() -> None:
    on = build_query_db_tool(semantic=True).parameters
    off = build_query_db_tool().parameters
    assert "semantic" in on["properties"] and "required" not in on
    assert "semantic" not in off["properties"] and off["required"] == ["sql"]
    primitives = build_primitive_tools(lab_ids=(), knowledge_root=Path("."), semantic_enabled=True)
    assert "semantic" in primitives["query_db"].parameters["properties"]


def test_fact_text_for_semantic_payload() -> None:
    result = _run({"semantic": {"metrics": ["act"], "time": {"window": "ytd", "anchor": "2026-03"}}})
    text = _fact_text(json.dumps({"semantic": {}}), result.payload)
    assert "语义层 v7：指标 实际销售额，窗口 2026-01 至 2026-03" in text


def test_knowledge_pack_uses_semantic_layer(tmp_path) -> None:
    parsed, _ = parse_layer(layer_raw())
    prompts = pack_from_documents(
        knowledge_root=tmp_path, lab_id="actual", query="BIO 的完成率", semantic_layer=parsed
    )
    assert "完成率: 达成率" in prompts["loop_prompt_1"]
    assert prompts["loop_prompt_4"].startswith("达成率：实际销售额 / NULLIF(计划销售额, 0)")


def test_event_preview_keeps_semantic_fields() -> None:
    from xiaoying_quick.application.agent_run.loop import _event_preview

    result = _run({"semantic": {"metrics": ["act"], "time": {"window": "ytd", "anchor": "2026-03"}}})
    preview = _event_preview(result.payload)
    assert preview["semantic"]["version"] == 7
    assert preview["semantic"]["labels"]["act"] == "实际销售额"
    assert preview["lab_provider"] == "semantic"


def test_lab_features_come_from_semantic_layer() -> None:
    from xiaoying_quick.application.agent_run.semantic_exec import semantic_lab_features

    parsed, _ = parse_layer(layer_raw())
    features = semantic_lab_features(parsed, "BIO 达成率")
    assert "达成率" in features["kpis"] and "去年同期销售额" not in features["kpis"]
    assert features["Actual_Prompt"].startswith("达成率：")
