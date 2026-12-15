"""语义查询解析：把模型给的 JSON 归一成 id，并在编译前拦下所有能预判的错误。

错误信息直接回给模型，所以要写清楚「错在哪、可以怎么改」，并尽量附候选。
"""

from __future__ import annotations

import difflib
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any

from .schema import BUILTIN_TIME_DIMENSIONS, Dimension, Metric, SemanticLayer, norm_name
from .timewin import TimeSpec, TimeSpecError

MAX_LIMIT = 5000
FILTER_OPS = frozenset({"in", "not_in", "eq", "ne"})
_BUILTIN_LABELS = {"month": ("月份", ("月", "逐月", "按月")), "year": ("年份", ("年", "按年"))}


class SemanticQueryError(ValueError):
    """kind：unknown / unsupported_dimension / out_of_scope / invalid / time。"""

    def __init__(self, kind: str, message: str, candidates: Sequence[str] = ()) -> None:
        super().__init__(message)
        self.kind = kind
        self.message = message
        self.candidates = tuple(candidates)

    def as_payload(self) -> dict[str, Any]:
        return {"kind": self.kind, "message": self.message, "candidates": list(self.candidates)}


@dataclass(frozen=True)
class ResolvedFilter:
    dimension: str
    op: str
    values: tuple[str, ...]


@dataclass(frozen=True)
class ResolvedOrder:
    field: str
    desc: bool


@dataclass(frozen=True)
class ResolvedQuery:
    metrics: tuple[str, ...]
    dimensions: tuple[str, ...]
    filters: tuple[ResolvedFilter, ...]
    time: TimeSpec
    order_by: tuple[ResolvedOrder, ...]
    limit: int | None

    def as_dict(self) -> dict[str, Any]:
        time = {
            key: value
            for key, value in (
                ("window", self.time.window),
                ("anchor", self.time.anchor),
                ("start", self.time.start),
                ("end", self.time.end),
            )
            if value
        }
        return {
            "metrics": list(self.metrics),
            "dimensions": list(self.dimensions),
            "filters": [
                {"dimension": f.dimension, "op": f.op, "values": list(f.values)} for f in self.filters
            ],
            "time": time,
            "order_by": [{"field": o.field, "desc": o.desc} for o in self.order_by],
            **({"limit": self.limit} if self.limit else {}),
        }


def supported_dimensions(layer: SemanticLayer, metric_id: str) -> tuple[str, ...]:
    """指标可用维度 = 所有叶子指标可用维度的交集（保持维度定义顺序，时间维度在前）。"""

    leaves = layer.leaf_metrics(metric_id)
    if not leaves:
        return ()
    common: set[str] | None = None
    for leaf in leaves:
        dims = _leaf_dimensions(layer, leaf)
        common = dims if common is None else common & dims
    ordered = [*BUILTIN_TIME_DIMENSIONS, *(d.id for d in layer.dimensions)]
    return tuple(d for d in ordered if d in (common or set()))


def _leaf_dimensions(layer: SemanticLayer, leaf: Metric) -> set[str]:
    model = layer.model(leaf.model or "")
    if model is None:
        return set()
    if leaf.type == "template":
        return set(leaf.dimensions)
    dims = {d.id for d in layer.dimensions if model.id in d.bindings}
    # 全年 / 不限时间的指标没有月度切片，按月拆没有意义
    if model.time is not None and leaf.time_scope == "window":
        dims.update(BUILTIN_TIME_DIMENSIONS)
    elif model.time is not None and leaf.time_scope == "full_year":
        dims.add("year")
    return dims


