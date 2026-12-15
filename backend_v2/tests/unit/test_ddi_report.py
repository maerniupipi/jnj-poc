from pathlib import Path

import pytest

from xiaoying_quick.application.agent_run.ddi_report import (
    DRIVERS, PERIODS, SUMMARY, completed_monthly_report, render_sales_evidence, retain_report_inputs,
)

# 这套后处理只服务吉利德的 DDI 模板；随代码发布的模板已换成 IMS 版，这里用旧模板的固定副本
LEGACY_TEMPLATE = (Path(__file__).parent / "fixtures" / "ddi_sales_report_legacy.md").read_text(
    encoding="utf-8"
)

DRAFT = f"""## 本期经营摘要
{SUMMARY}
## 一、整体业绩和趋势
{PERIODS}
错误的手算值
## 二、增长和缺口来自哪里
{DRIVERS}
## 三、本月 DDI 纯销进度
日纯销分析
## 四、下期跟进
下期跟进内容
"""


def grid(columns, rows):
    return {"sources": ["gilead"], "columns": columns.split(), "rows": rows}


def evidence():
    months = [[year * 100 + month, amount, target]
              for year, amount, target in ((2024, 10, 20), (2025, 15, 25))
              for month in range(1, 11)]
    return [grid("report_month", [[202510]]), grid("year_month actual_wan target_wan", months),
            grid("year_month brand province actual_wan target_wan", [
                [202410, "品牌甲", "北京", 4, 8], [202510, "品牌甲", "北京", 7, 15],
                [202410, "品牌甲", "广东", 6, 12], [202510, "品牌甲", "广东", 8, 10],
            ]), grid("day_count first_day last_day", [[0, None, None]])]


def test_report_computes_equal_period_totals_and_ranks_provinces_from_full_grids():
    report = render_sales_evidence(DRAFT, evidence())
    assert "错误的手算值" not in report
    assert "没有日纯销明细" in report
    assert "| 本月（202510） | 15.00 | 25.00 | 60.00% | 10.00 | 10.00 | 50.00% |" in report
    assert "| 本季累计（202510） | 15.00" in report
    assert "| 本年累计（202501–202510） | 150.00 | 250.00 | 60.00% | 100.00 | 100.00 | 50.00% |" in report
    assert "变化最大的省份为北京，同比增量为3.00万元" in report


def test_report_keeps_zero_and_missing_periods_distinct():
    tables = evidence()
    tables[1]["rows"].pop(0)
    tables[1]["rows"][-1][2] = 0
    for row in tables[2]["rows"]:
        if row[0] == 202510:
            row[-1] = 0
    text = render_sales_evidence(DRAFT, tables)
    assert "15.00 | 0.00 | — | -15.00 |" in text
    assert "225.00 | 66.67% | 75.00 | — | —" in text


def test_daily_analysis_uses_dates_within_the_report_month():
    tables = evidence()
    tables[-1]["rows"] = [[12, "2025-10-01", "2025-10-11"]]
    text = render_sales_evidence(DRAFT, tables)
    assert "日明细覆盖 2025-10-01 至 2025-10-11" in text and "日纯销分析" in text
    tables[-1]["rows"][0][2] = "2025-11-11"
    with pytest.raises(ValueError, match="报告月不匹配"):
        render_sales_evidence(DRAFT, tables)


def test_complete_default_report_keeps_atomic_results_after_many_followup_queries():
    template = LEGACY_TEMPLATE
    tables = evidence()
    assert completed_monthly_report(tables[:-1], template) is None
    for index in range(20):
        tables = retain_report_inputs([*tables, grid("detail", [[index]])], 12)
    assert len(tables) == 12
    report = completed_monthly_report(tables, template)
    assert "本年累计" in report and "日纯销明细" in report and "[[DDI_" not in report
    tables = retain_report_inputs([*tables, grid("day_count first_day last_day", [[1, "2025-10-01", "2025-10-01"]])], 12)
    assert completed_monthly_report(tables, template) is None


@pytest.mark.parametrize("issue", ["mismatch", "duplicate", "truncated", "other_source", "no_placeholders"])
def test_report_rejects_unverified_or_incomplete_data(issue):
    tables = evidence()
    draft = DRAFT
    if issue == "mismatch":
        tables[2]["rows"][-1][3] = 800
    elif issue == "duplicate":
        tables[1]["rows"].append(tables[1]["rows"][0])
    elif issue == "truncated":
        tables[2]["truncated"] = True
    elif issue == "other_source":
        tables[1]["sources"] = ["xlsx"]
    else:
        draft = "根据估算的同比"
    with pytest.raises(ValueError):
        render_sales_evidence(draft, tables)
