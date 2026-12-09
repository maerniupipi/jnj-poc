from __future__ import annotations

import pytest

from xiaoying_quick.modules.semantic.timewin import TimeSpec, TimeSpecError, resolve_time


def _month(raw, boundary="2026-11", scope="window"):
    return resolve_time(TimeSpec.parse(raw), grain="month", boundary=boundary, scope=scope)


def test_ytd() -> None:
    r = _month({"window": "ytd", "anchor": "2026-11"})
    assert (r.start, r.end, r.ly_start, r.ly_end) == ("2026-01", "2026-11", "2025-01", "2025-11")


def test_qtd_uses_quarter_first_month() -> None:
    r = _month({"window": "qtd", "anchor": "2026-11"})
    assert (r.start, r.end) == ("2026-10", "2026-11")
    assert _month({"window": "qtd", "anchor": "2026-03"}).start == "2026-01"


def test_month_and_default_to_boundary() -> None:
    assert (_month({"window": "month", "anchor": "2026-05"}).start) == "2026-05"
    r = _month(None)
    assert (r.start, r.end) == ("2026-11", "2026-11")


def test_explicit_range() -> None:
    r = _month({"start": "2025-01", "end": "2025-12"})
    assert (r.start, r.end, r.ly_start) == ("2025-01", "2025-12", "2024-01")


def test_full_year_scope() -> None:
    r = _month({"window": "ytd", "anchor": "2026-11"}, scope="full_year")
    assert (r.start, r.end) == ("2026-01", "2026-12")


def test_full_year_scope_not_limited_by_boundary_of_other_model() -> None:
    # 全年 BP 要取到 12 月，即使 anchor 只到 11 月
    r = _month({"window": "ytd", "anchor": "2026-11"}, boundary="2026-12", scope="full_year")
    assert r.end == "2026-12"


def test_beyond_boundary() -> None:
    with pytest.raises(TimeSpecError, match="数据最新只到 2026-11"):
        _month({"window": "month", "anchor": "2026-12"})


def test_bad_format_and_conflicts() -> None:
    with pytest.raises(TimeSpecError, match="格式不对"):
        _month({"window": "month", "anchor": "202611"})
    with pytest.raises(TimeSpecError, match="二选一"):
        TimeSpec.parse({"window": "ytd", "start": "2026-01", "end": "2026-02"})
    with pytest.raises(TimeSpecError, match="不支持"):
        TimeSpec.parse({"window": "weekly"})


def test_day_mtd() -> None:
    r = resolve_time(
        TimeSpec.parse({"window": "mtd", "anchor": "2026-12-07"}), grain="day", boundary="2026-12-07"
    )
    assert (r.start, r.end) == ("2026-12-01", "2026-12-07")
    assert (r.period_start, r.period_end) == ("2026-12-01", "2026-12-31")
    assert (r.ly_start, r.ly_end) == ("2025-12-01", "2025-12-07")


def test_day_default_is_mtd_at_boundary() -> None:
    r = resolve_time(TimeSpec(), grain="day", boundary="2026-12-07")
    assert (r.start, r.end) == ("2026-12-01", "2026-12-07")


def test_day_month_anchor_clamped_to_boundary() -> None:
    r = resolve_time(TimeSpec.parse({"anchor": "2026-12"}), grain="day", boundary="2026-12-07")
    assert r.end == "2026-12-07"


def test_leap_day_shift() -> None:
    r = resolve_time(
        TimeSpec.parse({"start": "2028-02-01", "end": "2028-02-29"}), grain="day", boundary=None
    )
    assert r.ly_end == "2027-02-28"


def test_ly_period_for_day_mtd() -> None:
    r = resolve_time(
        TimeSpec.parse({"window": "mtd", "anchor": "2026-12-07"}), grain="day", boundary="2026-12-07"
    )
    assert (r.ly_period_start, r.ly_period_end) == ("2025-12-01", "2025-12-31")
    leap = resolve_time(TimeSpec.parse({"anchor": "2029-02-10"}), grain="day", boundary=None)
    # 2029-02 整月的去年同期是 2028-02 整月，闰年要到 29 日
    assert leap.ly_period_end == "2028-02-29"
