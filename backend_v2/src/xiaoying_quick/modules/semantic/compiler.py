"""语义查询编译：ResolvedQuery → 一条只读 SELECT。

编译规则（与设计文档 §2.3 对应）：
- 每个叶子指标落到自己的表上聚合：同一模型、同一时间口径的 simple 指标合并成一个子查询，
  模板指标各自一个子查询；子查询的列 = 请求维度 id + 指标 id。
- 有维度时先把各子查询的维度键 UNION 成键集，再逐个 LEFT JOIN，避免某一侧缺键时整行丢失；
  无维度时各子查询都只有一行，直接 CROSS JOIN。
- 派生指标的表达式在外层 SELECT 里递归内联。

定义里的 SQL 片段按 MySQL 书写（业务库就是 MySQL），目标方言不同时用 sqlglot 转译。
"""

from __future__ import annotations

import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field

import sqlglot
from sqlglot import exp

from .query import ResolvedFilter, ResolvedQuery
from .schema import Dimension, Measure, Metric, Model, SemanticLayer
from .scope import ScopeDenied, SemanticScope, scope_condition
from .timewin import TimeRange, TimeSpec, TimeSpecError, resolve_time

CANONICAL_DIALECT = "mysql"
_PLACEHOLDER = re.compile(r"\{([a-z][a-z0-9_]*)\}")
_TEMPLATE_SLOT = re.compile(r"\{\{\s*([a-z_]+)\s*\}\}")


class SemanticCompileError(ValueError):
    """定义本身有问题（引用了不存在的关联、模板占位符错误等），属于管理员要修的配置错误。"""


@dataclass(frozen=True)
class CompiledQuery:
    sql: str
    dialect: str
    metrics: tuple[str, ...]
    dimensions: tuple[str, ...]
    labels: Mapping[str, str]
    units: Mapping[str, str]
    time_ranges: Mapping[str, str] = field(default_factory=dict)
    anchor: str | None = None
    # 这次查询实际取数的语义模型；用来说明哪些数按数据范围过滤、哪些是公开数据的全量
    models: tuple[str, ...] = ()

    @property
    def columns(self) -> tuple[str, ...]:
        return (*self.dimensions, *self.metrics)


@dataclass
class _Subquery:
    alias: str
    sql: str
    metrics: list[str]


def compile_query(
    layer: SemanticLayer,
    query: ResolvedQuery,
    *,
    dialect: str | None = None,
    scope: SemanticScope | None = None,
) -> CompiledQuery:
    target = (dialect or layer.dialect or CANONICAL_DIALECT).lower()
    leaves: dict[str, Metric] = {}
    for metric_id in query.metrics:
        for leaf in layer.leaf_metrics(metric_id):
            leaves.setdefault(leaf.id, leaf)

    time_spec = _effective_time(layer, query.time, leaves.values())
    ranges: dict[tuple[str, str], TimeRange | None] = {}
    subqueries: list[_Subquery] = []
    leaf_alias: dict[str, str] = {}

    # simple：按 (模型, 时间口径) 合并
    groups: dict[tuple[str, str], list[Metric]] = {}
    for leaf in leaves.values():
        if leaf.type == "simple":
            groups.setdefault((leaf.model or "", leaf.time_scope), []).append(leaf)
    for (model_id, time_scope), metrics in groups.items():
        model = _model(layer, model_id)
        time_range = _range(layer, model, time_scope, time_spec, ranges)
        alias = f"q{len(subqueries)}"
        sql = _simple_subquery(layer, model, metrics, query, time_range, scope)
        subqueries.append(_Subquery(alias=alias, sql=sql, metrics=[m.id for m in metrics]))
        for metric in metrics:
            leaf_alias[metric.id] = alias
    for leaf in leaves.values():
        if leaf.type != "template":
            continue
        model = _model(layer, leaf.model or "")
        time_range = _range(layer, model, "window", time_spec, ranges)
        alias = f"q{len(subqueries)}"
        sql = _template_subquery(layer, model, leaf, query, time_range, scope)
        subqueries.append(_Subquery(alias=alias, sql=sql, metrics=[leaf.id]))
        leaf_alias[leaf.id] = alias

    sql = _assemble(layer, query, subqueries, leaf_alias)
    if target != CANONICAL_DIALECT:
        try:
            sql = sqlglot.transpile(sql, read=CANONICAL_DIALECT, write=target)[0]
        except sqlglot.errors.ParseError as exc:
            raise SemanticCompileError(f"编译结果无法转成 {target} 方言：{exc}") from exc

    labels = {metric_id: _label(layer, metric_id) for metric_id in query.metrics}
    labels.update({dim: _dimension_label(layer, dim) for dim in query.dimensions})
    units = {metric_id: (layer.metric(metric_id).unit if layer.metric(metric_id) else "")
             for metric_id in query.metrics}
    time_ranges = {
        f"{model_id}" + ("" if scope == "window" else f"({scope})"): (r.describe() if r else "不限时间")
        for (model_id, scope), r in ranges.items()
    }
    return CompiledQuery(
        sql=sql,
        dialect=target,
        metrics=query.metrics,
        dimensions=query.dimensions,
        labels=labels,
        units=units,
        time_ranges=time_ranges,
        anchor=time_spec.anchor,
        models=tuple(dict.fromkeys(leaf.model for leaf in leaves.values() if leaf.model)),
    )


