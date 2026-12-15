"""系统默认看板「IMS 业绩概览」：实时查语义层，并按查看人的数据范围过滤。"""

from __future__ import annotations

import sqlite3

import pytest

from xiaoying_quick.application.system_board import build_ims_overview
from xiaoying_quick.modules.semantic import ScopeGrant, ScopeRule, SemanticScope, parse_layer

LAYER, _errors = parse_layer({
    "dialect": "mysql",
    "default_anchor": "2026-02",
    "data_boundaries": {"ims_actual": "2026-02", "ims_bp": "2026-12"},
    "models": [
        {"id": "ims_actual", "label": "IMS 月度实际", "table": "sales", "time": {"expr": "{t}.ym", "grain": "month"},
         "joins": [{"id": "hospital", "table": "dim_hospital", "on": "{hospital}.customer_code = {t}.customer_code"}],
         "measures": [{"id": "amount", "agg": "sum", "expr": "{t}.amount"},
                      {"id": "amount_ly", "agg": "sum", "expr": "{t}.ly_amount"}]},
        {"id": "ims_bp", "label": "IMS 计划", "table": "bp", "time": {"expr": "{t}.ym", "grain": "month"},
         "measures": [{"id": "bp_amount", "agg": "sum", "expr": "{t}.bp_amount"}]},
    ],
    "dimensions": [
        {"id": "bu", "label": "BU", "values": [{"value": "BIO"}, {"value": "WCH"}],
         "bindings": {"ims_actual": {"expr": "{t}.lv2", "value_map": {"BIO": "EN", "WCH": "EU"}},
                      "ims_bp": {"expr": "{t}.lv2", "value_map": {"BIO": "EN", "WCH": "EU"}}}},
        {"id": "org", "label": "组织", "bindings": {"ims_actual": {"expr": "{t}.org_id"}, "ims_bp": {"expr": "{t}.org_id"}}},
        {"id": "hospital", "label": "医院", "bindings": {"ims_actual": {"expr": "{t}.customer_code"}}},
    ],
    "metrics": [
        {"id": "ims_act", "type": "simple", "label": "IMS 实际销售额", "unit": "amount", "model": "ims_actual", "measure": "amount"},
        {"id": "ims_act_ly", "type": "simple", "label": "IMS 去年同期销售额", "unit": "amount", "model": "ims_actual", "measure": "amount_ly"},
        {"id": "ims_bp", "type": "simple", "label": "IMS 计划销售额", "unit": "amount", "model": "ims_bp", "measure": "bp_amount"},
        {"id": "ims_bp_full_year", "type": "simple", "label": "IMS 全年计划", "unit": "amount", "model": "ims_bp",
         "measure": "bp_amount", "time_scope": "full_year", "hidden": True},
        {"id": "ims_achi", "type": "derived", "label": "IMS 计划达成率", "unit": "ratio", "expr": "{ims_act} / NULLIF({ims_bp}, 0)"},
        {"id": "ims_annual_achi", "type": "derived", "label": "IMS 全年预算达成率", "unit": "ratio",
         "expr": "{ims_act} / NULLIF({ims_bp_full_year}, 0)"},
        {"id": "ims_yoy", "type": "derived", "label": "IMS 销售额增长率", "unit": "ratio",
         "expr": "({ims_act} - {ims_act_ly}) / NULLIF({ims_act_ly}, 0)"},
        {"id": "ims_gap", "type": "derived", "label": "IMS Gap", "unit": "amount", "expr": "{ims_act} - {ims_bp}"},
    ],
})
assert _errors == []

ORG_A = SemanticScope(grants=(ScopeGrant(rules=(ScopeRule("org", "in", ("A",)),), label="辖区 A"),))


class _Executor:
    dialect = "sqlite"
    label = "测试库"

    def __init__(self) -> None:
        self.db = sqlite3.connect(":memory:")
        self.db.executescript(
            """
            CREATE TABLE sales (ym TEXT, customer_code TEXT, lv2 TEXT, org_id TEXT, amount REAL, ly_amount REAL);
            INSERT INTO sales VALUES ('2026-01','H1','EN','A',100,80), ('2026-02','H1','EU','A',50,50),
                                     ('2026-01','H2','EN','B',300,200), ('2026-02','H3','EU','B',150,100);
            CREATE TABLE bp (ym TEXT, lv2 TEXT, org_id TEXT, bp_amount REAL);
            CREATE TABLE dim_hospital (customer_code TEXT, customer_name TEXT);
            INSERT INTO dim_hospital VALUES ('H1','一院'), ('H2','二院'), ('H3','三院');
            """
        )
        for month in range(1, 13):
            ym = f"2026-{month:02d}"
            self.db.execute("INSERT INTO bp VALUES (?, 'EN', 'A', 50), (?, 'EN', 'B', 100)", (ym, ym))
        self.sql: list[str] = []

    def execute(self, sql: str, max_rows: int):
        self.sql.append(sql)
        cursor = self.db.execute(sql)
        return tuple(c[0] for c in cursor.description), tuple(cursor.fetchall()[:max_rows]), False, 1


