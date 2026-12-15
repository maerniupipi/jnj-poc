"""Optional tool budgets remain independent of chat mode."""

from xiaoying_quick.application.agent_run.loop_budget import (
    AgentLoopBudget,
)


def test_explicit_budget_caps_ledger_knowledge_lab_query() -> None:
    budget = AgentLoopBudget(max_update_ledger=4, max_knowledge=3, max_lab=3, max_query_db=3)
    counts: dict[str, int] = {}
    assert budget.deny("update_ledger", counts) is None
    for _ in range(budget.max_update_ledger or 0):
        budget.record("update_ledger", counts)
    assert "台账" in (budget.deny("update_ledger", counts) or "")

    counts = {}
    for _ in range(budget.max_knowledge or 0):
        budget.record("knowledge_search", counts)
    assert "知识检索" in (budget.deny("knowledge_read", counts) or "")

    counts = {}
    for _ in range(budget.max_lab or 0):
        budget.record("generate_sql", counts)
    assert "子智能体" in (budget.deny("ask_lab", counts) or "")

    counts = {}
    for _ in range(budget.max_query_db or 0):
        budget.record("query_db", counts)
    assert "query_db" in (budget.deny("query_db", counts) or "")


def test_unlimited_budget_never_denies() -> None:
    budget = AgentLoopBudget()
    counts = {"update_ledger": 99, "knowledge": 99, "lab": 99, "query_db": 99}
    assert budget.deny("update_ledger", counts) is None
    assert budget.deny("knowledge_search", counts) is None
    assert budget.deny("ask_lab", counts) is None
    assert budget.deny("query_db", counts) is None


def test_semantic_queries_have_separate_higher_cap_than_raw_sql() -> None:
    budget = AgentLoopBudget(max_query_db=3, max_semantic_db=10)
    counts: dict[str, int] = {}
    # 语义查询不占用裸 SQL 配额
    for _ in range(10):
        budget.record("query_db_semantic", counts)
    assert counts.get("query_db", 0) == 0
    assert budget.deny("query_db", counts) is None
    assert "语义层" in (budget.deny("query_db_semantic", counts) or "")
    # 裸 SQL 仍受紧配额约束
    counts = {}
    for _ in range(3):
        budget.record("query_db", counts)
    assert "query_db" in (budget.deny("query_db", counts) or "")
    assert budget.deny("query_db_semantic", counts) is None