# ---------------------------------------------------------------- 时间


def _effective_time(layer: SemanticLayer, spec: TimeSpec, leaves) -> TimeSpec:
    """没给 anchor 时，统一取所有相关模型数据最新月里最早的那个，保证各子查询同窗口。"""

    if spec.anchor or spec.start:
        return spec
    month_bounds: list[str] = []
    day_bounds: list[str] = []
    for leaf in leaves:
        model = layer.model(leaf.model or "")
        if model is None or model.time is None or leaf.time_scope == "none":
            continue
        boundary = layer.data_boundaries.get(model.id)
        if not boundary:
            continue
        (day_bounds if model.time.grain == "day" else month_bounds).append(boundary)
    if month_bounds:
        anchor = min(b[:7] for b in month_bounds)
        # 业务约定的默认月（如「最近完整月」）比各表边界更早时以约定为准
        if layer.default_anchor and layer.default_anchor[:7] < anchor:
            anchor = layer.default_anchor[:7]
    elif day_bounds:
        # 只涉及日表时按日取最新，月末预测这类指标要的是「截至最新一天」
        anchor = min(day_bounds)
    else:
        return spec
    return TimeSpec(window=spec.window, anchor=anchor)


def _range(
    layer: SemanticLayer,
    model: Model,
    scope: str,
    spec: TimeSpec,
    cache: dict[tuple[str, str], TimeRange | None],
) -> TimeRange | None:
    key = (model.id, scope)
    if key in cache:
        return cache[key]
    if model.time is None or scope == "none":
        cache[key] = None
        return None
    try:
        result = resolve_time(
            spec,
            grain=model.time.grain,
            boundary=layer.data_boundaries.get(model.id),
            scope=scope,
        )
    except TimeSpecError as exc:
        raise TimeSpecError(f"{model.label}：{exc}") from exc
    cache[key] = result
    return result


# ---------------------------------------------------------------- 子查询


class _Scope:
    """一个模型上的表达式展开：{t} → t，{join_id} → j_join_id，并记录用到了哪些关联。"""

    def __init__(self, model: Model) -> None:
        self.model = model
        self.used_joins: list[str] = []

    def expand(self, text: str, where: str) -> str:
        def replace(match: re.Match[str]) -> str:
            name = match.group(1)
            if name == "t":
                return "t"
            join = self.model.join(name)
            if join is None:
                raise SemanticCompileError(
                    f"{where} 引用了模型 {self.model.id} 没有的关联「{name}」"
                )
            if name not in self.used_joins:
                self.used_joins.append(name)
                # 关联条件里也可能引用别的关联
                self.expand(join.on, f"模型 {self.model.id} 的关联 {name}")
            return f"j_{name}"

        return _PLACEHOLDER.sub(replace, text)

    def join_clauses(self) -> str:
        parts = []
        for name in self.used_joins:
            join = self.model.join(name)
            assert join is not None
            on = self.expand(join.on, f"模型 {self.model.id} 的关联 {name}")
            parts.append(f"LEFT JOIN {join.table} j_{name} ON {on}")
        return " ".join(parts)


