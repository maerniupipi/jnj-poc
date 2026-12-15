"""语义层定义：模型、度量、维度、指标的结构与解析。

整份语义层是一个 JSON 文档（见 docs/superpowers/specs/2026-12-09-semantic-layer-design.md）。
这里只做结构解析与引用校验，不碰数据库；能不能真的编译、跑通交给 validation。
"""

from __future__ import annotations

import re
import unicodedata
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any

AGGREGATIONS = frozenset({"sum", "count", "count_distinct", "min", "max", "avg"})
METRIC_TYPES = frozenset({"simple", "derived", "template"})
TIME_SCOPES = frozenset({"window", "full_year", "none"})
GRAINS = frozenset({"month", "day"})
UNITS = frozenset({"amount", "ratio", "count", "quantity", "month", ""})

# 内置时间维度：由模型的 time.expr 派生，所有带时间的模型自动支持
BUILTIN_TIME_DIMENSIONS = ("month", "year")

_ID = re.compile(r"^[a-z][a-z0-9_]{0,63}$")
_METRIC_REF = re.compile(r"\{([a-z][a-z0-9_]*)\}")


def norm_name(text: str) -> str:
    """名称归一：全角转半角、忽略大小写与空白，用于别名匹配。"""

    return re.sub(r"\s+", "", unicodedata.normalize("NFKC", str(text)).casefold())


@dataclass(frozen=True)
class Measure:
    id: str
    agg: str
    expr: str
    filter: str | None = None


@dataclass(frozen=True)
class Join:
    id: str
    table: str
    on: str


@dataclass(frozen=True)
class ModelTime:
    expr: str
    grain: str = "month"


@dataclass(frozen=True)
class Model:
    id: str
    label: str
    table: str
    time: ModelTime | None
    joins: tuple[Join, ...] = ()
    measures: tuple[Measure, ...] = ()
    description: str = ""
    # 公开数据：受限账号查不到范围维度时也放行（如只有全公司整体值的 LT）
    public: bool = False

    def measure(self, measure_id: str) -> Measure | None:
        return next((item for item in self.measures if item.id == measure_id), None)

    def join(self, join_id: str) -> Join | None:
        return next((item for item in self.joins if item.id == join_id), None)


@dataclass(frozen=True)
class DimensionValue:
    value: str
    label: str = ""
    aliases: tuple[str, ...] = ()


@dataclass(frozen=True)
class DimensionBinding:
    expr: str
    value_map: Mapping[str, str] = field(default_factory=dict)


@dataclass(frozen=True)
class Dimension:
    id: str
    label: str
    aliases: tuple[str, ...] = ()
    description: str = ""
    values: tuple[DimensionValue, ...] = ()
    bindings: Mapping[str, DimensionBinding] = field(default_factory=dict)
    value_aliases: Mapping[str, str] = field(default_factory=dict)


@dataclass(frozen=True)
class Metric:
    id: str
    type: str
    label: str
    aliases: tuple[str, ...] = ()
    description: str = ""
    unit: str = ""
    hidden: bool = False
    # simple
    model: str | None = None
    measure: str | None = None
    time_scope: str = "window"
    # derived
    expr: str | None = None
    # template
    sql: str | None = None
    dimensions: tuple[str, ...] = ()

    def references(self) -> tuple[str, ...]:
        if self.type != "derived" or not self.expr:
            return ()
        return tuple(dict.fromkeys(_METRIC_REF.findall(self.expr)))


