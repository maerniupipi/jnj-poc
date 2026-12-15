"""把语义层渲染成给模型看的文字：系统提示里的目录，以及兜底时发给实验室的术语和公式。"""

from __future__ import annotations

import re
from collections.abc import Sequence

from .query import supported_dimensions
from .schema import Dimension, Metric, SemanticLayer, norm_name

_UNIT_LABELS = {
    "amount": "金额",
    "ratio": "比率（小数）",
    "count": "计数",
    "quantity": "数量",
    "month": "月数",
}
_TIME_LABELS = {"month": "月份", "year": "年份"}
_REF = re.compile(r"\{([a-z][a-z0-9_]*)\}")
_SLOT_LIMIT = 4000


def prompt_catalog(layer: SemanticLayer, *, version: int | None = None) -> str:
    """系统提示里的指标 / 维度目录（全量）。只列可查询的指标（hidden 不列）。"""

    lines = [catalog_heading(version)]
    lines.append("指标（id｜名称｜别名｜单位｜可拆维度｜口径）：")
    lines.extend(metric_line(layer, metric) for metric in visible_metrics(layer))
    lines.append("维度（id｜名称｜别名｜常用取值）：")
    lines.extend(dimension_lines(layer))
    lines.extend(data_boundary_lines(layer))
    return "\n".join(lines)


def visible_metrics(layer: SemanticLayer) -> list[Metric]:
    return [metric for metric in layer.metrics if not metric.hidden]


def catalog_heading(version: int | None) -> str:
    return f"## 语义层目录（版本 v{version}）" if version else "## 语义层目录"


def unit_label(metric: Metric) -> str:
    return _UNIT_LABELS.get(metric.unit, "—")


def metric_line(layer: SemanticLayer, metric: Metric) -> str:
    dims = "、".join(_dimension_label(layer, d) for d in supported_dimensions(layer, metric.id))
    aliases = "、".join(metric.aliases[:6])
    return (
        f"- {metric.id}｜{metric.label}｜{aliases or '—'}｜{unit_label(metric)}"
        f"｜{dims or '不可拆'}｜{_one_line(metric.description)}"
    )


def time_dimension_lines() -> list[str]:
    return ["- month｜月份｜逐月、按月｜YYYY-MM", "- year｜年份｜按年｜YYYY"]


def dimension_line(layer: SemanticLayer, dimension: Dimension) -> str:
    values = "、".join(
        f"{v.value}({'/'.join((v.label, *v.aliases)[:3])})" if v.label or v.aliases else v.value
        for v in dimension.values[:12]
    )
    return (
        f"- {dimension.id}｜{dimension.label}｜{'、'.join(dimension.aliases[:4]) or '—'}"
        f"｜{values or '开放取值，按需用 values 过滤'}"
    )


def dimension_lines(layer: SemanticLayer) -> list[str]:
    return [*time_dimension_lines(), *(dimension_line(layer, d) for d in layer.dimensions)]


def data_boundary_lines(layer: SemanticLayer) -> list[str]:
    if not layer.data_boundaries:
        return []
    bounds = "；".join(
        f"{_model_label(layer, model_id)} 到 {value}"
        for model_id, value in layer.data_boundaries.items()
    )
    return [f"数据最新：{bounds}。不给 time 时默认取各相关表都有数据的最新月。"]


def caliber_lines(layer: SemanticLayer, metric_ids: Sequence[str], *, limit: int = 400) -> str:
    """查询结果里带回的口径：每个用到的指标一句，回答解释数字时要有依据。"""

    parts = []
    for metric_id in metric_ids:
        metric = layer.metric(metric_id)
        if metric is not None and metric.description:
            parts.append(f"{metric.label}={_one_line(metric.description)}")
    return "；".join(parts)[:limit]


def lab_glossary(layer: SemanticLayer) -> dict[str, str]:
    """实验室兜底用的术语表：别名 → 标准名（格式与 knowledge_pack 的 md 解析结果一致）。"""

    found: dict[str, str] = {}
    for metric in layer.metrics:
        if metric.hidden:
            continue
        found.setdefault(metric.label, metric.description or metric.label)
        for alias in metric.aliases:
            if len(alias.strip()) >= 2:
                found.setdefault(alias, metric.label)
    for dimension in layer.dimensions:
        for value in dimension.values:
            canonical = f"{dimension.label}={value.value}"
            for alias in (value.label, *value.aliases):
                if alias and len(alias.strip()) >= 2:
                    found.setdefault(alias, canonical)
    return found


def lab_formulas(layer: SemanticLayer, query: str) -> str:
    """命中问题的指标公式；一个都没命中时给全部指标的一句话口径。"""

    norm_query = norm_name(query)
    visible = [m for m in layer.metrics if not m.hidden]
    hits = [
        m
        for m in visible
        if any(norm_name(n) and norm_name(n) in norm_query for n in (m.label, *m.aliases))
    ]
    lines = [f"{m.label}：{formula_text(layer, m)}" for m in (hits or visible)]
    text = "\n".join(lines)
    return text if len(text) <= _SLOT_LIMIT else text[: _SLOT_LIMIT - 1] + "…"


def formula_text(layer: SemanticLayer, metric: Metric) -> str:
    """把定义翻成一句人能读的公式，给实验室和界面展示用。"""

    if metric.type == "derived":
        return _REF.sub(lambda m: _metric_label(layer, m.group(1)), metric.expr or "")
    if metric.type == "template":
        return metric.description or "模板指标（见语义层 SQL 模板）"
    model = layer.model(metric.model or "")
    measure = model.measure(metric.measure or "") if model else None
    if model is None or measure is None:
        return metric.description
    expr = measure.expr.replace("{t}.", "")
    text = f"{measure.agg.upper()}({expr})，表 {model.table}"
    if measure.filter:
        text += f"，限 {measure.filter.replace('{t}.', '')}"
    if metric.time_scope == "full_year":
        text += "，取当年全年"
    return text


def _one_line(text: str) -> str:
    clean = " ".join(str(text or "").split())
    return clean[:80] + ("…" if len(clean) > 80 else "") if clean else "—"


def _metric_label(layer: SemanticLayer, metric_id: str) -> str:
    metric = layer.metric(metric_id)
    return metric.label if metric else metric_id


def _dimension_label(layer: SemanticLayer, dimension_id: str) -> str:
    if dimension_id in _TIME_LABELS:
        return _TIME_LABELS[dimension_id]
    dimension = layer.dimension(dimension_id)
    return dimension.label if dimension else dimension_id


def _model_label(layer: SemanticLayer, model_id: str) -> str:
    model = layer.model(model_id)
    return model.label if model else model_id
