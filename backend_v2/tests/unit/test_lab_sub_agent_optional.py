"""子智能体改为可选：lab_query 播种进主智能体，lab_sql 默认不委托；迁移只跑一次。"""

from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path

from test_agent_config import MemoryRepo

from xiaoying_quick.application.agent_run.loop_budget import DEFAULT_CHAT_BUDGET
from xiaoying_quick.modules.agent.catalog import TOOL_NAMES
from xiaoying_quick.modules.agent.profiles import AgentConfigRecord
from xiaoying_quick.modules.agent.service import AgentConfigService


def _record(
    agent_id: str, *, enabled: bool, tools: tuple, agents: tuple, extras: dict | None = None
):
    now = datetime.now(timezone.utc)
    return AgentConfigRecord(
        id=agent_id, enabled=enabled, tool_names=tools, agent_names=agents, extras=extras or {},
        created_at=now, updated_at=now,
    )


def _legacy_repo() -> MemoryRepo:
    """迁移前的库：主智能体委托 lab_sql，lab_sql 启用。"""

    repo = MemoryRepo()
    repo.add(_record(
        "main", enabled=True, tools=("query_db", "update_ledger"), agents=("lab_sql", "bailian"),
        extras={"report_tool_seeded": True, "local_tools_seeded": True},
    ))
    repo.add(_record("lab_sql", enabled=True, tools=("generate_sql",), agents=(),
                     extras={"local_tools_seeded": True}))
    repo.add(_record("bailian", enabled=True, tools=("field_recall",), agents=(),
                     extras={"local_tools_seeded": True}))
    return repo


def test_fresh_install_gets_lab_query_and_no_lab_sub_agent() -> None:
    service = AgentConfigService(MemoryRepo())
    main = service.get_profile("main")
    assert "lab_query" in main.config.tool_names
    assert main.config.agent_names == ("bailian",)
    assert service.get_profile("lab_sql").config.enabled is False


def test_existing_install_is_migrated_once() -> None:
    service = AgentConfigService(_legacy_repo())
    main = service.get_profile("main")
    assert "lab_query" in main.config.tool_names
    assert "query_db" in main.config.tool_names
    assert main.config.agent_names == ("bailian",)
    assert service.get_profile("lab_sql").config.enabled is False
    assert main.config.extras["lab_query_seeded"] is True

    # 管理员重新启用子智能体后，迁移不会再把它关掉
    service.set_enabled("lab_sql", True)
    service.update("main", agent_names=("lab_sql", "bailian"))
    assert service.get_profile("lab_sql").config.enabled is True
    assert service.get_profile("main").config.agent_names == ("lab_sql", "bailian")


def test_seeding_flag_survives_extras_updates() -> None:
    service = AgentConfigService(_legacy_repo())
    saved = service.update("main", extras={"recall": {"probe_values": True, "max_values": 24}})
    assert saved.config.extras["lab_query_seeded"] is True
    assert saved.config.extras["recall"]["max_values"] == 24


def test_lab_query_is_a_known_tool_and_counts_against_the_lab_budget() -> None:
    assert "lab_query" in TOOL_NAMES
    budget = DEFAULT_CHAT_BUDGET
    counts: dict[str, int] = {}
    for _ in range(budget.max_lab or 0):
        budget.record("lab_query", counts)
    assert budget.deny("lab_query", counts)


def test_bootcamp_registry_offers_lab_query_instead_of_the_sub_agent() -> None:
    from xiaoying_quick.application.agent_run.assembly import (
        assemble_tool_registry,
        build_primitive_tools,
    )
    from xiaoying_quick.modules.agent import ToolCallResult, ToolSpec

    async def execute(_context, _arguments):
        return ToolCallResult(ok=True, output="ok")

    primitives = build_primitive_tools(
        lab_ids=("actual",),
        knowledge_root=Path("."),
        lab_provider="bootcamp",
        semantic_enabled=True,
    )
    assert "lab_query" in primitives
    stubs = {
        name: ToolSpec(
            name=name,
            description=name,
            parameters={"type": "object", "properties": {}},
            executor=execute,
        )
        for name in TOOL_NAMES
    }
    stubs["lab_query"] = primitives["lab_query"]
    service = AgentConfigService(MemoryRepo())
    registry = assemble_tool_registry(
        service=service,
        primitives=stubs,
        lab_ids=("actual",),
        lab_provider="bootcamp",
    )
    names = registry.names()
    assert "lab_query" in names
    assert "agent_lab_sql" not in names
