"""编译器测试：编译成 sqlite 后真跑一遍，数值按手算核对。"""

from __future__ import annotations

import pytest
from semantic_fixtures import layer_raw, sqlite_db

from xiaoying_quick.modules.semantic.compiler import SemanticCompileError, compile_query
from xiaoying_quick.modules.semantic.query import SemanticQueryError, resolve_query
from xiaoying_quick.modules.semantic.schema import parse_layer
from xiaoying_quick.modules.semantic.timewin import TimeSpecError


def _layer(raw=None):
    layer, errors = parse_layer(raw or layer_raw())
    assert errors == []
    return layer


def _run(payload, raw=None):
    layer = _layer(raw)
    compiled = compile_query(layer, resolve_query(layer, payload), dialect="sqlite")
    cursor = sqlite_db().execute(compiled.sql)
    columns = [c[0] for c in cursor.description]
    return compiled, [dict(zip(columns, row)) for row in cursor.fetchall()]


YTD = {"window": "ytd", "anchor": "2026-03"}


def test_simple_no_dimension() -> None:
    compiled, rows = _run({"metrics": ["销售额"], "time": YTD})
    assert rows == [{"act": 650}]
    assert compiled.columns == ("act",)
    assert compiled.labels["act"] == "实际销售额"


def test_default_time_is_boundary_month() -> None:
    _, rows = _run({"metrics": ["act"]})
    assert rows == [{"act": 300}]  # sales 最新月 2026-03


def test_dimension_with_value_map_filter() -> None:
    _, rows = _run(
        {
            "metrics": ["act"],
            "filters": [{"dimension": "事业部", "op": "eq", "values": ["生物外科"]}],
            "time": YTD,
        }
    )
    assert rows == [{"act": 350}]


def test_join_dimension_and_order() -> None:
    _, rows = _run(
        {
            "metrics": ["act"],
            "dimensions": ["产品线"],
            "time": YTD,
            "order_by": [{"field": "act", "desc": True}],
        }
    )
    assert rows == [{"product_line": "SNOW", "act": 350}, {"product_line": "VICRYL", "act": 300}]


def test_month_dimension() -> None:
    _, rows = _run({"metrics": ["act"], "dimensions": ["month"], "time": YTD})
    assert [(r["month"], r["act"]) for r in rows] == [
        ("2026-01", 100),
        ("2026-02", 250),
        ("2026-03", 300),
    ]


def test_filtered_measures_merge_into_one_subquery() -> None:
    compiled, rows = _run({"metrics": ["act", "vbp_act", "hospital_count"], "time": YTD})
    assert rows == [{"act": 650, "vbp_act": 150, "hospital_count": 3}]
    assert compiled.sql.count("FROM sales") == 1


def test_cross_grain_achievement_by_bu() -> None:
    # 实际在产品粒度、计划只到 BU；Robotics 只有计划，没有实际
    _, rows = _run({"metrics": ["act", "bp", "achi"], "dimensions": ["bu"], "time": YTD})
    by_bu = {r["bu"]: r for r in rows}
    # sales 表上 BU 写作 EN/EU，plan 表上写作 BIO/WCH，输出键必须统一成业务值
    assert set(by_bu) == {"BIO", "WCH", "Robotics"}
    assert by_bu["BIO"]["act"] == 350 and by_bu["BIO"]["bp"] == 400
    assert by_bu["BIO"]["achi"] == pytest.approx(350 / 400)
    assert by_bu["WCH"]["act"] == 300 and by_bu["WCH"]["bp"] == 400
    assert by_bu["Robotics"]["act"] is None and by_bu["Robotics"]["bp"] == 50


def test_achievement_without_dimension() -> None:
    _, rows = _run({"metrics": ["达成率", "gap"], "time": YTD})
    assert rows[0]["achi"] == pytest.approx(650 / 850)
    assert rows[0]["gap"] == pytest.approx(650 - 850)