@dataclass(frozen=True)
class SemanticLayer:
    models: tuple[Model, ...]
    dimensions: tuple[Dimension, ...]
    metrics: tuple[Metric, ...]
    dialect: str = "mysql"
    data_boundaries: Mapping[str, str] = field(default_factory=dict)
    default_anchor: str | None = None

    def model(self, model_id: str) -> Model | None:
        return next((item for item in self.models if item.id == model_id), None)

    def dimension(self, dimension_id: str) -> Dimension | None:
        return next((item for item in self.dimensions if item.id == dimension_id), None)

    def metric(self, metric_id: str) -> Metric | None:
        return next((item for item in self.metrics if item.id == metric_id), None)

    def leaf_metrics(self, metric_id: str) -> tuple[Metric, ...]:
        """展开派生指标，返回最终落到表上的 simple / template 指标（去重、保序）。"""

        seen: dict[str, Metric] = {}

        def walk(current: str, stack: tuple[str, ...]) -> None:
            metric = self.metric(current)
            if metric is None or current in stack:
                return
            if metric.type == "derived":
                for ref in metric.references():
                    walk(ref, (*stack, current))
            else:
                seen.setdefault(metric.id, metric)

        walk(metric_id, ())
        return tuple(seen.values())

    def metric_models(self, metric: Metric) -> tuple[str, ...]:
        return tuple(dict.fromkeys(leaf.model for leaf in self.leaf_metrics(metric.id) if leaf.model))


def parse_layer(raw: Any) -> tuple[SemanticLayer | None, list[str]]:
    """解析语义层 JSON。返回 (layer, errors)，errors 非空时 layer 为 None。"""

    errors: list[str] = []
    if not isinstance(raw, Mapping):
        return None, ["语义层必须是 JSON 对象"]

    models = tuple(_parse_model(item, errors) for item in _list(raw.get("models"), "models", errors))
    dimensions = tuple(
        _parse_dimension(item, errors) for item in _list(raw.get("dimensions"), "dimensions", errors)
    )
    metrics = tuple(
        _parse_metric(item, errors) for item in _list(raw.get("metrics"), "metrics", errors)
    )
    dialect = str(raw.get("dialect") or "mysql")
    boundaries_raw = raw.get("data_boundaries") or {}
    boundaries = (
        {str(k): str(v) for k, v in boundaries_raw.items()}
        if isinstance(boundaries_raw, Mapping)
        else {}
    )
    if errors:
        return None, errors

    default_anchor = str(raw.get("default_anchor") or "").strip() or None
    if default_anchor and not re.match(r"^\d{4}-\d{2}$", default_anchor):
        errors.append(f"default_anchor「{default_anchor}」格式不对，应为 YYYY-MM")
        return None, errors
    layer = SemanticLayer(
        models=models,
        dimensions=dimensions,
        metrics=metrics,
        dialect=dialect,
        data_boundaries=boundaries,
        default_anchor=default_anchor,
    )
    _check_references(layer, errors)
    return (None, errors) if errors else (layer, [])


def _list(value: Any, name: str, errors: list[str]) -> Sequence[Mapping[str, Any]]:
    if value is None:
        return ()
    if not isinstance(value, list) or not all(isinstance(item, Mapping) for item in value):
        errors.append(f"{name} 必须是对象数组")
        return ()
    return value


def _text(item: Mapping[str, Any], key: str) -> str:
    value = item.get(key)
    return str(value).strip() if value is not None else ""


def _texts(item: Mapping[str, Any], key: str) -> tuple[str, ...]:
    value = item.get(key) or ()
    if isinstance(value, str):
        value = [value]
    return tuple(str(v).strip() for v in value if str(v).strip())


def _check_id(kind: str, value: str, errors: list[str]) -> None:
    if not _ID.match(value):
        errors.append(f"{kind} id「{value}」不合法：须小写字母开头，只含小写字母、数字、下划线")


