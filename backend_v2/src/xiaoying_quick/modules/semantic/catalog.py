"""把语义层渲染成给模型看的文字：系统提示里的目录，以及兜底时发给实验室的术语和公式。"""

from __future__ import annotations

import re

from .query import supported_dimensions
from .schema import Metric, SemanticLayer, norm_name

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
    """系统提示里的指标 / 维度目录。只列可查询的指标（hidden 不列）。"""

    lines = [f"## 语义层目录（版本 v{version}）" if version else "## 语义层目录"]
    lines.append("指标（id｜名称｜别名｜单位｜可拆维度｜口径）：")
    for metric in layer.metrics:
        if metric.hidden:
            continue
        dims = "、".join(_dimension_label(layer, d) for d in supported_dimensions(layer, metric.id))
        aliases = "、".join(metric.aliases[:6])
        lines.append(
            f"- {metric.id}｜{metric.label}｜{aliases or '—'}｜{_UNIT_LABELS.get(metric.unit, '—')}"
            f"｜{dims or '不可拆'}｜{_one_line(metric.description)}"
        )
    lines.append("维度（id｜名称｜别名｜常用取值）：")
    lines.append("- month｜月份｜逐月、按月｜YYYY-MM")
    lines.append("- year｜年份｜按年｜YYYY")
    for dimension in layer.dimensions:
        values = "、".join(
            f"{v.value}({'/'.join((v.label, *v.aliases)[:3])})" if v.label or v.aliases else v.value
            for v in dimension.values[:12]
        )
        lines.append(
            f"- {dimension.id}｜{dimension.label}｜{'、'.join(dimension.aliases[:4]) or '—'}"
            f"｜{values or '开放取值，按需用 values 过滤'}"
        )
    if layer.data_boundaries:
        bounds = "；".join(
            f"{_model_label(layer, model_id)} 到 {value}"
            for model_id, value in layer.data_boundaries.items()
        )
        lines.append(f"数据最新：{bounds}。不给 time 时默认取各相关表都有数据的最新月。")
    return "\n".join(lines)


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
