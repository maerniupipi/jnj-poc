from __future__ import annotations

from fastapi import FastAPI

from xiaoying_quick.application.agent_run.registered_tools import build_registered_tools
from xiaoying_quick.bootstrap.settings import Settings
from xiaoying_quick.infrastructure.persistence.models.registered_tools import (
    RegisteredToolModel,
)
from xiaoying_quick.infrastructure.persistence.session import session_scope


def test_registered_tools_are_filtered_by_chatbot_binding(app: FastAPI, settings: Settings) -> None:
    with session_scope(app.state.session_factory) as session:
        session.add_all(
            [
                RegisteredToolModel(
                    id="tool_lab",
                    name="lab_only",
                    label="Lab",
                    description="",
                    source_type="third_party",
                    binding="lab",
                    parameters=[],
                    request_config={"url": "http://example.test", "method": "POST"},
                ),
                RegisteredToolModel(
                    id="tool_xlsx",
                    name="xlsx_only",
                    label="Xlsx",
                    description="",
                    source_type="third_party",
                    binding="xlsx",
                    parameters=[],
                    request_config={"url": "http://example.test", "method": "POST"},
                ),
                RegisteredToolModel(
                    id="tool_both",
                    name="both",
                    label="Both",
                    description="",
                    source_type="third_party",
                    binding="lab,xlsx",
                    parameters=[],
                    request_config={"url": "http://example.test", "method": "POST"},
                ),
                RegisteredToolModel(
                    id="tool_deleted",
                    name="deleted",
                    label="Deleted",
                    description="",
                    source_type="third_party",
                    binding="lab,xlsx",
                    parameters=[],
                    request_config={"url": "http://example.test", "method": "POST"},
                    is_deleted=True,
                ),
            ]
        )
        session.flush()
        assert [tool.name for tool in build_registered_tools(session, settings, binding="lab")] == [
            "lab_only",
            "both",
        ]
        xlsx_tools = build_registered_tools(session, settings, binding="xlsx")
        assert [tool.name for tool in xlsx_tools] == ["xlsx_only"]
