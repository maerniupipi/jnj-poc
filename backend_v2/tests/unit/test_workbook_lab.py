from __future__ import annotations

import pytest

from xiaoying_quick.infrastructure.chatbots import ChatbotStore
from xiaoying_quick.infrastructure.workbook_lab import WorkbookLab
from xiaoying_quick.shared.errors import ValidationFailed
from xiaoying_quick.application.agent_run.workbook_tool import comparison_sources
from xiaoying_quick.application.agent_run.tools import snapshot_query_table


@pytest.mark.parametrize(("question", "expected"), [
    ("实验室实际与工作簿计划对照", {"gilead", "xlsx"}),
    ("将工作簿的两张表关联，不用实验室", {"xlsx"}),
    ("比较业务库两个月的销售额，导出为 XLSX", set()),
    ("请解释什么是计划金额", set()),
])
def test_comparison_preserves_requested_input_sources(question, expected):
    assert comparison_sources(question) == expected


def test_joined_provenance_survives_export_and_resume_snapshots():
    row = {"columns": ["差额"], "rows": [[10]], "lab_provider": "xlsx", "lab_result_tables": ["lab_artifact_a"]}
    snapshot = snapshot_query_table(row)
    assert snapshot["sources"] == ["gilead", "xlsx"]
    assert snapshot_query_table(snapshot)["sources"] == snapshot["sources"]


def test_workbook_queries_use_only_bound_values_and_weighted_ratios(tmp_path):
    store = ChatbotStore(tmp_path / "chatbots.sqlite3")
    book = store.workbook("workbook_behavior_sample")
    lab = WorkbookLab([book], lambda: None, None, lambda *_: pytest.fail("cross-source query"))
    columns, rows, truncated, _ = lab.execute(
        'SELECT "区域", SUM("活跃用户"), SUM("转化用户")/SUM("活跃用户") '
        'FROM wb_behavior_sample WHERE "月份"=\'2026-09-01\' GROUP BY "区域"',
        100,
    )
    assert columns[0] == "区域" and len(rows) == 3 and not truncated
    south = next(row for row in rows if row[0] == "华南")
    expected = [
        row for row in book["sheets"][0]["rows"] if row[0] == "2026-09-01" and row[1] == "华南"
    ]
    assert south[1] == sum(row[4] for row in expected)
    assert south[2] == pytest.approx(
        sum(row[5] for row in expected) / sum(row[4] for row in expected)
    )
    assert lab.execute("SELECT * FROM wb_behavior_sample", 5)[2] is True
    assert lab.source_for("SELECT * FROM wb_behavior_sample")["lab_provider"] == "xlsx"
    assert lab.source_for("SELECT * FROM sales_target_ai4bi") == {}


@pytest.mark.parametrize(
    "sql",
    [
        "SELECT * FROM wb_other_chatbot",
        "SELECT * FROM sales_target_ai4bi",
        "SELECT * FROM sqlite_master",
        "SELECT 1",
        "ATTACH DATABASE '/tmp/other' AS other",
        "SELECT * FROM wb_behavior_sample; SELECT 2",
        "DELETE FROM wb_behavior_sample",
        "SELECT load_extension('x') FROM wb_behavior_sample",
    ],
)
def test_workbook_cannot_fall_back_to_another_source_or_write(tmp_path, sql):
    import sqlite3

    store = ChatbotStore(tmp_path / "chatbots.sqlite3")
    lab = WorkbookLab(
        [store.workbook("workbook_behavior_sample")],
        lambda: None,
        None,
        lambda *_: pytest.fail("cross-source query"),
    )
    with pytest.raises((ValidationFailed, sqlite3.DatabaseError)):
        lab.execute(sql, 10)


def test_join_current_workbook_with_verified_lab_result(tmp_path):
    store = ChatbotStore(tmp_path / "books.sqlite3")
    sample = store.workbook("workbook_behavior_sample")
    lab_table = "lab_artifact_verified"
    def load_result(requested):
        assert requested == {lab_table}
        return [{"table": lab_table, "columns": ["实际"], "rows": [[12]]}]

    lab = WorkbookLab([sample], lambda: None, None, None, lab_results=load_result)
    table = sample["sheets"][0]["table"]
    sql = f'SELECT MAX(l."实际") + COUNT(*) AS "合计" FROM "{table}" b CROSS JOIN {lab_table} l'
    assert lab.execute(sql, 10)[1] == [[12 + len(sample["sheets"][0]["rows"])]]
    assert lab.source_for(sql)["lab_result_tables"] == [lab_table]
    with pytest.raises(ValidationFailed):
        lab.execute(f'SELECT * FROM {lab_table}', 10)


def test_missing_lab_join_key_cannot_become_zero_actual(tmp_path):
    store = ChatbotStore(tmp_path / "books.sqlite3")
    sample = store.workbook("workbook_behavior_sample")
    table = sample["sheets"][0]["table"]
    results = [{"table": "lab_artifact_null", "columns": ["month", "amount"], "rows": [[None, 0]]}]
    lab = WorkbookLab([sample], lambda: None, None, None, lab_results=lambda tables: results)
    sql = f'SELECT COALESCE(l.amount, 0) FROM "{table}" b LEFT JOIN lab_artifact_null l ON l.month=b."月份"'
    with pytest.raises(ValidationFailed, match="没有有效值"):
        lab.execute(sql, 10)