def _dimension_expr(layer: SemanticLayer, model: Model, dimension_id: str, scope: _Scope) -> str:
    if dimension_id in ("month", "year"):
        if model.time is None:
            raise SemanticCompileError(f"模型 {model.id} 没有时间列，不能按 {dimension_id} 拆分")
        expr = scope.expand(model.time.expr, f"模型 {model.id} 的时间列")
        length = 4 if dimension_id == "year" else 7
        if dimension_id == "month" and model.time.grain == "month":
            return expr
        return f"SUBSTRING({expr}, 1, {length})"
    dimension = layer.dimension(dimension_id)
    binding = dimension.bindings.get(model.id) if dimension else None
    if binding is None:
        raise SemanticCompileError(f"维度 {dimension_id} 没有绑定到模型 {model.id}")
    return scope.expand(binding.expr, f"维度 {dimension_id} 在模型 {model.id} 上的绑定")


def _filter_sql(layer: SemanticLayer, model: Model, item: ResolvedFilter, scope: _Scope) -> str:
    expr = _dimension_expr(layer, model, item.dimension, scope)
    dimension: Dimension | None = layer.dimension(item.dimension)
    value_map = (
        dimension.bindings[model.id].value_map
        if dimension is not None and model.id in dimension.bindings
        else {}
    )
    literals = [_literal(value_map.get(v, v)) for v in item.values]
    if item.op == "eq":
        return f"{expr} = {literals[0]}"
    if item.op == "ne":
        return f"{expr} <> {literals[0]}"
    keyword = "NOT IN" if item.op == "not_in" else "IN"
    return f"{expr} {keyword} ({', '.join(literals)})"


def _time_condition(model: Model, time_range: TimeRange | None, scope: _Scope) -> str | None:
    if time_range is None or model.time is None:
        return None
    expr = scope.expand(model.time.expr, f"模型 {model.id} 的时间列")
    return f"{expr} BETWEEN {_literal(time_range.start)} AND {_literal(time_range.end)}"


def _aggregate(measure: Measure, scope: _Scope, model: Model) -> str:
    where = f"度量 {model.id}.{measure.id}"
    value = scope.expand(measure.expr, where)
    if measure.filter:
        value = f"CASE WHEN {scope.expand(measure.filter, where)} THEN {value} END"
    if measure.agg == "count_distinct":
        return f"COUNT(DISTINCT {value})"
    return f"{measure.agg.upper()}({value})"


def _output_dimension_expr(
    layer: SemanticLayer, model: Model, dimension_id: str, scope: _Scope
) -> str:
    """分组输出用的维度表达式：有 value_map 时把表上的原始值映射回业务值。

    不映射的话，同一个 BU 在实际表上是 EN、在计划表上是 BIO，键集合并后会拆成两行。
    """

    expr = _dimension_expr(layer, model, dimension_id, scope)
    dimension = layer.dimension(dimension_id)
    binding = dimension.bindings.get(model.id) if dimension else None
    if binding is None or not binding.value_map:
        return expr
    branches = " ".join(
        f"WHEN {_literal(raw)} THEN {_literal(business)}"
        for business, raw in binding.value_map.items()
    )
    return f"CASE {expr} {branches} ELSE {expr} END"