def resolve_query(layer: SemanticLayer, payload: Any) -> ResolvedQuery:
    if not isinstance(payload, Mapping):
        raise SemanticQueryError("invalid", "semantic 参数必须是对象")
    metrics = tuple(dict.fromkeys(_resolve_metric(layer, n) for n in _names(payload, "metrics")))
    if not metrics:
        raise SemanticQueryError("invalid", "semantic.metrics 至少要有一个指标")
    dimensions = tuple(
        dict.fromkeys(_resolve_dimension(layer, n) for n in _names(payload, "dimensions"))
    )
    for metric_id in metrics:
        allowed = supported_dimensions(layer, metric_id)
        unsupported = [d for d in dimensions if d not in allowed]
        if unsupported:
            metric = layer.metric(metric_id)
            raise SemanticQueryError(
                "unsupported_dimension",
                f"指标「{metric.label if metric else metric_id}」不能按"
                f"「{'、'.join(_dimension_label(layer, d) for d in unsupported)}」拆分；"
                f"它支持的维度：{'、'.join(_dimension_label(layer, d) for d in allowed) or '无'}",
                candidates=allowed,
            )

    filters = tuple(_resolve_filter(layer, item, metrics) for item in _filter_items(payload))
    try:
        time = TimeSpec.parse(payload.get("time"))
    except TimeSpecError as exc:
        raise SemanticQueryError("time", str(exc)) from exc

    fields = {*metrics, *dimensions}
    order_by = []
    raw_order = payload.get("order_by") or ()
    if isinstance(raw_order, Mapping):
        raw_order = [raw_order]
    for item in raw_order if isinstance(raw_order, list) else ():
        if not isinstance(item, Mapping):
            continue
        raw_field = str(item.get("field") or "").strip()
        field = _match_field(layer, raw_field, metrics, dimensions)
        if field not in fields:
            raise SemanticQueryError(
                "invalid",
                f"order_by.field「{raw_field}」必须是本次查询里的指标或维度",
                candidates=sorted(fields),
            )
        order_by.append(ResolvedOrder(field=field, desc=bool(item.get("desc"))))

    limit = payload.get("limit")
    if limit is not None:
        try:
            limit = int(limit)
        except (TypeError, ValueError) as exc:
            raise SemanticQueryError("invalid", "limit 必须是正整数") from exc
        if limit <= 0:
            raise SemanticQueryError("invalid", "limit 必须是正整数")
        limit = min(limit, MAX_LIMIT)
    return ResolvedQuery(
        metrics=metrics,
        dimensions=dimensions,
        filters=filters,
        time=time,
        order_by=tuple(order_by),
        limit=limit,
    )


def _names(payload: Mapping[str, Any], key: str) -> list[str]:
    value = payload.get(key) or []
    if isinstance(value, str):
        value = [value]
    if not isinstance(value, list):
        raise SemanticQueryError("invalid", f"semantic.{key} 必须是字符串数组")
    return [str(item).strip() for item in value if str(item).strip()]


def _filter_items(payload: Mapping[str, Any]) -> list[Mapping[str, Any]]:
    value = payload.get("filters") or []
    if isinstance(value, Mapping):
        value = [value]
    if not isinstance(value, list) or not all(isinstance(item, Mapping) for item in value):
        raise SemanticQueryError(
            "invalid", "semantic.filters 必须是数组，元素形如 {dimension, op, values}"
        )
    return value


def _metric_names(metric: Metric) -> tuple[str, ...]:
    return (metric.id, metric.label, *metric.aliases)


def _dimension_names(dimension: Dimension) -> tuple[str, ...]:
    return (dimension.id, dimension.label, *dimension.aliases)


def _resolve_metric(layer: SemanticLayer, name: str) -> str:
    key = norm_name(name)
    visible = [m for m in layer.metrics if not m.hidden]
    for metric in visible:
        if key in {norm_name(n) for n in _metric_names(metric)}:
            return metric.id
    candidates = _close(name, {n: m.id for m in visible for n in _metric_names(m)})
    raise SemanticQueryError(
        "unknown" if candidates else "out_of_scope",
        f"语义层没有指标「{name}」"
        + (f"，你是不是要找：{'、'.join(candidates)}" if candidates else "，它不在指标体系内"),
        candidates=candidates,
    )


