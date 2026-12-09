"""时间窗口解析：把查询里的 time 规格展开成具体起止。

月粒度用 YYYY-MM 字符串，日粒度用 YYYY-MM-DD 字符串；两者都按字符串比较，
与事实表的存储格式一致（year_month 是 'YYYY-MM' 文本）。
"""

from __future__ import annotations

import calendar
import re
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any

WINDOWS = frozenset({"month", "mtd", "qtd", "ytd"})
_MONTH = re.compile(r"^(\d{4})-(\d{2})$")
_DAY = re.compile(r"^(\d{4})-(\d{2})-(\d{2})$")


class TimeSpecError(ValueError):
    """时间规格不合法或超出数据边界。"""


@dataclass(frozen=True)
class TimeRange:
    start: str
    end: str
    ly_start: str
    ly_end: str
    # 窗口所在的完整周期（mtd 时是整月），供「月末预测」这类模板用
    period_start: str
    period_end: str
    grain: str
    # 去年同一完整周期（「历史同期进度」= 去年同月截至同日 ÷ 去年同月全月）
    ly_period_start: str = ""
    ly_period_end: str = ""

    def describe(self) -> str:
        return self.start if self.start == self.end else f"{self.start} 至 {self.end}"


@dataclass(frozen=True)
class TimeSpec:
    window: str | None = None
    anchor: str | None = None
    start: str | None = None
    end: str | None = None

    @classmethod
    def parse(cls, raw: Any) -> TimeSpec:
        if raw is None:
            return cls()
        if not isinstance(raw, Mapping):
            raise TimeSpecError("time 必须是对象，如 {\"window\": \"ytd\", \"anchor\": \"2026-11\"}")
        window = str(raw.get("window") or "").strip().lower() or None
        anchor = str(raw.get("anchor") or "").strip() or None
        start = str(raw.get("start") or "").strip() or None
        end = str(raw.get("end") or "").strip() or None
        if window and window not in WINDOWS:
            raise TimeSpecError(f"time.window「{window}」不支持，可选 month / mtd / qtd / ytd")
        if (start or end) and window:
            raise TimeSpecError("time 里 window 与 start/end 只能二选一")
        if (start and not end) or (end and not start):
            raise TimeSpecError("time.start 与 time.end 须同时给出")
        return cls(window=window, anchor=anchor, start=start, end=end)

    @property
    def empty(self) -> bool:
        return not (self.window or self.anchor or self.start or self.end)


def resolve_time(
    spec: TimeSpec,
    *,
    grain: str,
    boundary: str | None,
    scope: str = "window",
) -> TimeRange:
    """按模型粒度展开时间窗口。

    没给 time 时取数据边界所在月（数据最新月）。scope=full_year 时忽略窗口、取 anchor 所在年全年。
    """

    if grain == "day":
        return _resolve_day(spec, boundary=boundary, scope=scope)
    return _resolve_month(spec, boundary=boundary, scope=scope)


def _resolve_month(spec: TimeSpec, *, boundary: str | None, scope: str) -> TimeRange:
    boundary_month = _to_month(boundary) if boundary else None
    if spec.start and spec.end:
        start, end = _to_month(spec.start, "time.start"), _to_month(spec.end, "time.end")
        if start > end:
            raise TimeSpecError(f"time.start {start} 晚于 time.end {end}")
        _check_boundary(end, boundary_month)
        year = int(end[:4])
        if scope == "full_year":
            return _month_range(f"{year}-01", f"{year}-12")
        return _month_range(start, end)
    anchor = _to_month(spec.anchor, "time.anchor") if spec.anchor else boundary_month
    if anchor is None:
        raise TimeSpecError("缺少时间：请给出 time.anchor（YYYY-MM）或 start/end")
    _check_boundary(anchor, boundary_month)
    year, month = int(anchor[:4]), int(anchor[5:7])
    if scope == "full_year":
        return _month_range(f"{year}-01", f"{year}-12")
    window = spec.window or "month"
    if window in ("month", "mtd"):
        start = anchor
    elif window == "qtd":
        start = f"{year}-{(month - 1) // 3 * 3 + 1:02d}"
    else:
        start = f"{year}-01"
    return _month_range(start, anchor)


