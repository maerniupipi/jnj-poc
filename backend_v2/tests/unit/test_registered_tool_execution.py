from __future__ import annotations

import asyncio
from typing import Any

from xiaoying_quick.application.agent_run import registered_tools as registered_runtime
from xiaoying_quick.bootstrap.settings import Settings
from xiaoying_quick.infrastructure.persistence.models.registered_tools import (
    RegisteredToolModel,
)
from xiaoying_quick.modules.agent.contracts import AgentToolContext
from xiaoying_quick.modules.identity.contracts import AuthenticatedPrincipal, AuthType, Role


class _Response:
    def __init__(self, *, payload: Any = None, text: str = "") -> None:
        self._payload = payload
        self.text = text
        self.status_code = 200
        self.is_success = True

    def raise_for_status(self) -> None:
        return None

    def json(self) -> Any:
        return self._payload


class _Client:
    calls: list[dict[str, Any]] = []
    response = _Response()

    def __init__(self, **_: Any) -> None:
        pass

    async def __aenter__(self) -> "_Client":
        return self

    async def __aexit__(self, *_: Any) -> None:
        return None

    async def post(self, url: str, *, json: dict[str, Any]) -> _Response:
        self.calls.append({"url": url, "json": json})
        return self.response


def _model(source_type: str, source_id: str) -> RegisteredToolModel:
    return RegisteredToolModel(
        id=f"tool_{source_type}",
        name=f"{source_type}_tool",
        label=source_type,
        description="",
        source_type=source_type,
        source_id=source_id,
        binding="lab",
        parameters=[],
        request_config={},
    )


def test_workflow_executor_sends_required_payload(settings: Settings, monkeypatch) -> None:
    settings.capability_center_url = "http://center.test"
    _Client.calls = []
    _Client.response = _Response(
        payload={"code": "SUCCESS", "data": {"answer": "工作流返回", "session_id": "x"}},
    )
    monkeypatch.setattr(registered_runtime.httpx, "AsyncClient", _Client)
    spec = registered_runtime._build_spec(_model("workflow", "17"), settings)

    arguments = {"input": "问题", "region": "华东"}
    context = AgentToolContext(
        run_id="run",
        session_id="session",
        actor_id="usr_1",
        principal=AuthenticatedPrincipal(
            user_id="usr_1",
            username="sales-user",
            display_name="Sales",
            role=Role.ADMIN,
            auth_type=AuthType.SALES,
            auth_info={"lvl": "TS", "id": "S-1"},
        ),
        emit=lambda *_: None,
    )
    result = asyncio.run(spec.executor(context, arguments))

    assert result.ok is True
    assert result.output == "工作流返回"
    assert _Client.calls[0]["url"] == "http://center.test/api/external/agent-chat"
    assert _Client.calls[0]["json"] == {
        "app_id": 17,
        "message": "问题",
        "inputs": {
            "input": "问题",
            "region": "华东",
            "auth_type": "sales",
            "auth_info": {"lvl": "TS", "id": "S-1"},
        },
    }


def test_lab_executor_combines_stream_body(settings: Settings, monkeypatch) -> None:
    settings.capability_center_url = "http://center.test"
    _Client.calls = []
    _Client.response = _Response(text="data: 第一段\ndata: 第二段\n")
    monkeypatch.setattr(registered_runtime.httpx, "AsyncClient", _Client)
    spec = registered_runtime._build_spec(_model("lab", "lab-id"), settings)

    arguments = {"content": "问题", "features": {"field": "x"}}
    result = asyncio.run(spec.executor(None, arguments))  # type: ignore[arg-type]

    assert result.ok is True
    assert result.output == "data: 第一段\ndata: 第二段\n"
    assert _Client.calls[0]["url"] == "http://center.test/api/autobi/gateway/v2/lab"
    assert _Client.calls[0]["json"] == {
        "id": "lab-id",
        "content": "问题",
        "features": {"field": "x"},
    }
