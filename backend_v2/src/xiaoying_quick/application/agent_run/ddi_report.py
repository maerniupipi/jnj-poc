"""Format report figures from the paired SQL laboratory's executed result grids."""

from collections import defaultdict
from datetime import date
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
import re


SUMMARY = "[[DDI_SUMMARY]]"
PERIODS = "[[DDI_PERIODS]]"
DRIVERS = "[[DDI_DRIVERS]]"
DEFAULT_REQUEST = "请按强生中国销售业绩分析报告模板生成 DDI 报告。使用最近有已结算月度数据的月份、当前账号可见的全部业务范围，以人民币万元展示。"
_INPUT_COLUMNS = tuple(frozenset(schema.split()) for schema in (
    "report_month", "year_month actual_wan target_wan", "year_month brand province actual_wan target_wan",
    "day_count first_day last_day", "record_count earliest_date latest_date",
))

EVIDENCE_GUIDE = """本轮启用了结算数据校验。三个本轮 query_db 成功结果供应用计算，请在 generate_sql 的原子问题中明确要求列别名和单表粒度：
① 一个报告年月，唯一列 report_month。指定月按用户选定的月份，默认取有结算实际的最大年月。
② 从上年一月至报告月，按年月单表汇总实际、目标。三列 year_month, actual_wan, target_wan。
③ 只取报告月和去年同月，单表按年月、品牌、省份汇总实际、目标。五列 year_month, brand, province, actual_wan, target_wan。保留所有品牌、省份和未分类组，勿做 Top N。不要明细自连接。②③范围与金额单位完全相同。
三次都先由 SQL 实验室生成，再用 query_db 执行编号。若生成列名不同，可在 query_db 中只对编号做外层 SELECT 重命名。使用完整数据库结果，不根据预览前30行相加。金额应为未格式化的数值。
独立检查报告月日明细，要求三列 day_count、first_day、last_day。只查该月 count(*)、min(sales_date)、max(sales_date)。有明细时继续查询同范围各品牌及重点省份的累计纯销和可比目标，并在日纯销章节给出有查询依据的分析。
最终使用模板的五个二级标题。摘要前两句话只写 [[DDI_SUMMARY]]，整体业绩表只写 [[DDI_PERIODS]]，增长和缺口表只写 [[DDI_DRIVERS]]。应用用完整结果填入三个章节。其他两节按日纯销证据撰写。"""


def _grid(tables, names):
    fields = names.split()
    for table in reversed(tables):
        columns = table["columns"]
        if (set(table.get("sources", ())) == {"gilead"} and not table.get("truncated")
                and len(columns) == len(fields) and set(columns) == set(fields)):
            order = [columns.index(field) for field in fields]
            return [tuple(row[i] for i in order) for row in table["rows"]]
    raise ValueError("缺少完整的查询结果，列名须为 " + "、".join(fields)
                     + "。可以用本轮实验室编号作为 FROM 来源，给返回字段加别名后执行 query_db。")


def retain_report_inputs(tables, limit):
    """Keep one current version of each report grid through lengthy drilldowns."""
    latest = {}
    for i, table in enumerate(tables):
        fields = frozenset(table["columns"])
        if fields in _INPUT_COLUMNS and table.get("sources") == ["gilead"] and not table.get("truncated"):
            latest[fields] = i
    indices = set(latest.values())
    for i in reversed(range(len(tables))):
        if len(indices) >= limit:
            break
        indices.add(i)
    return [tables[i] for i in sorted(indices)]


def _month(value):
    try:
        month = int(str(value))
    except (TypeError, ValueError):
        month = 0
    if not (190001 <= month <= 219912 and 1 <= month % 100 <= 12):
        raise ValueError("报告年月须使用有效的六位 year_month。")
    return month


def _amount(value):
    if value is None:
        return None
    try:
        amount = Decimal(str(value))
        if amount.is_finite():
            return amount
    except InvalidOperation:
        pass
    raise ValueError("金额列须为数值或 NULL。请返回未经格式化的金额。")


def _total(values):
    numbers = [n for n in values if n is not None]
    return sum(numbers) if numbers else None


def _diff(a, b):
    return None if a is None or b is None else a - b


def _pct(value, base):
    return None if value is None or not base else 100 * value / base


def _fmt(value, suffix=""):
    return "—" if value is None else f"{value.quantize(Decimal('0.01'), rounding=ROUND_HALF_UP):,.2f}{suffix}"


def _text(value):
    return str(value or "未分类").replace("|", "／").replace("\n", " ").replace("\r", " ")


