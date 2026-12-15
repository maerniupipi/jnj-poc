"""memory_save must route personal preferences to memory and shared scopes to review.

Only an administrator may ask for the shared route: everyone else's conversation can
maintain personal memory and nothing else.
"""

from __future__ import annotations

import asyncio
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock

from xiaoying_quick.application.agent_run.assembly import build_primitive_tools
from xiaoying_quick.application.agent_run.tools import build_memory_save_tool
from xiaoying_quick.modules.agent import AgentToolContext
from xiaoying_quick.modules.identity.contracts import AuthenticatedPrincipal, Role
from xiaoying_quick.modules.knowledge import KnowledgeScope


def _context(writer: MagicMock, proposer: MagicMock, role: Role | None = None) -> AgentToolContext:
    principal = (
        AuthenticatedPrincipal(user_id="user-1", username="u", display_name="u", role=role)
        if role is not None
        else None
    )
    return AgentToolContext(
        run_id="run-1",
        session_id="session-1",
        actor_id="user-1",
        emit=lambda event_type, payload: None,
        extras={"memory_writer": writer, "knowledge_proposer": proposer},
        principal=principal,
    )


def _run(writer: MagicMock, proposer: MagicMock, arguments: dict, role: Role | None = None):
    spec = build_memory_save_tool(can_review=role is Role.ADMIN)
    return asyncio.run(spec.executor(_context(writer, proposer, role), arguments))


def test_personal_scope_writes_memory_entry() -> None:
    writer = MagicMock()
    writer.write.return_value = SimpleNamespace(id="mem-1", category="convention")
    result = _run(
        writer,
        MagicMock(),
        {
            "scope": "personal",
            "content": "查询倍择瑞相关问题时，默认只查重点民营机构的数据。",
            "category": "convention",
        },
    )
    assert result.ok is True
    request = writer.write.call_args.args[1]
    assert request.category == "convention"
    assert "重点民营机构" in request.content
    assert request.source_run_id == "run-1"
    assert writer.write.call_args.args[0] == "user-1"
    assert result.payload["scope"] == "personal"
    assert result.payload["category"] == "convention"
    assert result.payload["entry_id"] == "mem-1"
    assert "立即生效" in result.output
    # The document section is what the user sees, not the storage key.
    assert "口径约定" in result.output


def test_personal_scope_files_the_document_sections() -> None:
    writer = MagicMock()
    writer.write.return_value = SimpleNamespace(id="mem-2", category="address")
    spec = build_memory_save_tool()
    assert set(spec.parameters["properties"]["category"]["enum"]) == {
        "address", "about", "preference", "convention", "ongoing",
    }
    _run(
        writer,
        MagicMock(),
        {"scope": "personal", "content": "称呼：罗氏小伙伴", "category": "address"},
    )
    assert writer.write.call_args.args[1].category == "address"
    assert "称呼" in spec.parameters["properties"]["category"]["description"]


def test_review_scope_proposes_a_knowledge_candidate() -> None:
    proposer = MagicMock()
    proposer.propose.return_value = SimpleNamespace(id="candidate-1")
    result = _run(
        MagicMock(),
        proposer,
        {
            "scope": "review",
            "title": "YoY 口径",
            "content": "YoY GR% =（本期销量 / 去年同期销量）- 1，按自然月对齐。",
            "why": "用户确认",
        },
        role=Role.ADMIN,
    )
    assert result.ok is True
    request = proposer.propose.call_args.args[1]
    assert request.scope is KnowledgeScope.BUSINESS
    assert request.title == "YoY 口径"
    assert request.rationale == "【去向：通用业务知识】用户确认"
    assert "run:run-1" in request.evidence_refs
    assert "target:business" in request.evidence_refs
    assert result.payload["scope"] == "review"
    assert result.payload["entry_id"] == "candidate-1"
    assert "审核" in result.output


def test_review_scope_routes_to_a_lab_document() -> None:
    proposer = MagicMock()
    proposer.propose.return_value = SimpleNamespace(id="candidate-2")
    result = _run(
        MagicMock(),
        proposer,
        {
            "scope": "review",
            "title": "PDOT 口径",
            "content": "PDOT 指分子内份额，按外部市场表 value_type 过滤。",
            "target": "ext_complex",
        },
        role=Role.ADMIN,
    )
    assert result.ok is True
    request = proposer.propose.call_args.args[1]
    assert request.rationale.startswith("【去向：外部市场·复杂 子智能体】")
    assert "target:ext_complex" in request.evidence_refs
    assert result.payload["target"] == "ext_complex"
    assert "外部市场·复杂" in result.output


