"""语义层召回：判断哪些指标、维度与本次问题相关，并把目录渲染成精简版。纯函数，不做 I/O。"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass

from .catalog import (
    catalog_heading,
    data_boundary_lines,
    dimension_line,
    metric_line,
    time_dimension_lines,
    unit_label,
    visible_metrics,
)
from .schema import Dimension, Metric, SemanticLayer, norm_name

METRIC = "metric:"
DIMENSION = "dimension:"

#: 详情最多列几条：够覆盖一个指标族，又不至于把目录撑回全量
METRIC_DETAIL_CAP = 12
DIMENSION_DETAIL_CAP = 8
#: 向量只给「文本一个指标都没命中」的问题做种子：分数普遍挤在 0.4~0.6，
#: 所以门槛放低、只取最像的几条，再靠公式依赖展开补齐
VECTOR_SEED_THRESHOLD = 0.40
VECTOR_SEED_TOP = 3
#: 维度取值写进向量文本的条数上限
_VALUE_TEXT_CAP = 40
#: 开放分析题的问法：要看全局才好选指标，直接给全量目录
_ANALYSIS_WORDS = (
    "为什么", "为何", "原因", "表现", "主要来自", "来自哪", "贡献", "分析", "驱动", "影响",
    "怎么看", "如何看", "评价", "总结", "洞察", "归因", "对比", "比较", "差异", "偏差", "不足",
)


@dataclass(frozen=True)
class Recall:
    metrics: tuple[str, ...] = ()
    dimensions: tuple[str, ...] = ()

    def __bool__(self) -> bool:
        return bool(self.metrics or self.dimensions)


def merge(*recalls: Recall) -> Recall:
    metrics: list[str] = []
    dimensions: list[str] = []
    for recall in recalls:
        metrics += [item for item in recall.metrics if item not in metrics]
        dimensions += [item for item in recall.dimensions if item not in dimensions]
    return Recall(tuple(metrics), tuple(dimensions))


def question_body(question: str) -> str:
    """用户真正的问题：评测题面前面有一段模拟提问人的受控上下文，判定时不算。"""

    if "【受控评测上下文" in question and "问题：" in question:
        return question.rsplit("问题：", 1)[1].strip()
    return question


def is_analysis_question(question: str) -> bool:
    return any(word in question_body(question) for word in _ANALYSIS_WORDS)


def index_items(layer: SemanticLayer) -> dict[str, str]:
    """要向量化的文本：每个可见指标一条、每个维度一条。"""

    items: dict[str, str] = {}
    for metric in visible_metrics(layer):
        aliases = "、".join(metric.aliases)
        items[METRIC + metric.id] = " ".join(
            part
            for part in (
                metric.id,
                metric.label,
                f"别名：{aliases}" if aliases else "",
                f"单位：{unit_label(metric)}",
                f"口径：{metric.description[:200]}" if metric.description else "",
            )
            if part
        )
    for dimension in layer.dimensions:
        values = "、".join(
            f"{value.value}({value.label})" if value.label else value.value
            for value in dimension.values[:_VALUE_TEXT_CAP]
        )
        aliases = "、".join(dimension.aliases)
        items[DIMENSION + dimension.id] = " ".join(
            part
            for part in (
                dimension.id,
                dimension.label,
                f"别名：{aliases}" if aliases else "",
                f"取值：{values}" if values else "",
            )
            if part
        )
    return items


def lexical_recall(
    layer: SemanticLayer, question: str, earlier_questions: Sequence[str] = ()
) -> Recall:
    """文本命中：问题里出现的指标名、别名、维度名、取值，再加上指标的配套指标。

    此前提问只用来补当前问题没命中的部分——「那 NTS 呢」这类追问本身不带指标全名。
    """

    text = norm_name(question_body(question))
    metrics = [metric.id for metric in visible_metrics(layer) if _metric_hit(metric, text)]
    dimensions = [
        dimension.id for dimension in layer.dimensions if _dimension_hit(dimension, text)
    ]
    for earlier in earlier_questions:
        earlier_text = norm_name(question_body(earlier))
        metrics += [
            metric.id
            for metric in visible_metrics(layer)
            if metric.id not in metrics and _metric_hit(metric, earlier_text)
        ]
        dimensions += [
            dimension.id
            for dimension in layer.dimensions
            if dimension.id not in dimensions and _dimension_hit(dimension, earlier_text)
        ]
    return Recall(expand_metrics(layer, metrics, question), tuple(dimensions))


def expand_metrics(
    layer: SemanticLayer, metric_ids: Sequence[str], question: str, *, backward: bool = True
) -> tuple[str, ...]:
    """配套指标：题面一般只点一个，回答时实际会用一串。

    - 公式的输入：问「增速」会用本期和去年同期，问「达成率」会用实际和计划；
    - 直接引用了这些指标的派生指标，以及与题面命中的派生指标同输入的（问「达成率」
      会用「全年达成率」「Gap」，问「覆盖医院数」会用「覆盖率」）；
    - 题面点名的同族同名指标：「VBP 部分的实际销售额」不只要 IMS 实际销售额。
    """

    visible = {metric.id: metric for metric in visible_metrics(layer)}
    ordered = [metric_id for metric_id in metric_ids if metric_id in visible]
    seeds = set(ordered)
    text = norm_name(question_body(question))

    def push(*ids: str) -> None:
        for metric_id in ids:
            if metric_id in visible and metric_id not in ordered:
                ordered.append(metric_id)

    for metric_id in list(ordered):
        push(*(leaf.id for leaf in layer.leaf_metrics(metric_id)))
    if backward:
        # 与题面命中指标「同输入」的派生指标：问计划达成率时，全年达成率、Gap 基本也会用到
        shared_inputs = [
            set(visible[seed].references()) for seed in seeds if seed in visible and visible[seed].type == "derived"
        ]
        for metric in visible.values():
            if metric.id in ordered:
                continue
            references = set(metric.references())
            if seeds.intersection(references) or any(references & inputs for inputs in shared_inputs):
                push(metric.id, *(leaf.id for leaf in layer.leaf_metrics(metric.id)))
    suffixes = {_split_label(visible[metric_id].label)[1] for metric_id in ordered}
    for metric in visible.values():
        family, suffix = _split_label(metric.label)
        if (
            metric.id not in ordered
            and family
            and suffix in suffixes
            and norm_name(family) in text
        ):
            push(metric.id, *(leaf.id for leaf in layer.leaf_metrics(metric.id)))
    return tuple(ordered)


def vector_seeds(layer: SemanticLayer, scores: Mapping[str, float]) -> Recall:
    """向量给出的种子：门槛放低、只取最像的几条，交给 expand_metrics 展开。"""

    return vector_recall(
        layer, scores, threshold=VECTOR_SEED_THRESHOLD, top=VECTOR_SEED_TOP
    )


def vector_recall(
    layer: SemanticLayer,
    scores: Mapping[str, float],
    *,
    threshold: float = VECTOR_SEED_THRESHOLD,
    top: int | None = None,
) -> Recall:
    """向量召回：相似度过线的指标与维度，按相似度从高到低。"""

    known_metrics = {metric.id for metric in visible_metrics(layer)}
    known_dimensions = {dimension.id for dimension in layer.dimensions}
    ranked = sorted(scores.items(), key=lambda item: item[1], reverse=True)

    def pick(prefix: str, known: set[str]) -> tuple[str, ...]:
        return tuple(
            name[len(prefix) :]
            for name, score in (ranked[:top] if top else ranked)
            if name.startswith(prefix) and score >= threshold and name[len(prefix) :] in known
        )

    return Recall(pick(METRIC, known_metrics), pick(DIMENSION, known_dimensions))


def recall_catalog(
    layer: SemanticLayer, *, version: int | None = None, recall: Recall | None = None
) -> str:
    """精简目录：全部指标的「id｜名称」常驻，别名、口径、取值只给本次相关的。"""

    recall = recall or Recall()
    lines = [catalog_heading(version)]
    lines.append("指标（id｜名称）——全部可用指标，按 id、名称或别名直接用于 query_db(semantic)：")
    lines.extend(f"- {metric.id}｜{metric.label}" for metric in visible_metrics(layer))
    lines.append("维度（id｜名称）——分组用；取值未列出时按名称写进 filters：")
    lines.extend(time_dimension_lines())
    lines.extend(f"- {dimension.id}｜{dimension.label}" for dimension in layer.dimensions)
    metrics = {metric.id: metric for metric in visible_metrics(layer)}
    if recall.metrics:
        lines.append("本次相关指标的详情（id｜名称｜别名｜单位｜可拆维度｜口径）：")
        lines.extend(
            metric_line(layer, metrics[metric_id])
            for metric_id in recall.metrics[:METRIC_DETAIL_CAP]
            if metric_id in metrics
        )
    dimensions = {dimension.id: dimension for dimension in layer.dimensions}
    if recall.dimensions:
        lines.append("本次相关维度的取值（id｜名称｜别名｜常用取值）：")
        lines.extend(
            dimension_line(layer, dimensions[dimension_id])
            for dimension_id in recall.dimensions[:DIMENSION_DETAIL_CAP]
            if dimension_id in dimensions
        )
    lines.extend(data_boundary_lines(layer))
    if recall and len(recall.metrics) < len(metrics):
        lines.append("未列详情的指标照常使用，query_db 的返回里会带回它的口径。")
    return "\n".join(lines)


def _split_label(label: str) -> tuple[str, str]:
    """「IMS 实际销售额」→（IMS, 实际销售额）：指标族 + 族内角色。"""

    tokens = label.split()
    if len(tokens) >= 2 and tokens[0].isascii() and tokens[0].isupper():
        return tokens[0], " ".join(tokens[1:])
    return "", label


def _needles(*names: str) -> tuple[str, ...]:
    # 单个字符太容易误命中（例如别名里的 E、B），不参与匹配
    return tuple(
        needle
        for needle in dict.fromkeys(norm_name(name) for name in names)
        if len(needle) >= 2
    )


def _metric_hit(metric: Metric, text: str) -> bool:
    return any(needle in text for needle in _needles(metric.id, metric.label, *metric.aliases))


def _dimension_hit(dimension: Dimension, text: str) -> bool:
    names = _needles(dimension.id, dimension.label, *dimension.aliases)
    if any(needle in text for needle in names):
        return True
    return any(
        needle in text
        for value in dimension.values
        for needle in _needles(value.value, value.label, *value.aliases)
    )
