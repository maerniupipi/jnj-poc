"""Adapter from administrator-registered rows to executable ToolSpecs."""

from __future__ import annotations

import json
from collections.abc import Mapping
from typing import Any

import httpx
from sqlalchemy.orm import Session

from xiaoying_quick.bootstrap.settings import Settings
from xiaoying_quick.infrastructure.persistence.models.registered_tools import (
    RegisteredToolModel,
)
from xiaoying_quick.infrastructure.persistence.repositories.registered_tools import (
    SqlAlchemyRegisteredToolRepository,
)
from xiaoying_quick.modules.agent.contracts import (
    AgentToolContext,
    ToolCallResult,
    ToolSpec,
)
from xiaoying_quick.modules.registered_tools import binding_values, parameter_schema


def build_registered_tools(
    session: Session,
    settings: Settings,
    *,
    binding: str,
) -> list[ToolSpec]:
    repository = SqlAlchemyRegisteredToolRepository(session)
    tools: list[ToolSpec] = []
    for model in repository.list_all():
        bindings = binding_values(model.binding)
        if binding == "xlsx":
            if bindings != ("xlsx",):
                continue
        elif binding == "lab":
            if "lab" not in bindings:
                continue
        else:
            continue
        tools.append(_build_spec(model, settings))
    return tools


def _build_spec(model: RegisteredToolModel, settings: Settings) -> ToolSpec:
    async def execute(context: AgentToolContext, arguments: Mapping[str, Any]) -> ToolCallResult:
        try:
            if model.source_type == "workflow":
                if context.principal is None:
                    return ToolCallResult(False, "工具缺少当前用户身份")
                return await _run_workflow(model, settings, arguments, context.principal)
            if model.source_type == "lab":
                return await _run_lab(model, settings, arguments)
            if model.source_type == "third_party":
                return await _run_third_party(model, arguments)
        except (httpx.HTTPError, ValueError, KeyError, TypeError) as exc:
            return ToolCallResult(False, f"工具调用失败：{str(exc)[:300]}")
        return ToolCallResult(False, "工具来源无效")

    return ToolSpec(
        name=model.name,
        description=model.description or model.name,
        parameters=parameter_schema(model.parameters or []),
        executor=execute,
    )


def _center_url(settings: Settings) -> str:
    value = str(settings.capability_center_url or "").strip().rstrip("/")
    if not value:
        raise ValueError("未配置能力中台请求地址")
    return value


async def _run_workflow(
    model: RegisteredToolModel,
    settings: Settings,
    arguments: Mapping[str, Any],
    principal: Any,
) -> ToolCallResult:
    call_id: Any = model.source_id
    if isinstance(call_id, str) and call_id.isdigit():
        call_id = int(call_id)
    payload = {
        "app_id": call_id,
        "message": str(arguments.get("input") or ""),
        "inputs": {
            **dict(arguments),
            "auth_type": principal.auth_type.value,
            "auth_info": dict(principal.auth_info),
        },
    }
    async with httpx.AsyncClient(
        timeout=settings.registered_tool_timeout_seconds,
        trust_env=False,
    ) as client:
        response = await client.post(
            _center_url(settings) + "/api/external/agent-chat",
            json=payload,
        )
        response.raise_for_status()
        data = response.json()
    if str(data.get("code") or "").upper() != "SUCCESS":
        return ToolCallResult(False, str(data.get("message") or "工作流调用失败"))
    answer = (data.get("data") or {}).get("answer")
    if answer is None:
        return ToolCallResult(False, "工作流未返回 answer")
    text = str(answer)
    return ToolCallResult(True, text, {"answer": text, "source": "workflow"})


async def _run_lab(
    model: RegisteredToolModel,
    settings: Settings,
    arguments: Mapping[str, Any],
) -> ToolCallResult:
    payload = dict(arguments)
    payload["id"] = model.source_id
    payload.setdefault("content", "")
    payload.setdefault("features", {})
    async with httpx.AsyncClient(
        timeout=settings.registered_tool_timeout_seconds,
        trust_env=False,
    ) as client:
        response = await client.post(
            _center_url(settings) + "/api/autobi/gateway/v2/lab",
            json=payload,
        )
        response.raise_for_status()
        text = response.text
    return ToolCallResult(
        True,
        text,
        {"source": "lab", "status_code": response.status_code},
    )


async def _run_third_party(
    model: RegisteredToolModel,
    arguments: Mapping[str, Any],
) -> ToolCallResult:
    config = model.request_config or {}
    url = str(config.get("url") or "").strip()
    if not url:
        raise ValueError("第三方接口未配置请求 URL")
    method = str(config.get("method") or "POST").upper()
    headers = {
        str(item.get("name")): str(item.get("value") or "")
        for item in config.get("headers") or []
        if isinstance(item, Mapping) and item.get("name")
    }
    timeout = float(config.get("timeout_seconds") or 60)
    async with httpx.AsyncClient(timeout=timeout, trust_env=False) as client:
        if method == "GET":
            response = await client.request(method, url, headers=headers, params=dict(arguments))
        else:
            response = await client.request(method, url, headers=headers, json=dict(arguments))
    try:
        payload: Any = response.json()
        text = json.dumps(payload, ensure_ascii=False)
    except ValueError:
        text = response.text
    return ToolCallResult(
        response.is_success,
        text,
        {"source": "third_party", "status_code": response.status_code},
    )