def _resolve_dimension(layer: SemanticLayer, name: str) -> str:
    key = norm_name(name)
    for dim_id, (label, aliases) in _BUILTIN_LABELS.items():
        if key in {norm_name(n) for n in (dim_id, label, *aliases)}:
            return dim_id
    for dimension in layer.dimensions:
        if key in {norm_name(n) for n in _dimension_names(dimension)}:
            return dimension.id
    names = {n: d.id for d in layer.dimensions for n in _dimension_names(d)}
    names.update({k: k for k in BUILTIN_TIME_DIMENSIONS})
    candidates = _close(name, names)
    raise SemanticQueryError(
        "unknown" if candidates else "out_of_scope",
        f"语义层没有维度「{name}」"
        + (f"，你是不是要找：{'、'.join(candidates)}" if candidates else "，它不在维度体系内"),
        candidates=candidates,
    )


def _resolve_filter(
    layer: SemanticLayer, item: Mapping[str, Any], metrics: Sequence[str]
) -> ResolvedFilter:
    dimension_id = _resolve_dimension(layer, str(item.get("dimension") or ""))
    op = str(item.get("op") or "in").strip().lower()
    if op not in FILTER_OPS:
        raise SemanticQueryError("invalid", f"filters.op「{op}」不支持，可选 in / not_in / eq / ne")
    raw_values = item.get("values", item.get("value"))
    if isinstance(raw_values, (str, int, float)):
        raw_values = [raw_values]
    if not isinstance(raw_values, list) or not raw_values:
        raise SemanticQueryError("invalid", f"维度「{dimension_id}」的过滤缺少 values")
    if op in ("eq", "ne") and len(raw_values) != 1:
        raise SemanticQueryError("invalid", f"op={op} 只能给一个值；多个值请用 in / not_in")
    for metric_id in metrics:
        if dimension_id not in supported_dimensions(layer, metric_id):
            metric = layer.metric(metric_id)
            raise SemanticQueryError(
                "unsupported_dimension",
                f"指标「{metric.label if metric else metric_id}」不能按"
                f"「{_dimension_label(layer, dimension_id)}」过滤",
                candidates=supported_dimensions(layer, metric_id),
            )
    dimension = layer.dimension(dimension_id)
    values = tuple(_resolve_value(dimension, str(v).strip()) for v in raw_values)
    return ResolvedFilter(dimension=dimension_id, op=op, values=values)


def _resolve_value(dimension: Dimension | None, value: str) -> str:
    """枚举值别名归一；维度没列取值或没匹配上时原样保留（取值是开放的）。"""

    if dimension is None:
        return value
    key = norm_name(value)
    for alias, canonical in dimension.value_aliases.items():
        if key == norm_name(alias):
            return canonical
    for item in dimension.values:
        if key in {norm_name(n) for n in (item.value, item.label, *item.aliases) if n}:
            return item.value
    return value


def _match_field(
    layer: SemanticLayer, name: str, metrics: Sequence[str], dimensions: Sequence[str]
) -> str:
    key = norm_name(name)
    for metric_id in metrics:
        metric = layer.metric(metric_id)
        if metric and key in {norm_name(n) for n in _metric_names(metric)}:
            return metric_id
    for dimension_id in dimensions:
        if key == norm_name(dimension_id):
            return dimension_id
        dimension = layer.dimension(dimension_id)
        if dimension and key in {norm_name(n) for n in _dimension_names(dimension)}:
            return dimension_id
        if dimension_id in _BUILTIN_LABELS:
            label, aliases = _BUILTIN_LABELS[dimension_id]
            if key in {norm_name(n) for n in (label, *aliases)}:
                return dimension_id
    return name


def _dimension_label(layer: SemanticLayer, dimension_id: str) -> str:
    if dimension_id in _BUILTIN_LABELS:
        return _BUILTIN_LABELS[dimension_id][0]
    dimension = layer.dimension(dimension_id)
    return dimension.label if dimension else dimension_id


def _close(name: str, names: Mapping[str, str], limit: int = 5) -> list[str]:
    key = norm_name(name)
    by_norm = {norm_name(n): target for n, target in names.items()}
    hits = difflib.get_close_matches(key, list(by_norm), n=limit * 2, cutoff=0.5)
    # 子串包含也算候选（「达成」→「IMS 达成率」）
    hits += [n for n in by_norm if key and (key in n or n in key) and n not in hits]
    return list(dict.fromkeys(by_norm[h] for h in hits))[:limit]
