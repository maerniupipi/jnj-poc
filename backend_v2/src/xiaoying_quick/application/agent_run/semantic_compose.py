"""query_db(compose=...) 的准备阶段：各子问题经语义层编译并逐一验证，再拼成一条 SQL 一次执行。

用于嵌套问题：后一步依赖前一步筛出的集合。子查询的中间行不进入对话，只返回最外层 SQL 的结果。
"""

from __future__ import annotations

import re
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any

import sqlglot
from sqlglot import exp
from sqlglot.errors import ParseError

from xiaoying_quick.modules.agent import AgentToolContext, ToolCallResult
from xiaoying_quick.application.data_scope import scope_note, scope_summary
from xiaoying_quick.modules.semantic import (
    ScopeDenied,
    SemanticCompileError,
    SemanticQueryError,
    TimeSpecError,
    compile_query,
    resolve_query,
    rewrite_sql_with_scope,
)

from .semantic_exec import SEMANTIC_PARAMETER, PreparedSemanticQuery

_NAME = re.compile(r"^[a-z][a-z0-9_]{0,31}$")
# 各子查询自带的 CTE 提到最外层时统一加这个前缀，结果集名不得占用
_INNER_PREFIX = "sub_"


@dataclass(frozen=True)
class _ResultSet:
    name: str
    sql: str
    columns: tuple[str, ...]


class _ComposeError(ValueError):
    def __init__(self, message: str, part: str | None = None) -> None:
        super().__init__(message)
        self.part = part


def _q(name: str, dialect: str) -> str:
    return exp.to_identifier(name, quoted=True).sql(dialect=dialect)


def _literal(value: Any, dialect: str) -> str:
    if isinstance(value, str):
        return exp.Literal.string(value).sql(dialect=dialect)
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        return exp.Literal.number(value).sql(dialect=dialect)
    raise _ComposeError(f"periods 里的取值只能是字符串或数字：{value!r}")


def _missing(source: _ResultSet, columns: list[str]) -> str | None:
    absent = [column for column in columns if column not in source.columns]
    if not absent:
        return None
    return f"列 {'、'.join(absent)} 不在结果集 {source.name} 中；可用列：{'、'.join(source.columns)}"


def _consecutive_growth(source: _ResultSet, args: Mapping[str, Any], dialect: str) -> str:
    """各主体在给定各期上逐期严格递增，输出满足条件的主体列。"""

    entity = str(args.get("entity") or "").strip()
    period = str(args.get("period") or "").strip()
    value = str(args.get("value") or "").strip()
    periods = list(args.get("periods") or [])
    problem = _missing(source, [entity, period, value])
    if problem:
        raise _ComposeError(f"模板 consecutive_growth：{problem}")
    if len(periods) < 2:
        raise _ComposeError("模板 consecutive_growth 的 periods 至少给两期；连续 N 期增长要给 N+1 期")
    table = _q(source.name, dialect)
    joins: list[str] = []
    conditions = [f"a0.{_q(period, dialect)} = {_literal(periods[0], dialect)}"]
    for index, point in enumerate(periods[1:], start=1):
        joins.append(
            f"JOIN {table} AS a{index} ON a{index}.{_q(entity, dialect)} = a0.{_q(entity, dialect)} "
            f"AND a{index}.{_q(period, dialect)} = {_literal(point, dialect)}"
        )
        conditions.append(f"a{index}.{_q(value, dialect)} > a{index - 1}.{_q(value, dialect)}")
    return (
        f"SELECT DISTINCT a0.{_q(entity, dialect)} AS {_q(entity, dialect)} FROM {table} AS a0 "
        f"{' '.join(joins)} WHERE {' AND '.join(conditions)}"
    )


