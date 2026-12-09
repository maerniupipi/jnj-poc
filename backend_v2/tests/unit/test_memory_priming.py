"""The loop primes the asker's memory document and captures statements itself."""

from __future__ import annotations

from datetime import datetime, timezone
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

from xiaoying_quick.application.agent_run.loop import AgentRunService
from xiaoying_quick.modules.agent import ToolCallResult
from xiaoying_quick.modules.knowledge.contracts import MemoryWriteRequest


def _agent(dependencies: dict) -> AgentRunService:
    tools = MagicMock()
    tools.parse_arguments.return_value = {}
    tools.execute = AsyncMock(return_value=ToolCallResult(ok=True, output="", payload={}))
    agent = AgentRunService(
        runs=MagicMock(),
        chats=MagicMock(),
        artifacts=MagicMock(),
        clarifications=MagicMock(),
        model_registry=MagicMock(),
        tools=tools,
        lab_ids=(),
        tool_dependencies=dependencies,
        checkpoint=lambda: None,
    )
    agent._principal = SimpleNamespace(user_id="user-1")
    agent._use_memory = True
    return agent


def _event_types(agent: AgentRunService) -> list[str]:
    return [
        str(call.kwargs.get("event_type") or (call.args[1] if len(call.args) > 1 else ""))
        for call in agent._runs.append_event.call_args_list
    ]


def _entry(category: str, content: str):
    return SimpleNamespace(
        category=category, content=content, created_at=datetime(2026, 1, 1, tzinfo=timezone.utc),
        state="active",
    )


def test_whole_memory_document_is_primed_into_the_system_prompt() -> None:
    agent = _agent(
        {
            "memory_reader": lambda user_id: [
                _entry("convention", "库存分配按 FEFO 原则"),
                _entry("address", "称呼：罗总"),
            ]
        }
    )
    assert "称呼：罗总" not in agent._system_prompt()

    agent._prime_personal_memory("user-1")
    prompt = agent._system_prompt()
    assert "### 称呼\n- 称呼：罗总" in prompt
    assert "### 口径约定\n- 库存分配按 FEFO 原则" in prompt
    # The document comes last, after the mode prompt, where the model reads
    # it as the user's own standing instructions.
    assert prompt.rindex("## 个人记忆") > prompt.index("## 回答要求")


def test_memory_off_or_unreadable_primes_nothing() -> None:
    reader = MagicMock(return_value=[_entry("address", "称呼：罗总")])
    agent = _agent({"memory_reader": reader})
    agent._use_memory = False
    agent._prime_personal_memory("user-1")
    assert "称呼：罗总" not in agent._system_prompt()
    reader.assert_not_called()

    def boom(_user_id):
        raise RuntimeError("offline")

    agent = _agent({"memory_reader": boom})
    agent._prime_personal_memory("user-1")
    assert "称呼：罗总" not in agent._system_prompt()


def test_statement_the_model_skipped_is_written_by_the_loop() -> None:
    writer = MagicMock()
    writer.write.return_value = MagicMock(id="mem-1", category="address")
    agent = _agent({"memory_writer": writer, "memory_reader": lambda user_id: []})

    agent._capture_statement_memory(run_id="run-1", question="以后叫我罗总")

    actor, request = writer.write.call_args.args
    assert actor == "user-1"
    assert isinstance(request, MemoryWriteRequest)
    assert (request.category, request.content, request.source_run_id) == (
        "address",
        "称呼：罗总",
        "run-1",
    )
    assert "memory.auto_saved" in _event_types(agent)


def test_a_write_the_model_made_is_never_repeated() -> None:
    writer = MagicMock()
    agent = _agent({"memory_writer": writer, "memory_reader": lambda user_id: []})
    agent._memory_saved_in_turn = True

    agent._capture_statement_memory(run_id="run-1", question="以后叫我罗总")

    writer.write.assert_not_called()
    assert "memory.auto_saved" not in _event_types(agent)


def test_a_statement_already_in_the_document_is_not_duplicated() -> None:
    writer = MagicMock()
    # Rows are stored NFKC-normalized (half-width colon); the statement the
    # user typed keeps its full-width colon. They are the same memory.
    agent = _agent(
        {
            "memory_writer": writer,
            "memory_reader": lambda user_id: [_entry("address", "称呼:罗总")],
        }
    )

    agent._capture_statement_memory(run_id="run-1", question="以后叫我罗总")

    writer.write.assert_not_called()


def test_ordinary_questions_capture_nothing_and_failures_never_surface() -> None:
    writer = MagicMock()
    agent = _agent({"memory_writer": writer, "memory_reader": lambda user_id: []})

    agent._capture_statement_memory(run_id="run-1", question="2026年9月全国销售金额是多少")
    writer.write.assert_not_called()

    writer.write.side_effect = RuntimeError("database is locked")
    agent._capture_statement_memory(run_id="run-1", question="记住库存分配按 FEFO 原则")
    assert "memory.auto_saved" not in _event_types(agent)