def _parse_model(item: Mapping[str, Any], errors: list[str]) -> Model:
    model_id = _text(item, "id")
    _check_id("模型", model_id, errors)
    table = _text(item, "table")
    if not table:
        errors.append(f"模型 {model_id} 缺少 table")
    time_raw = item.get("time")
    time = None
    if isinstance(time_raw, Mapping) and _text(time_raw, "expr"):
        grain = _text(time_raw, "grain") or "month"
        if grain not in GRAINS:
            errors.append(f"模型 {model_id} 的时间粒度 {grain} 不支持（month / day）")
        time = ModelTime(expr=_text(time_raw, "expr"), grain=grain)
    joins = []
    for join in _list(item.get("joins"), f"模型 {model_id} 的 joins", errors):
        join_id = _text(join, "id")
        _check_id(f"模型 {model_id} 的关联", join_id, errors)
        if join_id == "t":
            errors.append(f"模型 {model_id} 的关联 id 不能用保留字 t")
        if not _text(join, "table") or not _text(join, "on"):
            errors.append(f"模型 {model_id} 的关联 {join_id} 缺少 table 或 on")
        joins.append(Join(id=join_id, table=_text(join, "table"), on=_text(join, "on")))
    measures = []
    for measure in _list(item.get("measures"), f"模型 {model_id} 的 measures", errors):
        measure_id = _text(measure, "id")
        _check_id(f"模型 {model_id} 的度量", measure_id, errors)
        agg = _text(measure, "agg")
        if agg not in AGGREGATIONS:
            errors.append(
                f"度量 {model_id}.{measure_id} 的 agg「{agg}」不支持（{', '.join(sorted(AGGREGATIONS))}）"
            )
        if not _text(measure, "expr"):
            errors.append(f"度量 {model_id}.{measure_id} 缺少 expr")
        measures.append(
            Measure(
                id=measure_id,
                agg=agg,
                expr=_text(measure, "expr"),
                filter=_text(measure, "filter") or None,
            )
        )
    _check_unique(f"模型 {model_id} 的度量", [m.id for m in measures], errors)
    _check_unique(f"模型 {model_id} 的关联", [j.id for j in joins], errors)
    return Model(
        id=model_id,
        label=_text(item, "label") or model_id,
        table=table,
        time=time,
        joins=tuple(joins),
        measures=tuple(measures),
        description=_text(item, "description"),
        public=bool(item.get("public")),
    )


def _parse_dimension(item: Mapping[str, Any], errors: list[str]) -> Dimension:
    dimension_id = _text(item, "id")
    _check_id("维度", dimension_id, errors)
    if dimension_id in BUILTIN_TIME_DIMENSIONS:
        errors.append(f"维度 id「{dimension_id}」是内置时间维度，不能重复定义")
    values = []
    for value in _list(item.get("values"), f"维度 {dimension_id} 的 values", errors):
        if not _text(value, "value"):
            errors.append(f"维度 {dimension_id} 有取值缺少 value")
        values.append(
            DimensionValue(
                value=_text(value, "value"),
                label=_text(value, "label"),
                aliases=_texts(value, "aliases"),
            )
        )
    bindings: dict[str, DimensionBinding] = {}
    raw_bindings = item.get("bindings") or {}
    if not isinstance(raw_bindings, Mapping):
        errors.append(f"维度 {dimension_id} 的 bindings 必须是对象")
        raw_bindings = {}
    for model_id, binding in raw_bindings.items():
        if not isinstance(binding, Mapping) or not _text(binding, "expr"):
            errors.append(f"维度 {dimension_id} 在模型 {model_id} 上的绑定缺少 expr")
            continue
        value_map = binding.get("value_map") or {}
        if not isinstance(value_map, Mapping):
            errors.append(f"维度 {dimension_id} 在模型 {model_id} 上的 value_map 必须是对象")
            value_map = {}
        bindings[str(model_id)] = DimensionBinding(
            expr=_text(binding, "expr"),
            value_map={str(k): str(v) for k, v in value_map.items()},
        )
    raw_va = item.get("value_aliases") or {}
    if not isinstance(raw_va, Mapping):
        errors.append(f"维度 {dimension_id} 的 value_aliases 必须是对象")
        raw_va = {}
    value_aliases = {str(k): str(v) for k, v in raw_va.items() if k and v}
    return Dimension(
        id=dimension_id,
        label=_text(item, "label") or dimension_id,
        aliases=_texts(item, "aliases"),
        description=_text(item, "description"),
        values=tuple(values),
        bindings=bindings,
        value_aliases=value_aliases,
    )