def _scope_sql(
    layer: SemanticLayer, model: Model, data_scope: SemanticScope | None, scope: "_Scope"
) -> str | None:
    def expr_of(dimension_id: str) -> str | None:
        dimension = layer.dimension(dimension_id)
        if dimension is None or model.id not in dimension.bindings:
            return None
        return _dimension_expr(layer, model, dimension_id, scope)

    return scope_condition(layer, model, data_scope, expr_of, _literal)


def _simple_subquery(
    layer: SemanticLayer,
    model: Model,
    metrics: Sequence[Metric],
    query: ResolvedQuery,
    time_range: TimeRange | None,
    data_scope: SemanticScope | None = None,
) -> str:
    scope = _Scope(model)
    dims = [(d, _output_dimension_expr(layer, model, d, scope)) for d in query.dimensions]
    columns = [f"{expr} AS {_ident(d)}" for d, expr in dims]
    for metric in metrics:
        measure = model.measure(metric.measure or "")
        if measure is None:
            raise SemanticCompileError(f"指标 {metric.id} 引用了不存在的度量 {model.id}.{metric.measure}")
        columns.append(f"{_aggregate(measure, scope, model)} AS {_ident(metric.id)}")
    conditions = [c for c in (_time_condition(model, time_range, scope),) if c]
    conditions += [_filter_sql(layer, model, f, scope) for f in query.filters]
    scope_sql = _scope_sql(layer, model, data_scope, scope)
    if scope_sql:
        conditions.append(scope_sql)
    measures = [model.measure(m.measure or "") for m in metrics]
    if measures and all(m is not None and m.filter for m in measures):
        # 度量全带过滤时把条件提到 WHERE：否则按维度分组会冒出全空的组（如 VBP 实际按标的出现 Non-VBP 空行）
        conditions.append(
            " OR ".join(f"({scope.expand(m.filter, f'度量 {model.id}.{m.id}')})" for m in measures if m)
        )
    sql = f"SELECT {', '.join(columns)} FROM {model.table} t"
    joins = scope.join_clauses()
    if joins:
        sql += f" {joins}"
    if conditions:
        sql += " WHERE " + " AND ".join(f"({c})" for c in conditions)
    if dims:
        sql += " GROUP BY " + ", ".join(expr for _, expr in dims)
    return sql


def _template_subquery(
    layer: SemanticLayer,
    model: Model,
    metric: Metric,
    query: ResolvedQuery,
    time_range: TimeRange | None,
    data_scope: SemanticScope | None = None,
) -> str:
    scope = _Scope(model)
    dims = [(d, _output_dimension_expr(layer, model, d, scope)) for d in query.dimensions]
    filters = [_filter_sql(layer, model, f, scope) for f in query.filters]
    scope_sql = _scope_sql(layer, model, data_scope, scope)
    if scope_sql:
        if "{{filters}}" not in re.sub(r"\s+", "", metric.sql or ""):
            # 模板不接过滤占位符就没法套范围，宁可拒绝也不能放出全量
            raise ScopeDenied(f"模板指标「{metric.label}」没有 {{{{filters}}}} 占位符，无法按数据范围过滤")
        filters.append(scope_sql)
    slots: dict[str, str] = {
        "t": "t",
        "filters": "".join(f" AND ({c})" for c in filters),
        "dims_select": "".join(f"{expr} AS {_ident(d)}, " for d, expr in dims),
        "dims_group": "".join(f"{expr}, " for _, expr in dims),
        "dims_outer": "".join(f"{_ident(d)}, " for d, _ in dims),
        "group_by": ("GROUP BY " + ", ".join(expr for _, expr in dims)) if dims else "",
        "group_by_outer": ("GROUP BY " + ", ".join(_ident(d) for d, _ in dims)) if dims else "",
    }
    if time_range is not None:
        slots.update(
            time_start=_literal(time_range.start),
            time_end=_literal(time_range.end),
            ly_start=_literal(time_range.ly_start),
            ly_end=_literal(time_range.ly_end),
            period_start=_literal(time_range.period_start),
            period_end=_literal(time_range.period_end),
            ly_period_start=_literal(time_range.ly_period_start),
            ly_period_end=_literal(time_range.ly_period_end),
        )
    # joins 要在所有表达式展开之后再取，才能包含维度和过滤用到的关联
    slots["joins"] = scope.join_clauses()

    def fill(match: re.Match[str]) -> str:
        name = match.group(1)
        if name not in slots:
            raise SemanticCompileError(f"模板指标 {metric.id} 使用了未知或当前不可用的占位符 {{{{{name}}}}}")
        return slots[name]

    return _TEMPLATE_SLOT.sub(fill, metric.sql or "")


