"""lab_query：一步问实验室并执行。不经过子智能体循环，候选依次尝试，权限拒绝不兜底。"""

from __future__ import annotations

import asyncio
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import AsyncMock

from xiaoying_quick.application.agent_run.tools import build_lab_query_tool
from xiaoying_quick.modules.agent import AgentToolContext
from xiaoying_quick.modules.labs.contracts import (
    CandidateSQL,
    LabContractError,
    LabContractErrorCode,
)
from xiaoying_quick.modules.semantic import ScopeGrant, ScopeRule, SemanticScope

SELECT = "SELECT customer_name FROM dim_hospital WHERE customer_code IN ('MDMC9000037')"


def _candidate(no: int, sql: str) -> CandidateSQL:
    return CandidateSQL(
        atom_id=f"atom-{no}", lab_id="actual", query="q", sql=sql, candidate_no=no,
        narrative="按医院主数据取名称", session_id="lab-sess-1",
    )


def _lab(*candidates: CandidateSQL, error: Exception | None = None) -> AsyncMock:
    lab = AsyncMock(return_value=list(candidates))
    if error is not None:
        lab.side_effect = error
    lab.generate_sql = lab
    return lab


class _Query:
    def __init__(self, fail_on: str | None = None, empty: bool = False) -> None:
        self.calls: list[str] = []
        self.fail_on = fail_on
        self.empty = empty

    def __call__(self, sql: str, max_rows: int):
        self.calls.append(sql)
        if self.fail_on and self.fail_on in sql:
            raise RuntimeError("Unknown column 'x'")
        if self.empty:
            return [], [], False, 5
        return ["customer_name"], [["模拟医院37"]], False, 12


def _context(lab: AsyncMock, query: _Query, **extra) -> AgentToolContext:
    return AgentToolContext(
        run_id="run-1", session_id="session-1", actor_id="user-1",
        emit=lambda event_type, payload: None,
        extras={
            "lab": lab,
            "query_db": query,
            "lab_provider": "bootcamp",
            "lab_mock_enabled": False,
            **extra,
        },
    )


def _run(context, arguments=None):
    with TemporaryDirectory() as knowledge:
        spec = build_lab_query_tool(("actual",), knowledge_root=Path(knowledge))
        return asyncio.run(
            spec.executor(context, arguments or {"question": "列出医院名称", "lab_id": "actual"})
        )


def test_executes_first_candidate_and_returns_rows() -> None:
    query = _Query()
    result = _run(_context(_lab(_candidate(1, SELECT)), query))
    assert result.ok, result.output
    assert query.calls == [SELECT]
    assert result.payload["sql"] == SELECT
    assert result.payload["rows"] == [["模拟医院37"]]
    assert result.payload["candidate_no"] == 1
    assert result.payload["lab_session_id"] == "lab-sess-1"
    assert "SQL生成智能体已生成并执行候选 1" in result.output
    assert "按医院主数据取名称" in result.output
    assert "customer_name\n模拟医院37" in result.output


def test_falls_back_to_next_candidate_when_execution_fails() -> None:
    query = _Query(fail_on="FAIL")
    result = _run(_context(_lab(_candidate(1, "SELECT FAIL"), _candidate(2, SELECT)), query))
    assert result.ok, result.output
    assert query.calls == ["SELECT FAIL", SELECT]
    assert result.payload["candidate_no"] == 2


def test_rejects_non_select_and_reports_every_candidate() -> None:
    query = _Query()
    lab = _lab(_candidate(1, "DELETE FROM dim_hospital"), _candidate(2, "DROP TABLE t"))
    result = _run(_context(lab, query))
    assert not result.ok
    assert query.calls == []
    assert "都未能执行" in result.output and "候选 1" in result.output and "候选 2" in result.output


def test_lab_failure_is_returned_without_retry() -> None:
    query = _Query()
    lab = _lab(error=LabContractError(LabContractErrorCode.INVALID_RESPONSE, "invalid_response"))
    result = _run(_context(lab, query))
    assert not result.ok
    assert "返回不可用" in result.output
    assert lab.await_count == 1


def test_empty_result_is_still_success() -> None:
    result = _run(_context(_lab(_candidate(1, SELECT)), _Query(empty=True)))
    assert result.ok and "结果为空" in result.output


def test_denied_scope_never_reaches_the_lab_or_the_database() -> None:
    query = _Query()
    result = _run(_context(_lab(_candidate(1, SELECT)), query, data_scope=SemanticScope(grants=())))
    assert not result.ok and "尚未获得数据范围授权" in result.output
    assert query.calls == []


def test_restricted_account_cannot_execute_lab_sql_under_bootcamp() -> None:
    rule = ScopeRule("bu", "in", ("BIO",))
    scope = SemanticScope(grants=(ScopeGrant(rules=(rule,), label="只看 BIO"),))
    query = _Query()
    result = _run(_context(_lab(_candidate(1, SELECT)), query, data_scope=scope))
    assert not result.ok and "只能通过语义层查询" in result.output
    assert query.calls == []


def test_bounded_number_of_candidates() -> None:
    query = _Query(fail_on="FAIL")
    failing = [_candidate(no, f"SELECT {no} AS FAIL") for no in range(1, 6)]
    result = _run(_context(_lab(*failing), query))
    assert not result.ok
    assert len(query.calls) == 3