def test_full_year_scope() -> None:
    _, rows = _run({"metrics": ["annual_achi"], "time": YTD})
    # 全年 BP：2026 全年合计 = 400 + 400 + 500 + 1000 + 50
    assert rows[0]["annual_achi"] == pytest.approx(650 / 2350)


def test_nested_derived_with_template() -> None:
    compiled, rows = _run({"metrics": ["yoy", "price_change", "vol_growth"], "time": YTD})
    act, ly = 650, 440
    # 按 SKU：P1 amt300 qty30 ly180 lyqty20；P2 50/5/50/5；P3 300/30/210/26
    price = ((300 / 30 - 180 / 20) * 20 + (50 / 5 - 50 / 5) * 5 + (300 / 30 - 210 / 26) * 26) / 440
    row = rows[0]
    assert row["yoy"] == pytest.approx((act - ly) / ly)
    assert row["price_change"] == pytest.approx(price)
    assert row["vol_growth"] == pytest.approx((act - ly) / ly - price)
    assert "act_ly" not in row


def test_template_with_dimension_and_filter() -> None:
    _, rows = _run(
        {
            "metrics": ["price_change"],
            "dimensions": ["bu"],
            "filters": [{"dimension": "bu", "op": "in", "values": ["WCH"]}],
            "time": YTD,
        }
    )
    assert rows == [{"bu": "WCH", "price_change": pytest.approx((300 / 30 - 210 / 26) * 26 / 210)}]


def test_limit_and_mysql_output() -> None:
    layer = _layer()
    compiled = compile_query(
        layer,
        resolve_query(layer, {"metrics": ["act"], "dimensions": ["hospital"], "limit": 2}),
        dialect="mysql",
    )
    assert compiled.sql.endswith("LIMIT 2")
    assert "`hospital`" in compiled.sql


def test_unsupported_dimension_for_cross_grain_metric() -> None:
    layer = _layer()
    with pytest.raises(SemanticQueryError) as info:
        resolve_query(layer, {"metrics": ["achi"], "dimensions": ["hospital"]})
    assert info.value.kind == "unsupported_dimension"
    assert "bu" in info.value.candidates


def test_unknown_metric_has_candidates() -> None:
    layer = _layer()
    with pytest.raises(SemanticQueryError) as info:
        resolve_query(layer, {"metrics": ["达成"]})
    assert info.value.kind == "unknown"
    assert "achi" in info.value.candidates


def test_out_of_scope_metric() -> None:
    layer = _layer()
    with pytest.raises(SemanticQueryError) as info:
        resolve_query(layer, {"metrics": ["Robotics 手术量"]})
    assert info.value.kind == "out_of_scope"


def test_hidden_metric_not_queryable() -> None:
    layer = _layer()
    with pytest.raises(SemanticQueryError):
        resolve_query(layer, {"metrics": ["act_ly"]})


def test_time_beyond_boundary() -> None:
    layer = _layer()
    with pytest.raises(TimeSpecError, match="2026-03"):
        compile_query(
            layer, resolve_query(layer, {"metrics": ["act"], "time": {"anchor": "2026-05"}})
        )


def test_unknown_join_reference_is_compile_error() -> None:
    raw = layer_raw()
    raw["dimensions"][1]["bindings"]["sales"]["expr"] = "{ghost}.line"
    layer = _layer(raw)
    with pytest.raises(SemanticCompileError, match="ghost"):
        compile_query(layer, resolve_query(layer, {"metrics": ["act"], "dimensions": ["product_line"]}))


def test_default_anchor_caps_boundaries() -> None:
    raw = layer_raw()
    raw["default_anchor"] = "2026-02"
    _, rows = _run({"metrics": ["act"]}, raw)
    assert rows == [{"act": 250}]


def test_all_filtered_measures_prune_empty_groups() -> None:
    _, rows = _run({"metrics": ["vbp_act"], "dimensions": ["hospital"], "time": YTD})
    # 只有 H1 有 VBP 销售；H2/H3/H4 不应以空行出现
    assert rows == [{"hospital": "H1", "vbp_act": 150}]
