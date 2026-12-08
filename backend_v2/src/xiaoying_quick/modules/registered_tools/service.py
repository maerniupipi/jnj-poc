"""Validation and serialization for tools registered from external sources."""

from __future__ import annotations

import re
from collections.abc import Mapping, Sequence
from typing import Any
from urllib.parse import urlsplit

PARAMETER_TYPES = (
    "STRING",
    "NUMBER",
    "BOOL",
    "OBJECT",
    "LIST<String>",
    "LIST<Number>",
    "LIST<Bool>",
    "LIST<Object>",
)
SOURCE_TYPES = ("workflow", "lab", "third_party")
SOURCE_LABELS = {"workflow": "工作流", "lab": "实验室", "third_party": "第三方接口"}
BINDING_LABELS = {"lab": "实验室", "xlsx": "XLSX"}

_PARAMETER_NAME = re.compile(r"^[A-Za-z_][A-Za-z0-9_-]{0,63}$")
_TOOL_NAME = re.compile(r"^[A-Za-z_][A-Za-z0-9_-]{0,63}$")
_HTTP_METHODS = frozenset({"GET", "POST", "PUT", "PATCH", "DELETE"})
_HEADER_NAME = re.compile(r"^[A-Za-z0-9!#$%&'*+.^_`|~-]{1,80}$")


class RegisteredToolValidationError(ValueError):
    """Safe validation failure returned to the administrator."""


def binding_values(value: str | Sequence[str] | None) -> tuple[str, ...]:
    if value is None:
        return ()
    items = value.split(",") if isinstance(value, str) else list(value)
    selected = {str(item).strip().lower() for item in items if str(item).strip()}
    invalid = selected - set(BINDING_LABELS)
    if invalid:
        raise RegisteredToolValidationError("绑定类型只能是实验室或 XLSX")
    return tuple(name for name in ("lab", "xlsx") if name in selected)


def binding_text(value: str | Sequence[str] | None) -> str:
    return ",".join(binding_values(value))


def _clean_description(value: Any, *, limit: int = 2000) -> str:
    text = str(value or "").strip()
    if len(text) > limit:
        raise RegisteredToolValidationError(f"描述不能超过 {limit} 个字符")
    return text


def _clean_parameters(
    items: Any, *, depth: int = 0, allow_empty: bool = True
) -> list[dict[str, Any]]:
    if depth > 3:
        raise RegisteredToolValidationError("参数结构最多支持 4 层")
    if items in (None, ""):
        items = []
    if not isinstance(items, Sequence) or isinstance(items, (str, bytes)):
        raise RegisteredToolValidationError("参数列表格式无效")
    if len(items) > 50:
        raise RegisteredToolValidationError("同一层参数不能超过 50 个")
    cleaned: list[dict[str, Any]] = []
    seen: set[str] = set()
    for raw in items:
        if not isinstance(raw, Mapping):
            raise RegisteredToolValidationError("参数定义格式无效")
        name = str(raw.get("name") or "").strip()
        if not _PARAMETER_NAME.fullmatch(name):
            raise RegisteredToolValidationError(f"参数名「{name}」无效")
        if name in seen:
            raise RegisteredToolValidationError(f"参数名「{name}」重复")
        seen.add(name)
        kind = str(raw.get("type") or "STRING").strip()
        if kind not in PARAMETER_TYPES:
            raise RegisteredToolValidationError(f"参数「{name}」类型无效")
        children = _clean_parameters(
            raw.get("children") or [], depth=depth + 1, allow_empty=True
        )
        if kind not in {"OBJECT", "LIST<Object>"} and children:
            raise RegisteredToolValidationError(f"参数「{name}」不是对象类型，不能定义子字段")
        cleaned.append(
            {
                "name": name,
                "type": kind,
                "description": _clean_description(raw.get("description"), limit=1000),
                "required": bool(raw.get("required")),
                "children": children,
            }
        )
    if not cleaned and not allow_empty:
        raise RegisteredToolValidationError("请至少定义一个参数")
    return cleaned


def _default_parameter(name: str, kind: str, *, required: bool = False) -> dict[str, Any]:
    return {"name": name, "type": kind, "description": "", "required": required, "children": []}


def _apply_source_defaults(
    source_type: str, parameters: list[dict[str, Any]]
) -> list[dict[str, Any]]:
    by_name = {item["name"]: item for item in parameters}
    if source_type == "workflow":
        input_item = by_name.get("input")
        if input_item is None:
            parameters = [_default_parameter("input", "STRING"), *parameters]
    elif source_type == "lab":
        extra = [name for name in by_name if name not in {"content", "features"}]
        if extra:
            raise RegisteredToolValidationError(
                "实验室工具的顶层参数只能是 content 和 features，其他字段请放在 features 下"
            )
        content = by_name.get("content")
        features = by_name.get("features")
        if content is None:
            content = _default_parameter("content", "STRING", required=True)
        elif content["type"] != "STRING":
            raise RegisteredToolValidationError("实验室参数 content 必须是 STRING")
        if features is None:
            features = _default_parameter("features", "OBJECT")
        elif features["type"] != "OBJECT":
            raise RegisteredToolValidationError("实验室参数 features 必须是 OBJECT")
        parameters = [content, features]
    return parameters


