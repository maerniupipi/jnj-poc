"""行级数据范围：用语义层维度表达「这个用户能看哪些行」，并在编译 / 改写 SQL 时强制套上。

范围由若干授权（grant）组成：授权之间是 OR；授权内同一维度的规则是 OR，不同维度之间是 AND。
scope=None 表示不受限；grants 为空表示无权限（一行都不能看）。
"""

from __future__ import annotations

import hashlib
import json
import re
from collections.abc import Callable
from dataclasses import dataclass

import sqlglot
from sqlglot import exp

from .query import SemanticQueryError
from .schema import Model, SemanticLayer

SCOPE_OPS = frozenset({"in", "prefix"})
_SIMPLE_COLUMN = re.compile(r"^\{t\}\.([A-Za-z_][A-Za-z0-9_]*)$")


@dataclass(frozen=True)
class ScopeRule:
    dimension: str
    op: str
    values: tuple[str, ...]


@dataclass(frozen=True)
class ScopeGrant:
    rules: tuple[ScopeRule, ...]
    label: str = ""


@dataclass(frozen=True)
class SemanticScope:
    grants: tuple[ScopeGrant, ...]

    @property
    def denied(self) -> bool:
        return not self.grants

    def fingerprint(self) -> str:
        payload = sorted(
            json.dumps(
                sorted([r.dimension, r.op, sorted(r.values)] for r in grant.rules),
                ensure_ascii=False,
            )
            for grant in self.grants
        )
        return hashlib.sha256(json.dumps(payload, ensure_ascii=False).encode()).hexdigest()[:16]

    def describe(self, label_of: Callable[[str], str] = lambda d: d) -> str:
        if self.denied:
            return "无数据权限"
        parts = []
        for grant in self.grants:
            rules = []
            for rule in grant.rules:
                values = "、".join(rule.values[:20]) + ("…" if len(rule.values) > 20 else "")
                verb = "以下列编码开头" if rule.op == "prefix" else "属于"
                rules.append(f"{label_of(rule.dimension)}{verb}「{values}」")
            text = " / ".join(rules) or "（空规则）"
            parts.append(f"{grant.label}：{text}" if grant.label else text)
        return "；或 ".join(parts)


class ScopeDenied(SemanticQueryError):
    def __init__(self, message: str) -> None:
        super().__init__("forbidden", message)


def scope_condition(
    layer: SemanticLayer,
    model: Model,
    scope: SemanticScope | None,
    dimension_expr: Callable[[str], str | None],
    literal: Callable[[str], str],
) -> str | None:
    """给某个模型生成范围条件；None 表示不需要过滤。

    dimension_expr(维度 id) 返回该维度在此模型上的表达式，没绑定返回 None；
    一条授权里有任何维度没绑定，这条授权就套不上（宁可少给，不能多给）。
    """

    if scope is None or model.public:
        return None
    if scope.denied:
        raise ScopeDenied("你的账号尚未获得数据范围授权，请联系管理员在「数据权限」中分配")
    grant_conditions = []
    for grant in scope.grants:
        # 同一维度的多条规则取 OR（「属于 A01」或「以 B 开头」是并集），不同维度之间取 AND
        by_dimension: dict[str, list[str]] = {}
        applicable = bool(grant.rules)
        for rule in grant.rules:
            expr = dimension_expr(rule.dimension)
            if expr is None:
                applicable = False
                break
            dimension = layer.dimension(rule.dimension)
            binding = dimension.bindings.get(model.id) if dimension else None
            value_map = binding.value_map if binding else {}
            by_dimension.setdefault(rule.dimension, []).append(_rule_sql(rule, expr, value_map, literal))
        if applicable:
            parts = [" OR ".join(f"({c})" for c in conds) for conds in by_dimension.values()]
            grant_conditions.append(" AND ".join(f"({p})" for p in parts))
    if not grant_conditions:
        dims = sorted({r.dimension for g in scope.grants for r in g.rules})
        labels = "、".join(_dimension_label(layer, d) for d in dims)
        raise ScopeDenied(
            f"「{model.label}」的数据无法按你的数据范围（{labels}）过滤，受限账号不能查询；"
            "如需开放，请管理员在语义层把该模型设为「公开数据」"
        )
    if len(grant_conditions) == 1:
        return grant_conditions[0]
    return " OR ".join(f"({c})" for c in grant_conditions)


def _rule_sql(rule: ScopeRule, expr: str, value_map, literal) -> str:
    values = [value_map.get(v, v) for v in rule.values]
    if not values:
        # 空规则 = 什么都不给
        return "1 = 0"
    if rule.op == "prefix":
        # 用 SUBSTRING 比较而不是 LIKE：编码里有 _ 或 % 也不用转义，方言转换也稳
        return " OR ".join(f"SUBSTRING({expr}, 1, {len(v)}) = {literal(v)}" for v in values)
    return f"{expr} IN ({', '.join(literal(v) for v in values)})"


def _dimension_label(layer: SemanticLayer, dimension_id: str) -> str:
    dimension = layer.dimension(dimension_id)
    return dimension.label if dimension else dimension_id


# ---------------------------------------------------------------- 直连 SQL 改写


def rewrite_sql_with_scope(
    sql: str, layer: SemanticLayer, scope: SemanticScope | None, *, dialect: str = "mysql"
) -> str:
    """把模型（或用户）手写 SQL 里的事实表替换成带范围条件的子查询。

    只改写语义模型对应的事实表；维表、日历等不是事实表的不动。事实表套不上范围、
    又不是公开数据时整条拒绝。只支持「{t}.列名」这种简单列绑定，复杂绑定按套不上处理。
    """

    if scope is None:
        return sql
    try:
        tree = sqlglot.parse_one(sql, read=dialect)
    except sqlglot.errors.ParseError as exc:
        raise ScopeDenied(f"SQL 无法解析，不能按数据范围执行：{exc}") from exc
    cte_names = {cte.alias_or_name.casefold() for cte in tree.find_all(exp.CTE)}
    by_table = {model.table.casefold(): model for model in layer.models}
    # 下面按名字跳过 CTE 引用；CTE 若与事实表同名，CTE 里面的真表也会被当成 CTE 跳过而漏掉条件
    shadowing = sorted(cte_names & set(by_table))
    if shadowing:
        raise ScopeDenied(
            f"SQL 里 WITH 定义的名字「{'、'.join(shadowing)}」与业务表同名，无法按数据范围执行，请换一个名字"
        )
    for table in list(tree.find_all(exp.Table)):
        name = table.name
        if not name or name.casefold() in cte_names:
            continue
        model = by_table.get(name.casefold())
        if model is None:
            continue

        def simple_column(dimension_id: str, _model=model) -> str | None:
            dimension = layer.dimension(dimension_id)
            binding = dimension.bindings.get(_model.id) if dimension else None
            match = _SIMPLE_COLUMN.match(binding.expr) if binding else None
            return match.group(1) if match else None

        condition = scope_condition(layer, model, scope, simple_column, _literal)
        if condition is None:
            continue
        alias = table.alias or name
        source = table.copy()
        source.set("alias", None)
        inner = exp.select("*").from_(source).where(
            sqlglot.parse_one(condition, read="mysql")
        )
        table.replace(
            exp.Subquery(this=inner, alias=exp.TableAlias(this=exp.to_identifier(alias)))
        )
    return tree.sql(dialect=dialect)


def _literal(value: str) -> str:
    return exp.Literal.string(str(value)).sql(dialect="mysql")