def _share(source: _ResultSet, args: Mapping[str, Any], dialect: str) -> str:
    """某数值列在分组内的占比，保留输入的全部列。"""

    value = str(args.get("value") or "").strip()
    partition = [str(column).strip() for column in args.get("partition_by") or [] if str(column).strip()]
    problem = _missing(source, [value, *partition])
    if problem:
        raise _ComposeError(f"模板 share：{problem}")
    window = f"PARTITION BY {', '.join(_q(column, dialect) for column in partition)}" if partition else ""
    column = _q(value, dialect)
    return (
        f"SELECT s.*, s.{column} / NULLIF(SUM(s.{column}) OVER ({window}), 0) "
        f"AS {_q(f'{value}_share', dialect)} FROM {_q(source.name, dialect)} AS s"
    )


_TEMPLATES = {"consecutive_growth": _consecutive_growth, "share": _share}

COMPOSE_PARAMETER: dict[str, Any] = {
    "type": "object",
    "description": (
        "嵌套问题的拼接查询：后一步依赖前一步筛出的集合时用它。parts 里每个子问题各自按语义层编译并验证，"
        "再按 sql 写的最外层 SELECT 拼成一条语句一次执行；子查询的中间行不进入对话，只返回最终结果。"
        "互相独立的并列问题不要用它，各自用 semantic 查询。"
    ),
    "properties": {
        "parts": {
            "type": "array",
            "description": "子问题（语义层查询），依次生成结果集 p1、p2…；可用 name 另起名字",
            "items": {
                "type": "object",
                "properties": {
                    "name": {
                        "type": "string",
                        "description": "结果集名，小写字母开头，只含小写字母、数字、下划线",
                    },
                    **SEMANTIC_PARAMETER["properties"],
                },
                "required": ["metrics"],
            },
        },
        "sql_parts": {
            "type": "array",
            "description": "已有的只读 SELECT（如实验室返回的维度真值探测 SQL），每个生成一个结果集",
            "items": {
                "type": "object",
                "properties": {
                    "name": {"type": "string"},
                    "sql": {"type": "string", "description": "一条完整的只读 SELECT"},
                },
                "required": ["name", "sql"],
            },
        },
        "templates": {
            "type": "array",
            "description": "按内置模板从已有结果集再生成结果集（可选，补充手写 sql）",
            "items": {
                "type": "object",
                "properties": {
                    "name": {"type": "string", "description": "新结果集名"},
                    "use": {
                        "type": "string",
                        "enum": sorted(_TEMPLATES),
                        "description": (
                            "consecutive_growth=按 period 逐期严格递增的主体；"
                            "share=某数值列在分组内的占比"
                        ),
                    },
                    "input": {"type": "string", "description": "输入结果集名"},
                    "entity": {"type": "string", "description": "consecutive_growth：主体列，如 hospital"},
                    "period": {"type": "string", "description": "consecutive_growth：时间列，如 month"},
                    "value": {
                        "type": "string",
                        "description": "用于逐期比较（consecutive_growth）或求占比（share）的数值列",
                    },
                    "periods": {
                        "type": "array",
                        "items": {"type": "string"},
                        "description": (
                            "consecutive_growth：按先后顺序列出各期取值，整体逐期严格递增；"
                            "连续 N 期增长要给 N+1 期"
                        ),
                    },
                    "partition_by": {
                        "type": "array",
                        "items": {"type": "string"},
                        "description": "share：在这些列的分组内计算占比；不给则算整体占比",
                    },
                },
                "required": ["name", "use", "input"],
            },
        },
        "sql": {
            "type": "string",
            "description": (
                "最外层 SELECT：FROM / JOIN 只能引用上面定义的结果集名，不能直接写业务表；可以自己再写 WITH"
            ),
        },
    },
    "required": ["sql"],
}