def test_review_scope_rejects_an_unknown_target() -> None:
    result = _run(
        MagicMock(),
        MagicMock(),
        {
            "scope": "review",
            "title": "标题",
            "content": "一条足够长的共享口径描述内容。",
            "target": "nowhere",
        },
        role=Role.ADMIN,
    )
    assert result.ok is False


def test_review_scope_requires_a_title() -> None:
    result = _run(
        MagicMock(),
        MagicMock(),
        {"scope": "review", "content": "一条足够长的共享口径描述内容。"},
        role=Role.ADMIN,
    )
    assert result.ok is False
    assert "title" in result.output


def test_unknown_scope_is_rejected() -> None:
    result = _run(MagicMock(), MagicMock(), {"scope": "team", "content": "任意内容"})
    assert result.ok is False


def test_too_short_content_is_rejected() -> None:
    result = _run(MagicMock(), MagicMock(), {"scope": "personal", "content": "短"})
    assert result.ok is False


def test_unknown_category_falls_back_to_preference() -> None:
    writer = MagicMock()
    writer.write.return_value = SimpleNamespace(id="mem-2")
    result = _run(
        writer,
        MagicMock(),
        {
            "scope": "personal",
            "content": "用户更喜欢先看省级汇总再看城市明细。",
            "category": "未知",
        },
    )
    assert result.ok is True
    assert writer.write.call_args.args[1].category == "preference"


def test_review_is_refused_for_everyone_but_an_administrator() -> None:
    proposer = MagicMock()
    for role in (None, Role.USER, Role.KNOWLEDGE_REVIEWER, Role.DATA_SOURCE_ADMIN):
        result = _run(
            MagicMock(),
            proposer,
            {"scope": "review", "title": "标题", "content": "一条足够长的共享口径描述内容。"},
            role=role,
        )
        assert result.ok is False
        assert result.payload == {"scope": "review", "rejected": "not_admin"}
        assert "管理员" in result.output and "个人记忆" in result.output
    proposer.propose.assert_not_called()


def test_personal_memory_stays_available_to_ordinary_users() -> None:
    writer = MagicMock()
    writer.write.return_value = SimpleNamespace(id="mem-3", category="convention")
    result = _run(
        writer,
        MagicMock(),
        {
            "scope": "personal",
            "content": "用户自己的口径：看达成率时默认取 YTD。",
            "category": "convention",
        },
        role=Role.USER,
    )
    assert result.ok is True
    assert writer.write.call_args.args[1].category == "convention"


def test_ordinary_users_are_not_offered_the_shared_route() -> None:
    spec = build_memory_save_tool()
    assert spec.parameters["properties"]["scope"]["enum"] == ["personal"]
    assert not {"title", "target", "why"} & set(spec.parameters["properties"])
    assert "个人记忆" in spec.description and "scope=review" not in spec.description


def test_administrators_are_told_to_share_only_when_asked() -> None:
    spec = build_memory_save_tool(can_review=True)
    assert spec.parameters["properties"]["scope"]["enum"] == ["personal", "review"]
    assert "明确要求共享" in spec.description
    assert "没有明确要求共享时一律用 personal" in spec.description


def test_the_role_decides_even_when_the_tool_was_built_for_administrators() -> None:
    spec = build_memory_save_tool(can_review=True)
    proposer = MagicMock()
    result = asyncio.run(
        spec.executor(
            _context(MagicMock(), proposer, Role.USER),
            {"scope": "review", "title": "标题", "content": "一条足够长的共享口径描述内容。"},
        )
    )
    assert result.ok is False
    proposer.propose.assert_not_called()


def test_primitive_tools_follow_the_caller_role() -> None:
    shared = build_primitive_tools(lab_ids=(), knowledge_root=Path("."), memory_can_review=True)
    own = build_primitive_tools(lab_ids=(), knowledge_root=Path("."), memory_can_review=False)
    assert shared["memory_save"].parameters["properties"]["scope"]["enum"] == ["personal", "review"]
    assert own["memory_save"].parameters["properties"]["scope"]["enum"] == ["personal"]