def _resolve_day(spec: TimeSpec, *, boundary: str | None, scope: str) -> TimeRange:
    boundary_day = _to_day(boundary) if boundary else None
    if spec.start and spec.end:
        start = _to_day(spec.start, "time.start", end_of_month=False)
        end = _to_day(spec.end, "time.end", end_of_month=True)
        if start > end:
            raise TimeSpecError(f"time.start {start} 晚于 time.end {end}")
        _check_boundary(end, boundary_day)
        return _day_range(start, end, period_start=start, period_end=end)
    if spec.anchor:
        if _MONTH.match(spec.anchor):
            # 只给到月：取整月，但不越过数据边界
            month_start = f"{spec.anchor}-01"
            month_end = _month_end(spec.anchor)
            anchor = min(month_end, boundary_day) if boundary_day else month_end
            if boundary_day and month_start > boundary_day:
                raise TimeSpecError(f"数据只到 {boundary_day}，没有 {spec.anchor} 的数据")
        else:
            anchor = _to_day(spec.anchor, "time.anchor")
            _check_boundary(anchor, boundary_day)
    elif boundary_day:
        anchor = boundary_day
    else:
        raise TimeSpecError("缺少时间：请给出 time.anchor（YYYY-MM-DD）或 start/end")
    year, month = anchor[:4], anchor[5:7]
    period_start, period_end = f"{year}-{month}-01", _month_end(f"{year}-{month}")
    if scope == "full_year":
        return _day_range(f"{year}-01-01", f"{year}-12-31", f"{year}-01-01", f"{year}-12-31")
    window = spec.window or "mtd"
    if window in ("month", "mtd"):
        start = period_start
    elif window == "qtd":
        start = f"{year}-{(int(month) - 1) // 3 * 3 + 1:02d}-01"
    else:
        start = f"{year}-01-01"
    if window == "month":
        return _day_range(period_start, period_end, period_start, period_end)
    return _day_range(start, anchor, period_start, period_end)


def _month_range(start: str, end: str) -> TimeRange:
    return TimeRange(
        start=start,
        end=end,
        ly_start=_shift_year(start),
        ly_end=_shift_year(end),
        period_start=start,
        period_end=end,
        grain="month",
        ly_period_start=_shift_year(start),
        ly_period_end=_shift_year(end),
    )


def _day_range(start: str, end: str, period_start: str, period_end: str) -> TimeRange:
    return TimeRange(
        start=start,
        end=end,
        ly_start=_shift_day(start),
        ly_end=_shift_day(end),
        period_start=period_start,
        period_end=period_end,
        grain="day",
        ly_period_start=_shift_day(period_start),
        ly_period_end=_ly_period_end(period_end),
    )


def _to_month(value: str | None, field_name: str = "时间") -> str:
    text = str(value or "").strip()
    match = _MONTH.match(text) or _DAY.match(text)
    if not match or not 1 <= int(match.group(2)) <= 12:
        raise TimeSpecError(f"{field_name}「{text}」格式不对，应为 YYYY-MM")
    return f"{match.group(1)}-{match.group(2)}"


def _to_day(value: str | None, field_name: str = "时间", *, end_of_month: bool = False) -> str:
    text = str(value or "").strip()
    if _MONTH.match(text):
        return _month_end(text) if end_of_month else f"{text}-01"
    match = _DAY.match(text)
    if not match:
        raise TimeSpecError(f"{field_name}「{text}」格式不对，应为 YYYY-MM-DD")
    return text


def _check_boundary(value: str, boundary: str | None) -> None:
    if boundary and value > boundary:
        raise TimeSpecError(f"数据最新只到 {boundary}，{value} 超出数据范围；请改用 {boundary} 或更早")


def _shift_year(value: str) -> str:
    return f"{int(value[:4]) - 1}{value[4:]}"


def _shift_day(value: str) -> str:
    year, month, day = int(value[:4]) - 1, int(value[5:7]), int(value[8:10])
    # 闰年 2-29 平移到去年取 2-28
    day = min(day, calendar.monthrange(year, month)[1])
    return f"{year:04d}-{month:02d}-{day:02d}"


def _ly_period_end(value: str) -> str:
    """去年同期周期的结束日：月末要落到去年那个月的月末（2 月 29 日 → 2 月 28 日）。"""

    year, month, day = int(value[:4]) - 1, int(value[5:7]), int(value[8:10])
    last = calendar.monthrange(year, month)[1]
    if day >= calendar.monthrange(year + 1, month)[1]:
        day = last
    return f"{year:04d}-{month:02d}-{min(day, last):02d}"


def _month_end(month: str) -> str:
    year, mon = int(month[:4]), int(month[5:7])
    return f"{month}-{calendar.monthrange(year, mon)[1]:02d}"