def prepare_composed_query(
    context: AgentToolContext, arguments: Any
) -> PreparedSemanticQuery | ToolCallResult:
    """拼接查询的准备阶段；执行与结果格式化仍由 query_db 完成，下游识别方式不变。"""

    published = _dependency(context, "semantic_layer")
    if not published:
        return ToolCallResult(
            ok=False,
            output="语义层未启用（没有已发布版本），无法拼接查询。",
            payload={"semantic_error": {"kind": "disabled"}},
        )
    executor = _dependency(context, "semantic_executor")
    if executor is None:
        return ToolCallResult(
            ok=False,
            output="语义层没有可用的直连数据源，无法执行拼接出的 SQL。",
            payload={"semantic_error": {"kind": "no_executor"}},
        )
    layer, version = published
    dialect = executor.dialect
    # 行级数据范围：子问题编译时注入，手写结果集和外层 sql 走改写；None = 不受限
    data_scope = _dependency(context, "data_scope")
    outer_sql = ""
    if isinstance(arguments, Mapping):
        outer_sql = str(arguments.get("sql") or "").strip().rstrip(";").strip()
    if not outer_sql:
        return ToolCallResult(
            ok=False,
            output=(
                "拼接查询缺少最外层 sql：请把子问题放进 parts，"
                "并用一条只引用结果集名的 SELECT 把它们拼起来。"
            ),
            payload={"semantic_error": {"kind": "compose"}, "semantic": {"version": version}},
        )
    try:
        result_sets, inner_ctes, info = _result_sets(layer, arguments, dialect, executor, data_scope)
        # 外层只能引用结果集，这里主要拦住「WITH 业务表名 AS (...)」这种借 CTE 名夹带真表的写法
        outer_sql = rewrite_sql_with_scope(outer_sql, layer, data_scope, dialect=dialect)
        final_sql = _final_sql(outer_sql, result_sets, inner_ctes, dialect)
    except ScopeDenied as exc:
        # 与单条语义查询一致：权限拒绝不给兜底路，改走别的取数方式就等于绕过范围
        return ToolCallResult(
            ok=False,
            output=f"数据范围限制：{exc.message}。请如实告知用户，不要改用其他方式取数。",
            payload={"semantic_error": exc.as_payload(), "data_scope": scope_summary(data_scope, layer)},
        )
    except _ComposeError as exc:
        return ToolCallResult(
            ok=False,
            output=f"拼接查询未通过：{exc}",
            payload={
                "semantic_error": {"kind": "compose", "message": str(exc), "part": exc.part},
                "semantic": {"version": version},
            },
        )
    described = "；".join(f"{rs.name}({', '.join(rs.columns)})" for rs in result_sets)
    note, public_models = scope_note(data_scope, layer, info["models"])
    header = (
        f"语义层 v{version} 拼接查询：{len(result_sets)} 个子查询各自编译并验证后拼成一条 SQL，"
        f"直连执行（{executor.label}）。{note}结果集：{described}。比率列为小数。\n"
    )
    payload = {
        "semantic": {
            "version": version,
            "query": {"compose": arguments},
            "metrics": info["metrics"],
            "dimensions": [],
            "labels": info["labels"],
            "units": info["units"],
            "time_ranges": info["time_ranges"],
            "compose": {
                "result_sets": [
                    {"name": rs.name, "columns": list(rs.columns)} for rs in result_sets
                ],
                "sql": outer_sql,
            },
        },
        "data_scope": {**scope_summary(data_scope, layer), "public_models": public_models},
    }
    return PreparedSemanticQuery(
        sql=final_sql,
        execute=executor.execute,
        dialect=dialect,
        payload=payload,
        header=header,
        error_hint=f"拼接查询各结果集的可用列：{described}。请核对最外层 sql 用到的表名和列名。",
    )