def _parse_metric(item: Mapping[str, Any], errors: list[str]) -> Metric:
    metric_id = _text(item, "id")
    _check_id("指标", metric_id, errors)
    metric_type = _text(item, "type")
    if metric_type not in METRIC_TYPES:
        errors.append(f"指标 {metric_id} 的 type「{metric_type}」不支持（simple / derived / template）")
    unit = _text(item, "unit")
    if unit not in UNITS:
        errors.append(f"指标 {metric_id} 的 unit「{unit}」不支持")
    time_scope = _text(item, "time_scope") or "window"
    if time_scope not in TIME_SCOPES:
        errors.append(f"指标 {metric_id} 的 time_scope「{time_scope}」不支持")
    metric = Metric(
        id=metric_id,
        type=metric_type,
        label=_text(item, "label") or metric_id,
        aliases=_texts(item, "aliases"),
        description=_text(item, "description"),
        unit=unit,
        hidden=bool(item.get("hidden")),
        model=_text(item, "model") or None,
        measure=_text(item, "measure") or None,
        time_scope=time_scope,
        expr=_text(item, "expr") or None,
        sql=_text(item, "sql") or None,
        dimensions=_texts(item, "dimensions"),
    )
    if metric_type == "simple" and (not metric.model or not metric.measure):
        errors.append(f"简单指标 {metric_id} 须同时指定 model 与 measure")
    if metric_type == "derived" and not metric.references():
        errors.append(f"派生指标 {metric_id} 的 expr 须用 {{指标id}} 引用其他指标")
    if metric_type == "template" and (not metric.sql or not metric.model):
        errors.append(f"模板指标 {metric_id} 须同时指定 model 与 sql")
    return metric


def _check_unique(kind: str, ids: Sequence[str], errors: list[str]) -> None:
    seen: set[str] = set()
    for value in ids:
        if value in seen:
            errors.append(f"{kind} id「{value}」重复")
        seen.add(value)


def _check_references(layer: SemanticLayer, errors: list[str]) -> None:
    _check_unique("模型", [m.id for m in layer.models], errors)
    _check_unique("维度", [d.id for d in layer.dimensions], errors)
    _check_unique("指标", [m.id for m in layer.metrics], errors)
    model_ids = {m.id for m in layer.models}
    dimension_ids = {d.id for d in layer.dimensions} | set(BUILTIN_TIME_DIMENSIONS)

    for dimension in layer.dimensions:
        for model_id in dimension.bindings:
            if model_id not in model_ids:
                errors.append(f"维度 {dimension.id} 绑定了不存在的模型 {model_id}")

    for metric in layer.metrics:
        if metric.type in ("simple", "template") and metric.model and metric.model not in model_ids:
            errors.append(f"指标 {metric.id} 引用了不存在的模型 {metric.model}")
            continue
        if metric.type == "simple" and metric.model and metric.measure:
            model = layer.model(metric.model)
            if model is not None and model.measure(metric.measure) is None:
                errors.append(f"指标 {metric.id} 引用了不存在的度量 {metric.model}.{metric.measure}")
            if model is not None and model.time is None and metric.time_scope != "none":
                errors.append(f"指标 {metric.id} 所在模型 {metric.model} 没有时间列，time_scope 须为 none")
        if metric.type == "template":
            for dimension_id in metric.dimensions:
                if dimension_id not in dimension_ids:
                    errors.append(f"模板指标 {metric.id} 声明了不存在的维度 {dimension_id}")
        for ref in metric.references():
            if layer.metric(ref) is None:
                errors.append(f"派生指标 {metric.id} 引用了不存在的指标 {ref}")

    for metric in layer.metrics:
        cycle = _find_cycle(layer, metric.id)
        if cycle:
            errors.append(f"派生指标存在循环引用：{' → '.join(cycle)}")
            break


def _find_cycle(layer: SemanticLayer, start: str) -> list[str] | None:
    def walk(current: str, path: list[str]) -> list[str] | None:
        metric = layer.metric(current)
        if metric is None:
            return None
        for ref in metric.references():
            if ref in path:
                return [*path[path.index(ref) :], ref]
            found = walk(ref, [*path, ref])
            if found:
                return found
        return None

    return walk(start, [start])
