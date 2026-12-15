"""query_db(semantic=...) 的准备阶段：解析 → 编译 → 选直连执行器。

执行与结果格式化仍由 query_db 完成，这样导出、报告、图表等按 query_db 识别结果的下游都不用改。
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from xiaoying_quick.application.data_scope import scope_note, scope_summary
from xiaoying_quick.modules.agent import AgentToolContext, ToolCallResult
from xiaoying_quick.modules.semantic import (
    SemanticCompileError,
    SemanticLayer,
    SemanticQueryError,
    TimeSpecError,
    caliber_lines,
    compile_query,
    lab_formulas,
    resolve_query,
)

SEMANTIC_PARAMETER: dict[str, Any] = {
    "type": "object",
    "description": (
        "语义层查询（与 sql 二选一，查数优先用它）：系统按已发布的指标定义编译 SQL 并执行，"
        "口径由定义保证。metrics/dimensions 可写 id、中文名或别名。"
    ),
    "properties": {
        "metrics": {"type": "array", "items": {"type": "string"}, "description": "指标，至少一个"},
        "dimensions": {
            "type": "array",
            "items": {"type": "string"},
            "description": "分组维度；按月看用 month，按年用 year",
        },
        "filters": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "dimension": {"type": "string"},
                    "op": {"type": "string", "enum": ["in", "not_in", "eq", "ne"]},
                    "values": {"type": "array", "items": {"type": "string"}},
                },
                "required": ["dimension", "values"],
            },
        },
        "time": {
            "type": "object",
            "description": (
                "{window: month|mtd|qtd|ytd, anchor: YYYY-MM} 或 {start, end}；"
                "不给时取各相关表都有数据的最新月"
            ),
            "properties": {
                "window": {"type": "string", "enum": ["month", "mtd", "qtd", "ytd"]},
                "anchor": {"type": "string"},
                "start": {"type": "string"},
                "end": {"type": "string"},
            },
        },
        "order_by": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {"field": {"type": "string"}, "desc": {"type": "boolean"}},
                "required": ["field"],
            },
        },
        "limit": {"type": "integer"},
    },
    "required": ["metrics"],
}


@dataclass(frozen=True)
class PreparedSemanticQuery:
    sql: str
    execute: Callable[[str, int], tuple]
    dialect: str
    payload: dict[str, Any]
    header: str
    error_hint: str = ""


def prepare_semantic_query(
    context: AgentToolContext, arguments: Any
) -> PreparedSemanticQuery | ToolCallResult:
    published = _dependency(context, "semantic_layer")
    if not published:
        return ToolCallResult(
            ok=False,
            output="语义层未启用（没有已发布版本）。请改用实验室生成 SQL 的原有流程。",
            payload={"semantic_error": {"kind": "disabled"}},
        )
    executor = _dependency(context, "semantic_executor")
    if executor is None:
        return ToolCallResult(
            ok=False,
            output="语义层没有可用的直连数据源，无法执行编译出的 SQL。请改用实验室生成 SQL 的原有流程。",
            payload={"semantic_error": {"kind": "no_executor"}},
        )
    layer, version = published
    data_scope = _dependency(context, "data_scope")
    try:
        resolved = resolve_query(layer, arguments)
        compiled = compile_query(layer, resolved, dialect=executor.dialect, scope=data_scope)
    except SemanticQueryError as exc:
        if exc.kind == "forbidden":
            # 权限拒绝不给兜底路：改走实验室或自写 SQL 就等于绕过范围
            return ToolCallResult(
                ok=False,
                output=f"数据范围限制：{exc.message}。请如实告知用户，不要改用其他方式取数。",
                payload={"semantic_error": exc.as_payload(), "data_scope": scope_summary(data_scope, layer)},
            )
        return ToolCallResult(
            ok=False,
            output=_query_error_text(exc),
            payload={"semantic_error": exc.as_payload(), "semantic": {"input": arguments, "version": version}},
        )
    except TimeSpecError as exc:
        return ToolCallResult(
            ok=False,
            output=f"语义层时间参数有误：{exc}",
            payload={"semantic_error": {"kind": "time", "message": str(exc)}},
        )
    except SemanticCompileError as exc:
        # 定义本身的问题：不让模型自己写 SQL 绕过，原样报给管理员修定义
        return ToolCallResult(
            ok=False,
            output=(
                f"语义层定义有误（v{version}）：{exc}。这是配置问题，请在回答中说明该指标暂时无法按语义层计算，"
                "不要自行改写 SQL 绕过。"
            ),
            payload={"semantic_error": {"kind": "definition", "message": str(exc)}, "semantic": {"version": version}},
        )
    labels = dict(compiled.labels)
    units = dict(compiled.units)
    windows = "；".join(f"{k}：{v}" for k, v in compiled.time_ranges.items())
    note, public_models = scope_note(data_scope, layer, compiled.models)
    calibers = caliber_lines(layer, compiled.metrics)
    header = (
        f"语义层 v{version} 编译并直连执行（{executor.label}）。{note}"
        f"指标：{'、'.join(labels.get(m, m) for m in compiled.metrics)}；"
        f"时间窗口：{windows or '不限'}。比率列为小数。"
        # 系统提示只带本次相关指标的口径，这里用到的其他指标补回来，回答才有依据解释数字
        + (f"口径：{calibers}。\n" if calibers else "\n")
    )
    payload = {
        "semantic": {
            "version": version,
            "query": resolved.as_dict(),
            "metrics": list(compiled.metrics),
            "dimensions": list(compiled.dimensions),
            "labels": labels,
            "units": units,
            "time_ranges": dict(compiled.time_ranges),
        },
        "data_scope": {**scope_summary(data_scope, layer), "public_models": public_models},
    }
    return PreparedSemanticQuery(
        sql=compiled.sql,
        execute=executor.execute,
        dialect=executor.dialect,
        payload=payload,
        header=header,
    )


def _query_error_text(exc: SemanticQueryError) -> str:
    hints = {
        "unknown": "请改用候选名称重试；都不对就 ask_user 澄清。",
        "unsupported_dimension": "请改用支持的维度；用户确实要这个维度时，说明语义层不支持并改走实验室流程。",
        "out_of_scope": "这个问题不在语义层指标体系内，可以改走实验室生成 SQL 的原有流程，并在回答中注明「本次未走语义层」。",
        "invalid": "请按参数说明修正 semantic 后重试。",
        "time": "请修正时间参数后重试。",
    }
    candidates = f"候选：{'、'.join(exc.candidates)}。" if exc.candidates else ""
    return f"语义层查询未通过：{exc.message}。{candidates}{hints.get(exc.kind, '')}"


def _dependency(context: AgentToolContext, name: str) -> Any:
    try:
        return context.dependency(name)
    except LookupError:
        return None


def semantic_lab_features(layer: SemanticLayer, question: str) -> dict[str, str]:
    """兜底走实验室时的 KPI 特征：名单与公式都取自语义层，和语义层取数同一套口径。"""

    names = "、".join(m.label for m in layer.metrics if not m.hidden)
    return {"kpis": names[:4000], "Actual_Prompt": lab_formulas(layer, question)}
