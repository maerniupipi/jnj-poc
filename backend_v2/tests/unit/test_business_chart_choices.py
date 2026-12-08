from xiaoying_quick.application.charts.analysis import build_analysis_bundle
from xiaoying_quick.modules.agent.events import validate_agent_event


def views(columns, rows, question="", **kwargs):
    table = {"columns": columns, "rows": rows, **kwargs}
    bundle = build_analysis_bundle(table, question=question)
    validate_agent_event("chart.ready", bundle)
    return bundle, {chart["type"]: chart for chart in bundle["charts"]}


def test_defaults_and_eligible_alternatives_follow_actual_business_data():
    bundle, charts = views(["月份", "金额万元"], [["2025-01", 120], ["2025-02", 140]], "逐月走势")
    assert (
        bundle["default_type"] == "line" and bundle["data"]["formats"]["金额万元"]["unit"] == "万元"
    )
    bundle, charts = views(["区域", "金额万元"], [["华南", 3], ["华东", 2]], "销售构成占比")
    assert bundle["default_type"] == "pie" and "donut" in charts
    bundle, charts = views(["区域", "差额"], [["华南", 3], ["华东", -8]], "差额排名")
    assert bundle["default_type"] == "horizontal_bar" and "pie" not in charts
    marks = charts["waterfall"]["option"]["series"][0]["data"]
    assert marks == [[0, 3, 0, 3], [3, -5, -5, 3], [0, -5, -5, 0]]
    assert "funnel" not in charts
    bundle, charts = views(
        ["转化阶段", "人数"], [["访问", 10], ["注册", 6], ["活跃", 4]], "转化漏斗"
    )
    assert bundle["default_type"] == "funnel" and "pie" not in charts
    ratio, _ = views(["区域", "达成率(%)"], [["华南", 72.6], ["华东", 81.2]])
    assert ratio["data"]["rows"][0][1] == 0.726
    assert "funnel" not in views(["转化阶段", "人数"], [["注册", 3], ["活跃", 8]])[1]
    assert "pie" not in views(["区域", "金额"], [["东", 10], ["西", None]], truncated=True)[1]
    total, charts = views(["销售金额"], [[0]])
    assert total["kpis"][0]["value"] == 0 and charts == {}


def test_percent_stacks_use_each_period_denominator_and_preserve_source():
    bundle, charts = views(
        ["月份", "品牌", "金额"],
        [["01", "A", 30], ["01", "B", 10], ["02", "A", 0], ["02", "B", 0]],
        "月度趋势",
    )
    option = charts["percent_stacked_bar"]["option"]
    assert [s["data"] for s in option["series"]] == [[75, None], [25, None]]
    assert charts["percent_stacked_horizontal"]["data"]["rows"][0] == ["01", "A", 30, 0.75]
    assert charts["percent_stacked_horizontal"]["data"]["formats"]["组内占比"]["percent"]
    assert bundle["details"]["rows"][0] == ["01", "A", 30]
