"""发布前校验：结构 + 每个指标在每个可用维度下试编译 + 可选的 LIMIT 0 探测。

探测回调由调用方注入（直连数据源时传入，连不上就传 None），这里不关心怎么连库。
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import date
from typing import Any

from .compiler import SemanticCompileError, compile_query
from .query import ResolvedQuery, supported_dimensions
from .schema import SemanticLayer, parse_layer
from .timewin import TimeSpec, TimeSpecError

Probe = Callable[[str], None]


@dataclass(frozen=True)
class ValidationIssue:
    message: str
    metric: str | None = None
    dimension: str | None = None

    def as_dict(self) -> dict[str, Any]:
        return {"message": self.message, "metric": self.metric, "dimension": self.dimension}


@dataclass
class ValidationReport:
    issues: list[ValidationIssue] = field(default_factory=list)
    checked: int = 0
    probed: bool = False
    probe_note: str = ""

    @property
    def ok(self) -> bool:
        return not self.issues

    def as_dict(self) -> dict[str, Any]:
        return {
            "ok": self.ok,
            "checked": self.checked,
            "probed": self.probed,
            "probe_note": self.probe_note,
            "issues": [issue.as_dict() for issue in self.issues],
        }


def validate_content(
    raw: Any, *, probe: Probe | None = None, dialect: str | None = None
) -> tuple[SemanticLayer | None, ValidationReport]:
    layer, errors = parse_layer(raw)
    if layer is None:
        return None, ValidationReport(issues=[ValidationIssue(message=e) for e in errors])
    return layer, validate_layer(layer, probe=probe, dialect=dialect)


def validate_layer(
    layer: SemanticLayer, *, probe: Probe | None = None, dialect: str | None = None
) -> ValidationReport:
    report = ValidationReport(probed=probe is not None)
    if probe is None:
        report.probe_note = "未配置直连数据源，只做了编译检查，未验证表与字段是否真实存在"
    anchor = _validation_anchor(layer)
    for metric in layer.metrics:
        variants: list[tuple[str, ...]] = [()]
        variants += [(d,) for d in supported_dimensions(layer, metric.id)]
        for dims in variants:
            query = ResolvedQuery(
                metrics=(metric.id,),
                dimensions=dims,
                filters=(),
                time=TimeSpec(window="month", anchor=anchor) if anchor else TimeSpec(),
                order_by=(),
                limit=None,
            )
            dimension = dims[0] if dims else None
            report.checked += 1
            try:
                compiled = compile_query(layer, query, dialect=dialect)
            except (SemanticCompileError, TimeSpecError) as exc:
                report.issues.append(
                    ValidationIssue(message=str(exc), metric=metric.id, dimension=dimension)
                )
                continue
            if probe is None:
                continue
            try:
                probe(f"SELECT * FROM ({compiled.sql}) semantic_probe LIMIT 0")
            except Exception as exc:  # noqa: BLE001 — 数据库报错原样进报告
                report.issues.append(
                    ValidationIssue(
                        message=f"数据源执行失败：{str(exc)[:300]}",
                        metric=metric.id,
                        dimension=dimension,
                    )
                )
    return report


def _validation_anchor(layer: SemanticLayer) -> str | None:
    """试编译用的锚点：取各模型数据最新月里最早的，没有边界就用当前月。"""

    bounds = [str(v)[:7] for v in layer.data_boundaries.values() if v]
    if bounds:
        return min(bounds)
    if any(model.time is not None for model in layer.models):
        return date.today().strftime("%Y-%m")
    return None