# ---------------------------------------------------------------- 外层


def _assemble(
    layer: SemanticLayer,
    query: ResolvedQuery,
    subqueries: Sequence[_Subquery],
    leaf_alias: Mapping[str, str],
) -> str:
    dims = list(query.dimensions)
    single = len(subqueries) == 1
    ctes = [f"{sq.alias} AS ({sq.sql})" for sq in subqueries]

    def leaf_ref(metric_id: str) -> str:
        return f"{leaf_alias[metric_id]}.{_ident(metric_id)}"

    select = []
    if dims and not single:
        union = " UNION ".join(
            f"SELECT {', '.join(_ident(d) for d in dims)} FROM {sq.alias}" for sq in subqueries
        )
        ctes.append(f"k AS ({union})")
        select += [f"k.{_ident(d)} AS {_ident(d)}" for d in dims]
        source = "k " + " ".join(
            f"LEFT JOIN {sq.alias} ON "
            + " AND ".join(f"k.{_ident(d)} <=> {sq.alias}.{_ident(d)}" for d in dims)
            for sq in subqueries
        )
    else:
        select += [f"{subqueries[0].alias}.{_ident(d)} AS {_ident(d)}" for d in dims]
        source = " CROSS JOIN ".join(sq.alias for sq in subqueries)
    for metric_id in query.metrics:
        select.append(f"{_metric_expr(layer, metric_id, leaf_ref)} AS {_ident(metric_id)}")

    sql = f"WITH {', '.join(ctes)} SELECT {', '.join(select)} FROM {source}"
    order = [f"{_ident(o.field)} {'DESC' if o.desc else 'ASC'}" for o in query.order_by]
    if not order and dims:
        order = [f"{_ident(d)} ASC" for d in dims]
    if order:
        sql += " ORDER BY " + ", ".join(order)
    if query.limit:
        sql += f" LIMIT {int(query.limit)}"
    return sql


def _metric_expr(layer: SemanticLayer, metric_id: str, leaf_ref, depth: int = 0) -> str:
    metric = layer.metric(metric_id)
    if metric is None:
        raise SemanticCompileError(f"指标 {metric_id} 不存在")
    if metric.type != "derived":
        return leaf_ref(metric_id)
    if depth > 16:
        raise SemanticCompileError(f"派生指标 {metric_id} 嵌套过深")
    return "(" + _PLACEHOLDER.sub(
        lambda m: _metric_expr(layer, m.group(1), leaf_ref, depth + 1), metric.expr or ""
    ) + ")"


# ---------------------------------------------------------------- 工具


def _model(layer: SemanticLayer, model_id: str) -> Model:
    model = layer.model(model_id)
    if model is None:
        raise SemanticCompileError(f"模型 {model_id} 不存在")
    return model


def _literal(value: str) -> str:
    return exp.Literal.string(str(value)).sql(dialect=CANONICAL_DIALECT)


def _ident(name: str) -> str:
    # id 已限定为小写字母/数字/下划线；加反引号防止与关键字冲突（如 year、month）
    return f"`{name}`"


def _label(layer: SemanticLayer, metric_id: str) -> str:
    metric = layer.metric(metric_id)
    return metric.label if metric else metric_id


def _dimension_label(layer: SemanticLayer, dimension_id: str) -> str:
    if dimension_id == "month":
        return "月份"
    if dimension_id == "year":
        return "年份"
    dimension = layer.dimension(dimension_id)
    return dimension.label if dimension else dimension_id