def test_unrestricted_ytd_overview() -> None:
    board = build_ims_overview(LAYER, _Executor(), None)
    assert board["denied"] is False and board["errors"] == {}
    assert board["window"] == "ytd" and board["anchor"] == "2026-02"
    assert board["time_progress"] == pytest.approx(2 / 12)
    k = board["kpis"]
    assert k["ims_act"] == 600 and k["ims_act_ly"] == 430 and k["ims_bp"] == 300
    assert k["ims_achi"] == pytest.approx(2.0) and k["ims_gap"] == 300
    assert k["ims_yoy"] == pytest.approx(170 / 430)
    assert k["ims_bp_full_year"] == pytest.approx(1800) and k["ims_annual_achi"] == pytest.approx(600 / 1800)
    assert [(r["month"], r["ims_act"], r["ims_bp"]) for r in board["trend"]] == [("2026-01", 400, 150), ("2026-02", 200, 150)]
    bu = {r["bu"]: r for r in board["bu"]}
    assert bu["BIO"]["ims_act"] == 400 and bu["BIO"]["share"] == pytest.approx(400 / 600)
    assert bu["WCH"]["ims_achi"] is None  # WCH 没有 BP
    assert [(h["hospital"], h["name"], h["ims_act"]) for h in board["hospitals"]] == [
        ("H2", "二院", 300), ("H1", "一院", 150), ("H3", "三院", 150)]  # 金额相同按编码排，结果稳定
    assert board["scope"]["mode"] == "all"


def test_restricted_viewer_sees_only_their_scope() -> None:
    board = build_ims_overview(LAYER, _Executor(), ORG_A)
    k = board["kpis"]
    assert k["ims_act"] == 150 and k["ims_bp"] == 100 and k["ims_achi"] == pytest.approx(1.5)
    assert k["ims_bp_full_year"] == pytest.approx(600) and k["ims_annual_achi"] == pytest.approx(0.25)
    assert [h["hospital"] for h in board["hospitals"]] == ["H1"]
    assert sum(r["ims_act"] for r in board["trend"]) == 150
    assert board["scope"]["mode"] == "restricted" and "辖区 A" in board["scope"]["description"]


def test_denied_viewer_gets_no_numbers() -> None:
    board = build_ims_overview(LAYER, _Executor(), SemanticScope(grants=()))
    assert board["denied"] is True and "尚未获得数据范围授权" in board["message"]
    assert board["kpis"] == {} and board["trend"] == [] and board["hospitals"] == []


def test_month_and_quarter_windows() -> None:
    month = build_ims_overview(LAYER, _Executor(), None, window="month", anchor="2026-01")
    assert month["kpis"]["ims_act"] == 400 and month["time_progress"] is None
    # 当月看不了全年进度，指标卡不给全年达成
    assert "ims_annual_achi" not in month["kpis"]
    quarter = build_ims_overview(LAYER, _Executor(), None, window="qtd", anchor="2026-02")
    assert quarter["kpis"]["ims_act"] == 600 and quarter["time_progress"] == pytest.approx(2 / 3)
    # 月度走势总是当年 1 月到所选月，与窗口无关
    assert [r["month"] for r in month["trend"]] == ["2026-01"]
    assert [r["month"] for r in quarter["trend"]] == ["2026-01", "2026-02"]


def test_bad_inputs_are_rejected() -> None:
    with pytest.raises(ValueError, match="window"):
        build_ims_overview(LAYER, _Executor(), None, window="week")
    with pytest.raises(ValueError, match="anchor"):
        build_ims_overview(LAYER, _Executor(), None, anchor="2026-13")
    with pytest.raises(ValueError, match="最新数据"):
        build_ims_overview(LAYER, _Executor(), None, anchor="2026-05")


def test_hospital_names_fall_back_to_codes() -> None:
    executor = _Executor()
    executor.db.execute("DROP TABLE dim_hospital")
    board = build_ims_overview(LAYER, executor, None)
    assert board["hospitals"][0] == {"hospital": "H2", "name": "H2", "ims_act": 300, "ims_yoy": pytest.approx(0.5)}