def _result_sets(
    layer, arguments: Mapping[str, Any], dialect: str, executor, scope=None
) -> tuple[list[_ResultSet], list[str], dict[str, Any]]:
    result_sets: list[_ResultSet] = []
    inner_ctes: list[str] = []
    labels: dict[str, str] = {}
    units: dict[str, str] = {}
    time_ranges: dict[str, str] = {}
    metrics: list[str] = []
    models: list[str] = []
    serial = 0

    def define(name: str, statement: exp.Expression) -> None:
        nonlocal serial
        serial += 1
        query_sql, hoisted = _flatten(statement, serial, dialect)
        inner_ctes.extend(hoisted)
        columns = _probe(executor, inner_ctes, result_sets, query_sql, name)
        result_sets.append(_ResultSet(name, query_sql, columns))

    for number, part in enumerate(_items(arguments.get("parts")), start=1):
        name = _part_name(part.get("name"), f"p{number}", result_sets)
        try:
            compiled = compile_query(layer, resolve_query(layer, part), dialect=dialect, scope=scope)
        except ScopeDenied:
            raise
        except SemanticQueryError as exc:
            raise _ComposeError(_part_error_text(name, exc), part=name) from exc
        except (TimeSpecError, SemanticCompileError) as exc:
            raise _ComposeError(f"子问题 {name} 无法编译：{exc}", part=name) from exc
        define(name, _statement(compiled.sql, dialect, f"子问题 {name}"))
        labels.update(compiled.labels)
        units.update(compiled.units)
        metrics.extend(metric for metric in compiled.metrics if metric not in metrics)
        models.extend(model for model in compiled.models if model not in models)
        time_ranges.update({f"{name}:{model}": text for model, text in compiled.time_ranges.items()})

    for part in _items(arguments.get("sql_parts")):
        name = _part_name(part.get("name"), "", result_sets)
        sql = str(part.get("sql") or "").strip().rstrip(";").strip()
        if not sql:
            raise _ComposeError(f"结果集 {name} 缺少 sql", part=name)
        sql = rewrite_sql_with_scope(sql, layer, scope, dialect=dialect)
        define(name, _statement(sql, dialect, f"结果集 {name}"))

    for spec in _items(arguments.get("templates")):
        name = _part_name(spec.get("name"), "", result_sets)
        builder = _TEMPLATES.get(str(spec.get("use") or ""))
        if builder is None:
            raise _ComposeError(
                f"结果集 {name} 用了不支持的模板 {spec.get('use')!r}；"
                f"可用模板：{'、'.join(sorted(_TEMPLATES))}",
                part=name,
            )
        source = next((rs for rs in result_sets if rs.name == str(spec.get("input") or "")), None)
        if source is None:
            raise _ComposeError(
                f"模板 {name} 的 input 不是已定义的结果集：{spec.get('input')!r}；"
                f"可用：{'、'.join(rs.name for rs in result_sets) or '无'}",
                part=name,
            )
        define(name, _statement(builder(source, spec, dialect), dialect, f"模板 {name}"))

    info = {"labels": labels, "units": units, "time_ranges": time_ranges, "metrics": metrics, "models": models}
    return result_sets, inner_ctes, info


def _items(value: Any) -> list[Mapping[str, Any]]:
    if not isinstance(value, list):
        return []
    return [item for item in value if isinstance(item, Mapping)]


def _part_name(raw: Any, default: str, taken: list[_ResultSet]) -> str:
    name = str(raw or "").strip() or default
    if not name:
        raise _ComposeError("sql_parts 和 templates 的每一项都要有 name")
    if not _NAME.match(name):
        raise _ComposeError(
            f"结果集名 {name!r} 不合法：小写字母开头，只含小写字母、数字、下划线，最长 32 个字符"
        )
    if name.startswith(_INNER_PREFIX):
        raise _ComposeError(f"结果集名 {name!r} 不能以 {_INNER_PREFIX} 开头（保留给内层）")
    if any(rs.name == name for rs in taken):
        raise _ComposeError(f"结果集名 {name!r} 重复")
    return name


def _statement(sql: str, dialect: str, label: str) -> exp.Expression:
    try:
        statements = [item for item in sqlglot.parse(sql, read=dialect) if item is not None]
    except (ParseError, ValueError) as exc:
        raise _ComposeError(f"{label} 的 SQL 无法解析：{str(exc)[:200]}") from exc
    if len(statements) != 1:
        raise _ComposeError(f"{label} 只能是一条 SQL 语句")
    statement = statements[0]
    if not isinstance(statement, (exp.Select, exp.Union)):
        raise _ComposeError(f"{label} 必须是一条 SELECT")
    return statement


