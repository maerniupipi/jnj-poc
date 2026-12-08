"""Assemble answer visuals from the run's recorded query results, including historical runs."""

from collections import Counter
from copy import deepcopy
from math import isfinite

from sqlalchemy import select

from xiaoying_quick.application.agent_run.tools import snapshot_query_table
from xiaoying_quick.application.charts.analysis import build_analysis_bundle
from xiaoying_quick.application.charts.analysis_metrics import Metric, data_payload
from xiaoying_quick.application.charts.analysis_options import _distribution, waterfall_view
from xiaoying_quick.application.charts.heuristic import looks_like_metadata_question
from xiaoying_quick.application.charts.table_data import chart_table_data
from xiaoying_quick.infrastructure.persistence.models.artifacts import RunArtifactModel
from xiaoying_quick.infrastructure.persistence.models.runs import RunEventModel
from xiaoying_quick.shared.errors import ValidationFailed


def _with_answer_choices(bundle):
    views = list(bundle.get("charts", []))
    by_type = {view["type"]: view for view in views}
    cart = next((by_type[k] for k in ("line", "grouped_bar", "bar") if k in by_type), None)
    if not cart:
        return bundle
    option = cart["option"]
    axis = option.get("xAxis", {})
    if isinstance(axis, list):
        axis = next(iter(axis), {})
    if not axis.get("data") or not option.get("series"):
        return bundle

    for kind, label in (
        ("bar", "柱状图"),
        ("line", "折线图"),
        ("area", "面积图"),
        ("scatter", "散点图"),
    ):
        if kind in by_type or (kind == "bar" and "grouped_bar" in by_type):
            continue
        variant = deepcopy(option)
        for series in variant["series"]:
            series["type"] = "line" if kind == "area" else kind
            series.pop("stack", None)
            series.pop("areaStyle", None)
            if kind == "area":
                series["areaStyle"] = {"opacity": 0.16}
        views.append({**cart, "type": kind, "label": label, "option": variant})

    data = chart_table_data(bundle, cart)
    rows, columns = data["rows"], data["columns"]
    if not rows or len(columns) < 2 or data.get("query_truncated") or data.get("preview_truncated"):
        return {**bundle, "charts": views}
    metric = next(
        (
            m
            for m in bundle.get("metrics", [])
            if m.get("column") in columns and m.get("chart") != "kpi"
        ),
        {},
    )
    name = metric.get("column") or columns[1]
    index = columns.index(name)
    values = [(row[0], row[index] if len(row) > index else None) for row in rows]
    finite = [
        (label, v)
        for label, v in values
        if isinstance(v, (int, float)) and not isinstance(v, bool) and isfinite(v)
    ]
    if not finite:
        return {**bundle, "charts": views}
    additive = metric.get("aggregate") == "sum" and metric.get("unit") != "%"
    if (
        "waterfall" not in by_type
        and additive
        and len(finite) == len(rows)
        and 2 <= len(rows) <= 60
    ):
        primary = Metric(name, metric.get("unit") or "", "bar", "sum")
        view = waterfall_view(columns[0], primary, finite)
        view["option"]["title"]["text"] = f"{name} · 分组累计贡献"
        view["option"]["xAxis"]["data"][-1] = "合计"
        view["data"]["columns"][-1] = "累计贡献"
        view["note"] = f"按表中分组顺序累计{name}，最后一列表示合计。"
        views.append(view)
    if "pie" not in by_type and len(rows) >= 2:
        # Rates, averages and signed values do not form slices of a total.
        # Count categories instead; retain missing observations as their own slice.
        fmt = data.get("formats", {}).get(name, {})
        attainment = (fmt.get("percent") or metric.get("unit") == "%") and (
            "达成" in name or "attainment" in name.lower()
        )
        threshold = 100 if fmt.get("scale") == "percent" else 1
        labels = ["已达标", "未达标"] if attainment else ["正值", "零值", "负值"]
        counts = Counter()
        for _, v in finite:
            if attainment:
                counts["已达标" if v >= threshold else "未达标"] += 1
            else:
                counts["正值" if v > 0 else "负值" if v < 0 else "零值"] += 1
        counts["无数据"] = len(rows) - len(finite)
        groups = [[label, counts[label]] for label in [*labels, "无数据"] if counts[label]]
        caption = f"{name} · 分组数量占比"
        criterion = "达标情况" if attainment else "数值状态"
        pie = _distribution(caption, groups, False)
        views.append(
            {
                "type": "pie_groups",
                "label": "饼图",
                "option": pie,
                "data": data_payload(["分组状态", "分组数"], groups, []),
                "note": f"按{name}的{criterion}统计分组个数，占比按分组数计算。",
            }
        )
    return {**bundle, "charts": views}


def answer_visuals(database, run, answer):
    events = database.scalars(
        select(RunEventModel)
        .where(
            RunEventModel.run_id == run.id,
            RunEventModel.event_type == "chart.ready",
        )
        .order_by(RunEventModel.cursor)
    )
    root = [event for event in events if not event.payload.get("parent_call_id")]
    rich = [event for event in root if event.payload.get("version") == 2]
    if root:
        return [
            {**_with_answer_choices(event.payload), "event_cursor": event.cursor}
            for event in (rich or root[-1:])
        ]
    if looks_like_metadata_question(run.question, answer):
        return []
    # Older runs and workbooks can contain a verified query but no chart event.
    # Use the same largest-grid, latest-on-tie selection as automatic charts.
    rows = database.scalars(
        select(RunArtifactModel)
        .where(
            RunArtifactModel.run_id == run.id,
            RunArtifactModel.kind == "tool_result",
            RunArtifactModel.payload["name"].as_string() == "query_db",
        )
        .order_by(RunArtifactModel.created_at, RunArtifactModel.id)
    )
    selected = None
    for artifact in rows:
        body = artifact.payload
        table = body.get("payload") or {}
        if not body.get("ok") or (table.get("sql_review") or {}).get("ok") is False:
            continue
        snapshot = snapshot_query_table(table)
        if snapshot is not None and (
            selected is None or snapshot["row_count"] >= selected[1]["row_count"]
        ):
            selected = (artifact.id, snapshot)
    if selected is None:
        return []
    reference, table = selected
    raw = data_payload(table["columns"], table["rows"], [], truncated=table.get("truncated"))
    bundle = {"version": 2, "title": run.question, "charts": [], "data": raw}
    # Workbook chart units must be confirmed by present_chart. Keep its actual
    # query table readable even when no such chart was requested.
    sources = table.get("sources") or []
    workbook = "xlsx" in sources or (not sources and (run.insight_meta or {}).get("workbook_ids"))
    if not workbook and table["rows"]:
        try:
            bundle = build_analysis_bundle(table, question=run.question, title=run.question[:120])
        except ValidationFailed:
            pass
    return [{**_with_answer_choices(bundle), "event_cursor": reference, "query_ref": reference}]
