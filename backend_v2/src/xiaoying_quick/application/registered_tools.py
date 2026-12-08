"""Administrator use cases for tools registered from external sources."""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any

from sqlalchemy.orm import Session

from xiaoying_quick.infrastructure.persistence.models.registered_tools import (
    RegisteredToolModel,
)
from xiaoying_quick.infrastructure.persistence.repositories.registered_tools import (
    SqlAlchemyRegisteredToolRepository,
)
from xiaoying_quick.modules.agent import TOOL_METAS
from xiaoying_quick.modules.registered_tools import (
    RegisteredToolValidationError,
    binding_text,
)
from xiaoying_quick.modules.registered_tools.service import (
    SOURCE_TYPES,
    _apply_source_defaults,
    _clean_description,
    _clean_parameters,
    _clean_request_config,
)
from xiaoying_quick.shared.ids import new_id

_BUILTIN_TOOL_NAMES = frozenset(item.name for item in TOOL_METAS)


def _tool_name(value: str) -> str:
    name = str(value or "").strip()
    if not name:
        raise RegisteredToolValidationError("请填写工具名称")
    if len(name) > 64:
        raise RegisteredToolValidationError("工具名称不能超过 64 个字符")
    if "/" in name or "\n" in name or "\r" in name:
        raise RegisteredToolValidationError("工具名称不能包含斜杠或换行")
    if name in _BUILTIN_TOOL_NAMES:
        raise RegisteredToolValidationError(f"工具名称「{name}」已被内置工具占用")
    return name


class RegisteredToolService:
    def __init__(self, session: Session) -> None:
        self._repository = SqlAlchemyRegisteredToolRepository(session)

    def list(self) -> tuple[RegisteredToolModel, ...]:
        return self._repository.list_all()

    def get(self, name: str) -> RegisteredToolModel | None:
        return self._repository.get_by_name(name)

    def create(
        self,
        *,
        name: str,
        description: str,
        source_type: str,
        source_id: str | None,
        source_name: str,
        source_description: str,
        parameters: Any,
        request_config: Any,
        created_by: str | None,
    ) -> RegisteredToolModel:
        tool_name = _tool_name(name)
        if self._repository.name_exists(tool_name):
            raise RegisteredToolValidationError(f"工具名「{tool_name}」已存在")
        if source_type not in SOURCE_TYPES:
            raise RegisteredToolValidationError("新增渠道无效")
        call_id = str(source_id or "").strip()
        if source_type in {"workflow", "lab"} and not call_id:
            raise RegisteredToolValidationError("工作流和实验室必须填写调用 ID")
        model = RegisteredToolModel(
            id=new_id("tool"),
            name=tool_name,
            label=tool_name,
            description=_clean_description(description),
            source_type=source_type,
            source_id=call_id or None,
            source_name=_clean_description(source_name, limit=160),
            source_description=_clean_description(source_description),
            binding="",
            parameters=_apply_source_defaults(
                source_type,
                _clean_parameters(parameters),
            ),
            request_config=_clean_request_config(source_type, request_config),
            created_by=created_by,
        )
        return self._repository.add(model)

    def update(
        self,
        current_name: str,
        *,
        name: str,
        description: str,
        parameters: Any,
    ) -> RegisteredToolModel:
        model = self._repository.get_by_name(current_name)
        if model is None:
            raise LookupError("registered tool not found")
        tool_name = _tool_name(name)
        if self._repository.name_exists(tool_name, exclude_id=model.id):
            raise RegisteredToolValidationError(f"工具名「{tool_name}」已存在")
        model.name = tool_name
        model.label = tool_name
        model.description = _clean_description(description)
        model.parameters = _apply_source_defaults(
            model.source_type,
            _clean_parameters(parameters),
        )
        return self._repository.save(model)

    def delete(self, name: str) -> None:
        model = self._repository.get_by_name(name)
        if model is None:
            raise LookupError("registered tool not found")
        model.is_deleted = True
        self._repository.save(model)

    def update_bindings(self, name: str, bindings: Sequence[str]) -> RegisteredToolModel:
        model = self._repository.get_by_name(name)
        if model is None:
            raise LookupError("registered tool not found")
        model.binding = binding_text(bindings)
        return self._repository.save(model)