def _flatten(statement: exp.Expression, serial: int, dialect: str) -> tuple[str, list[str]]:
    """把语句自带的 CTE 改名后提到最外层，返回（去掉 WITH 的查询，提出的 CTE 文本）。"""

    hoisted: list[str] = []
    ctes = list(statement.ctes)
    for cte in ctes:
        old, new = cte.alias, f"{_INNER_PREFIX}{serial}_{cte.alias}"
        cte.set("alias", exp.TableAlias(this=new))
        for table in statement.find_all(exp.Table):
            if table.name == old:
                table.set("this", exp.to_identifier(new))
        for column in statement.find_all(exp.Column):
            if column.table == old:
                column.set("table", exp.to_identifier(new))
        hoisted.append(f"{new} AS ({cte.this.sql(dialect=dialect)})")
    if ctes:
        statement.set("with_", None)
    return statement.sql(dialect=dialect), hoisted


def _probe(
    executor, inner_ctes: list[str], defined: list[_ResultSet], sql: str, name: str
) -> tuple[str, ...]:
    """零行探测：只确认这段 SQL 能在数据源上执行并取回列名，不带任何行。"""

    ctes = [*inner_ctes, *(f"{rs.name} AS ({rs.sql})" for rs in defined)]
    prefix = f"WITH {', '.join(ctes)} " if ctes else ""
    try:
        columns, _rows, _truncated, _ms = executor.execute(
            f"{prefix}SELECT * FROM ({sql}) AS compose_probe LIMIT 0", 1
        )
    except Exception as exc:  # noqa: BLE001 — 数据源报错原样指到出错的子查询
        raise _ComposeError(f"子查询 {name} 在数据源上执行失败：{str(exc)[:300]}", part=name) from exc
    return tuple(str(column) for column in columns)


def _final_sql(
    outer_sql: str, result_sets: list[_ResultSet], inner_ctes: list[str], dialect: str
) -> str:
    outer = _statement(outer_sql, dialect, "最外层 sql")
    own = list(outer.ctes)
    own_names = [cte.alias for cte in own]
    names = [rs.name for rs in result_sets]
    clash = sorted(set(own_names) & set(names))
    if clash:
        raise _ComposeError(f"最外层 WITH 的名字与结果集重名：{'、'.join(clash)}")
    unknown = sorted({table.name for table in outer.find_all(exp.Table)} - set(names) - set(own_names))
    if unknown:
        raise _ComposeError(
            f"最外层 sql 引用了未定义的表：{'、'.join(unknown)}。FROM / JOIN 只能引用结果集"
            f"（{'、'.join(names) or '尚未定义任何结果集'}）或最外层 sql 自己 WITH 里定义的名字；"
            "业务表只能通过 parts / sql_parts 进入。"
        )
    ctes = [*inner_ctes, *(f"{rs.name} AS ({rs.sql})" for rs in result_sets)]
    tail = outer_sql
    if own:
        ctes.extend(f"{cte.alias} AS ({cte.this.sql(dialect=dialect)})" for cte in own)
        outer.set("with_", None)
        tail = outer.sql(dialect=dialect)
    return f"WITH {', '.join(ctes)} {tail}" if ctes else tail


def _part_error_text(name: str, exc: SemanticQueryError) -> str:
    hints = {
        "unknown": "请按候选名称改写这个子问题。",
        "unsupported_dimension": "请改用该指标支持的维度。",
        "out_of_scope": (
            "这个子问题不在语义层指标体系内：可改用实验室生成的 SQL 放进 sql_parts，"
            "或把这一部分作为并列问题单独回答。"
        ),
        "invalid": "请按参数说明修正这个子问题。",
        "time": "请修正这个子问题的时间参数。",
    }
    candidates = f"候选：{'、'.join(exc.candidates)}。" if exc.candidates else ""
    return f"子问题 {name}：{exc.message}。{candidates}{hints.get(exc.kind, '')}"


def _dependency(context: AgentToolContext, name: str) -> Any:
    try:
        return context.dependency(name)
    except LookupError:
        return None