def _periods(month, values, unit):
    year, month_no = divmod(month, 100)
    period_rows = []
    lines = [f"| 期间 | 实际销售额（{unit}） | 销售目标（{unit}） | 达成率 | 目标差额（{unit}） | 去年同期销售额（{unit}） | 同比增速 |",
             "|---|---:|---:|---:|---:|---:|---:|"]
    def window(first, last, index):
        cells = [values.get(key, (None, None))[index] for key in range(first, last + 1)]
        return _total(cells) if all(cell is not None for cell in cells) else None

    for label, first in (("本月", month), ("本季累计", year * 100 + 1 + 3 * ((month_no - 1) // 3)),
                         ("本年累计", year * 100 + 1)):
        actual = window(first, month, 0)
        target = window(first, month, 1)
        prior = window(first - 100, month - 100, 0)
        rate, gap, growth = _pct(actual, target), _diff(target, actual), _pct(_diff(actual, prior), prior)
        period_rows.append((actual, target, rate, gap, prior, growth))
        dates = str(month) if first == month else f"{first}–{month}"
        cells = [_fmt(actual), _fmt(target), _fmt(rate, "%"), _fmt(gap), _fmt(prior), _fmt(growth, "%")]
        lines.append(f"| {label}（{dates}） | " + " | ".join(cells) + " |")
    actual, _, rate, _, _, growth = period_rows[0]
    summary = f"{year}年{month_no}月，实际销售额为{_fmt(actual)}{unit}，目标达成率为{_fmt(rate, '%')}，销售额同比为{_fmt(growth, '%')}。"
    lines.append("\n目标差额为目标减实际。表中“—”表示该期间缺少完整数据或分母为零。")
    return summary, "\n".join(lines)


def _drivers(month, rows, monthly, unit):
    by_brand = defaultdict(lambda: defaultdict(list))
    by_province = defaultdict(lambda: defaultdict(list))
    seen = set()
    for raw_month, brand, province, actual, target in rows:
        key = _month(raw_month)
        if key not in (month, month - 100):
            continue
        group = (key, brand, province)
        if group in seen:
            raise ValueError("品牌省份底表须按年月、品牌、省份聚合，每组一行。")
        seen.add(group)
        actual, target = _amount(actual), _amount(target)
        by_brand[brand][key].append((actual, target))
        by_province[brand, province][key].append(actual)
    def aggregate(brand, key, index):
        return _total(pair[index] for pair in by_brand[brand][key])

    for key in (month, month - 100):
        for i, measured in enumerate(monthly.get(key, (None, None))):
            total = _total(aggregate(brand, key, i) for brand in by_brand)
            if measured == total:
                continue
            # A lab may round each province to 0.01 before returning its subtotal.
            allowance = Decimal("0.005") * sum(1 for row in seen if row[0] == key) + Decimal("0.01")
            if measured is None or total is None or abs(measured - total) > allowance:
                raise ValueError("品牌省份底表与月度底表的同月合计不一致。请核对期间、范围和单位，重新执行两个独立聚合，避免明细之间相乘。")
    if not by_brand:
        return "本期及去年同期均无可对比的品牌记录。", "该范围未取得品牌或省份明细。", "品牌业绩"

    measures = []
    for brand in by_brand:
        actual, target, prior = aggregate(brand, month, 0), aggregate(brand, month, 1), aggregate(brand, month - 100, 0)
        measures.append((brand, actual, target, prior, _diff(actual, prior), _diff(target, actual)))
    measures.sort(key=lambda m: (m[4] is None, -abs(m[4] or 0), _text(m[0])))
    lines = [f"| 品牌 | 本期实际（{unit}） | 去年同期（{unit}） | 同比增量（{unit}） | 目标缺口（{unit}） |",
             "|---|---:|---:|---:|---:|"]
    for brand, actual, _, prior, change, gap in measures:
        lines.append("| " + " | ".join([_text(brand), _fmt(actual), _fmt(prior), _fmt(change), _fmt(gap)]) + " |")
    summary = "现有基期未覆盖可比品牌。"
    if measures[0][4] is not None:
        lead = measures[0]
        summary = f"{_text(lead[0])}的同比金额变化最大，增量为{_fmt(lead[4])}{unit}。"
        changes = []
        for (brand, province), groups in by_province.items():
            if brand != lead[0]:
                continue
            delta = _diff(_total(groups[month]), _total(groups[month - 100]))
            if delta is not None:
                changes.append((abs(delta), _text(province), delta))
        if changes:
            _, province, delta = max(changes)
            summary += f"该品牌中变化最大的省份为{province}，同比增量为{_fmt(delta)}{unit}。"
    lines.append("\n" + summary)
    return summary, "\n".join(lines), _text(measures[0][0])


def _coverage(tables, month):
    for names in ("day_count first_day last_day", "record_count earliest_date latest_date"):
        try:
            rows = _grid(tables, names)
            break
        except ValueError:
            continue
    else:
        raise ValueError("请执行报告月日明细的单行覆盖查询，三列命名为 day_count、first_day、last_day。")
    if len(rows) != 1:
        raise ValueError("日明细覆盖查询应返回一行计数和首末业务日期。")
    count, first, last = rows[0]
    if count == 0 and first is None and last is None:
        return None
    try:
        start, end = (date.fromisoformat(str(v)[:10]) for v in (first, last))
        if int(count) > 0 and start <= end and all(d.year * 100 + d.month == month for d in (start, end)):
            return start, end
    except (TypeError, ValueError):
        pass
    raise ValueError("日明细的计数和采集日期与报告月不匹配，请按相同范围重新查询。")


def render_sales_evidence(draft, tables, unit="万元", question=""):
    anchor = _grid(tables, "report_month")
    if len(anchor) != 1 or anchor[0][0] is None:
        raise ValueError("需要一个非空 report_month 以确定报告期间。")
    month = _month(anchor[0][0])
    monthly = {}
    for key, actual, target in _grid(tables, "year_month actual_wan target_wan"):
        key = _month(key)
        if key in monthly:
            raise ValueError("月度底表每个月须只有一行，请在 SQL 实验室按年月聚合后执行。")
        monthly[key] = (_amount(actual), _amount(target))
    summary, periods = _periods(month, monthly, unit)
    brand_summary, drivers, lead = _drivers(month, _grid(tables, "year_month brand province actual_wan target_wan"), monthly, unit)
    coverage = _coverage(tables, month)
    # The model can repeat a table using its own arithmetic after the placeholder.
    # Use the complete verified block as that section's body in the delivered report.
    parts = re.split(r"(?m)^## (?!#)(.+?)\s*$", draft)
    sections = [(title.strip(), body.strip()) for title, body in zip(parts[1::2], parts[2::2])]
    if len(sections) != 5 or any(tag not in sections[i][1] for i, tag in enumerate((SUMMARY, PERIODS, DRIVERS))):
        raise ValueError("请输出模板的五个二级标题，前三节分别包含 " + "、".join((SUMMARY, PERIODS, DRIVERS)) + "。")
    period = f"{month // 100}年{month % 100}月"
    scope = question.removeprefix("请按强生中国销售业绩分析报告模板生成 DDI 报告。").strip()
    if not scope or scope.startswith("使用最近有已结算月度数据的月份、当前账号可见的全部业务范围"):
        scope = "当前账号可见的全部业务范围"
    scope = re.sub(r"[\r\n]+", " ", scope)
    header = f"# 强生中国销售业绩分析报告\n\n{period} · {'人民币万元' if unit == '万元' else unit}\n\n查询范围及要求：{scope}\n\n数据来源：月度结算业绩和 DDI 日纯销明细。"
    if coverage is None:
        daily = f"{period}在所选范围内没有日纯销明细。累计纯销额、目标完成率、参考进度和进度差均为“—”。"
        takeaway = "本月缺少 DDI 日纯销记录，下一步核对当月明细的采集范围。"
        follow = ("| 跟进对象 | 本期发现 | 下一步核查 | 下次复看 |\n|---|---|---|---|\n"
                  f"| {lead} | {brand_summary} | 按省份核对终端销售量、金额和机构等级分布 | 下次月结核对同比增量与目标缺口 |\n"
                  f"| DDI 日纯销 | {period}没有日明细 | 与数据负责人核对当月的采集范围与落库日期 | 数据补齐后复看累计纯销额与进度差 |")
    else:
        start, end = coverage
        takeaway = f"本月 DDI 日明细覆盖 {start} 至 {end}，进度按同范围可比目标核对。"
        daily = f"日明细覆盖 {start} 至 {end}。\n\n" + sections[3][1]
        follow = sections[4][1]
    bodies = (summary + brand_summary + takeaway, periods, drivers, daily, follow)
    return header + "".join(f"\n\n## {section[0]}\n\n{body}" for section, body in zip(sections, bodies))


def completed_monthly_report(tables, template):
    """A default report with no daily records needs no further model estimates."""
    try:
        anchor = _grid(tables, "report_month")
        if len(anchor) != 1 or _coverage(tables, _month(anchor[0][0])) is not None:
            return None
        headings = re.findall(r"(?m)^## (.+)$", template)
        if len(headings) != 5:
            return None
        draft = "\n".join(f"## {heading}\n{body}" for heading, body in zip(
            headings, (SUMMARY, PERIODS, DRIVERS, "", ""),
        ))
        return render_sales_evidence(draft, tables)
    except ValueError:
        return None