def _clean_request_config(source_type: str, raw: Any) -> dict[str, Any]:
    if source_type != "third_party":
        return {}
    if not isinstance(raw, Mapping):
        raise RegisteredToolValidationError("第三方接口配置无效")
    url = str(raw.get("url") or "").strip()
    try:
        parsed = urlsplit(url)
        _ = parsed.port
    except ValueError:
        raise RegisteredToolValidationError("请求 URL 无效") from None
    if parsed.scheme not in {"http", "https"} or not parsed.hostname:
        raise RegisteredToolValidationError("请求 URL 必须是完整的 HTTP(S) 地址")
    if parsed.username or parsed.password:
        raise RegisteredToolValidationError("请求 URL 不能包含账号或密码")
    method = str(raw.get("method") or "POST").strip().upper()
    if method not in _HTTP_METHODS:
        raise RegisteredToolValidationError("请求方式无效")
    headers: list[dict[str, str]] = []
    raw_headers = raw.get("headers") or []
    if not isinstance(raw_headers, Sequence) or isinstance(raw_headers, (str, bytes)):
        raise RegisteredToolValidationError("Header 配置格式无效")
    if len(raw_headers) > 50:
        raise RegisteredToolValidationError("Header 不能超过 50 项")
    for item in raw_headers:
        if not isinstance(item, Mapping):
            raise RegisteredToolValidationError("Header 配置格式无效")
        name = str(item.get("name") or "").strip()
        value = str(item.get("value") or "")
        if not name:
            continue
        if not _HEADER_NAME.fullmatch(name) or "\n" in value or "\r" in value:
            raise RegisteredToolValidationError(f"Header「{name}」无效")
        headers.append({"name": name, "value": value})
    try:
        timeout = float(raw.get("timeout_seconds") or 60)
    except (TypeError, ValueError):
        timeout = 60
    return {
        "url": url,
        "method": method,
        "headers": headers,
        "timeout_seconds": max(1.0, min(timeout, 300.0)),
    }


def parameter_schema(parameters: Sequence[Mapping[str, Any]]) -> dict[str, Any]:
    properties: dict[str, Any] = {}
    required: list[str] = []
    for item in parameters:
        name = str(item["name"])
        kind = str(item["type"])
        schema = _schema_for_type(kind, item.get("description"), item.get("children") or [])
        properties[name] = schema
        if item.get("required"):
            required.append(name)
    schema: dict[str, Any] = {
        "type": "object",
        "properties": properties,
        "additionalProperties": False,
    }
    if required:
        schema["required"] = required
    return schema


def schema_from_parameters(parameters: Sequence[Mapping[str, Any]]) -> dict[str, Any]:
    return parameter_schema(parameters)


def _schema_for_type(
    kind: str, description: Any, children: Sequence[Mapping[str, Any]]
) -> dict[str, Any]:
    text = str(description or "").strip()
    if kind == "STRING":
        schema: dict[str, Any] = {"type": "string"}
    elif kind == "NUMBER":
        schema = {"type": "number"}
    elif kind == "BOOL":
        schema = {"type": "boolean"}
    elif kind == "OBJECT":
        schema = parameter_schema(children)
    elif kind == "LIST<String>":
        schema = {"type": "array", "items": {"type": "string"}}
    elif kind == "LIST<Number>":
        schema = {"type": "array", "items": {"type": "number"}}
    elif kind == "LIST<Bool>":
        schema = {"type": "array", "items": {"type": "boolean"}}
    elif kind == "LIST<Object>":
        schema = {"type": "array", "items": parameter_schema(children)}
    else:
        raise RegisteredToolValidationError("参数类型无效")
    if text:
        schema["description"] = text
    return schema


def public_registered_tool(model: Any) -> dict[str, Any]:
    bindings = binding_values(model.binding)
    return {
        "id": model.id,
        "name": model.name,
        "label": model.name,
        "group": "registered",
        "description": model.description,
        "configurable": False,
        "catalog_only": False,
        "registered": True,
        "source_type": model.source_type,
        "source_label": SOURCE_LABELS.get(model.source_type, model.source_type),
        "call_id": model.source_id or "",
        "source_name": model.source_name or "",
        "source_description": model.source_description or "",
        "binding": list(bindings),
        "binding_labels": [BINDING_LABELS[item] for item in bindings],
        "parameterTree": model.parameters or [],
        "parameters": _flatten_parameters(model.parameters or []),
        "request_config": model.request_config or {},
        "usedBy": [{"id": item, "name": BINDING_LABELS[item]} for item in bindings],
    }


def _flatten_parameters(
    parameters: Sequence[Mapping[str, Any]], prefix: str = ""
) -> list[dict[str, Any]]:
    records: list[dict[str, Any]] = []
    for item in parameters:
        name = str(item.get("name") or "")
        path = f"{prefix}.{name}" if prefix else name
        records.append(
            {
                "name": path,
                "required": bool(item.get("required")),
                "text": str(item.get("description") or ""),
            }
        )
        records.extend(_flatten_parameters(item.get("children") or [], path))
    return records


