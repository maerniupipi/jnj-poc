"""Administrator APIs for registering external tools."""

from __future__ import annotations

from typing import Literal

from fastapi import APIRouter, status
from pydantic import ConfigDict, Field

from xiaoying_quick.api.dependencies import DbSession
from xiaoying_quick.application.registered_tools import RegisteredToolService
from xiaoying_quick.infrastructure.platform_catalog import (
    PlatformCatalogError,
    list_labs,
    list_workflows,
)
from xiaoying_quick.modules.registered_tools import (
    RegisteredToolValidationError,
    public_registered_tool,
)
from xiaoying_quick.shared.errors import NotFound, ValidationFailed

from .agent_configs import AdminPrincipal, SettingsDep, StrictRequest

router = APIRouter(prefix="/api/v2/admin", tags=["agent-admin"])

ParameterType = Literal[
    "STRING",
    "NUMBER",
    "BOOL",
    "OBJECT",
    "LIST<String>",
    "LIST<Number>",
    "LIST<Bool>",
    "LIST<Object>",
]


class ParameterInput(StrictRequest):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    name: str = Field(min_length=1, max_length=64)
    type: ParameterType = "STRING"
    description: str = Field(default="", max_length=1000)
    required: bool = False
    children: list["ParameterInput"] = Field(default_factory=list, max_length=50)


ParameterInput.model_rebuild()


class HeaderInput(StrictRequest):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    name: str = Field(min_length=1, max_length=80)
    value: str = Field(default="", max_length=4000)


class RequestConfigInput(StrictRequest):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    url: str = Field(default="", max_length=2048)
    method: Literal["GET", "POST", "PUT", "PATCH", "DELETE"] = "POST"
    headers: list[HeaderInput] = Field(default_factory=list, max_length=50)
    timeout_seconds: float = Field(default=60, ge=1, le=300)


class RegisteredToolCreateRequest(StrictRequest):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    name: str = Field(min_length=1, max_length=64)
    description: str = Field(default="", max_length=2000)
    source_type: Literal["workflow", "lab", "third_party"]
    source_id: str | None = Field(default=None, max_length=160)
    source_name: str = Field(default="", max_length=160)
    source_description: str = Field(default="", max_length=2000)
    parameters: list[ParameterInput] = Field(default_factory=list, max_length=50)
    request_config: RequestConfigInput | None = None


class RegisteredToolUpdateRequest(StrictRequest):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    name: str = Field(min_length=1, max_length=64)
    description: str = Field(default="", max_length=2000)
    parameters: list[ParameterInput] = Field(default_factory=list, max_length=50)


class RegisteredToolBindingRequest(StrictRequest):
    model_config = ConfigDict(extra="forbid")

    binding: list[Literal["lab", "xlsx"]] = Field(default_factory=list, max_length=2)


def _service(session: DbSession) -> RegisteredToolService:
    return RegisteredToolService(session)


@router.get("/tools/registered/options", status_code=status.HTTP_200_OK)
def registered_tool_options(
    source: Literal["workflow", "lab"],
    settings: SettingsDep,
    principal: AdminPrincipal,
    query: str = "",
) -> dict[str, object]:
    del principal
    try:
        items = (
            list_workflows(settings, query)
            if source == "workflow"
            else list_labs(settings, query)
        )
    except PlatformCatalogError as exc:
        raise ValidationFailed(str(exc)) from exc
    return {"items": items}


@router.post("/tools/registered", status_code=status.HTTP_201_CREATED)
def create_registered_tool(
    body: RegisteredToolCreateRequest,
    session: DbSession,
    principal: AdminPrincipal,
) -> dict[str, object]:
    service = _service(session)
    try:
        model = service.create(
            name=body.name,
            description=body.description,
            source_type=body.source_type,
            source_id=body.source_id,
            source_name=body.source_name,
            source_description=body.source_description,
            parameters=[item.model_dump() for item in body.parameters],
            request_config=body.request_config.model_dump() if body.request_config else {},
            created_by=principal.user_id,
        )
    except RegisteredToolValidationError as exc:
        raise ValidationFailed(str(exc)) from exc
    return {"item": public_registered_tool(model)}


@router.put("/tools/registered/{name}", status_code=status.HTTP_200_OK)
def update_registered_tool(
    name: str,
    body: RegisteredToolUpdateRequest,
    session: DbSession,
    principal: AdminPrincipal,
) -> dict[str, object]:
    del principal
    try:
        model = _service(session).update(
            name,
            name=body.name,
            description=body.description,
            parameters=[item.model_dump() for item in body.parameters],
        )
    except LookupError as exc:
        raise NotFound("registered tool not found") from exc
    except RegisteredToolValidationError as exc:
        raise ValidationFailed(str(exc)) from exc
    return {"item": public_registered_tool(model)}


@router.get("/tools/registered/{name}", status_code=status.HTTP_200_OK)
def get_registered_tool(
    name: str,
    session: DbSession,
    principal: AdminPrincipal,
) -> dict[str, object]:
    del principal
    model = _service(session).get(name)
    if model is None:
        raise NotFound("registered tool not found")
    return {"item": public_registered_tool(model)}


@router.delete("/tools/registered/{name}", status_code=status.HTTP_200_OK)
def delete_registered_tool(
    name: str,
    session: DbSession,
    principal: AdminPrincipal,
) -> dict[str, object]:
    del principal
    try:
        _service(session).delete(name)
    except LookupError as exc:
        raise NotFound("registered tool not found") from exc
    return {"deleted": True}


@router.put("/tools/registered/{name}/binding", status_code=status.HTTP_200_OK)
def update_registered_tool_binding(
    name: str,
    body: RegisteredToolBindingRequest,
    session: DbSession,
    principal: AdminPrincipal,
) -> dict[str, object]:
    del principal
    try:
        model = _service(session).update_bindings(name, body.binding)
    except LookupError as exc:
        raise NotFound("registered tool not found") from exc
    except RegisteredToolValidationError as exc:
        raise ValidationFailed(str(exc)) from exc
    return {"item": public_registered_tool(model)}
