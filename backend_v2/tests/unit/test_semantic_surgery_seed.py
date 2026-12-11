"""强生外科种子定义：结构零错误、30 个 KPI 都有、每个指标在全部可用维度下可编译。"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from xiaoying_quick.modules.semantic import (
    compile_query,
    parse_layer,
    prompt_catalog,
    resolve_query,
    validate_layer,
)

SEED = Path(__file__).resolve().parents[3] / "knowledge_gilead" / "semantic" / "surgery.json"

# 业务知识.md §6 的 30 个 KPI → 语义层指标 id（一个 KPI 可能对应多个指标，如 LT 分 IMS / NTS）
KPI_METRICS = {
    1: ["ims_act"], 2: ["ims_bp"], 3: ["ims_achi"], 4: ["ims_annual_achi"], 5: ["ims_yoy"],
    6: ["ims_price_change"], 7: ["ims_vol_growth"], 8: ["nts_act"], 9: ["nts_plan"],
    10: ["nts_lt", "ims_lt"], 11: ["nts_achi"], 12: ["nts_yoy"], 13: ["vbp_act"], 14: ["vbp_bp"],
    15: ["vbp_achi"], 16: ["vbp_yoy"], 17: ["ims_gap", "nts_gap"],
    18: ["hospitals_with_sales", "hospitals_with_bp"], 19: ["growth_hospitals"],
    20: ["vbp_cycle_month"], 21: ["contract_fulfill_rate"], 22: ["ims_lt_achi", "nts_lt_achi"],
    23: ["ims_projection"], 24: ["ly_mtd_progress"], 25: ["ncs_target_hospitals"],
    26: ["ncs_visited_hospitals"], 27: ["ncs_coverage"], 28: ["ncs_dept_meetings"],
    29: ["sfx_penetration", "snow_adv_penetration"], 30: ["ims_qty", "nts_qty"],
}


@pytest.fixture(scope="module")
def layer():
    parsed, errors = parse_layer(json.loads(SEED.read_text(encoding="utf-8")))
    assert errors == []
    return parsed


def test_every_kpi_is_defined_and_queryable(layer) -> None:
    for kpi, metric_ids in KPI_METRICS.items():
        for metric_id in metric_ids:
            metric = layer.metric(metric_id)
            assert metric is not None, f"KPI {kpi} 缺指标 {metric_id}"
            assert not metric.hidden, f"KPI {kpi} 的 {metric_id} 不应隐藏"


def test_every_metric_compiles_in_every_dimension(layer) -> None:
    report = validate_layer(layer, dialect="mysql")
    assert report.ok, [i.as_dict() for i in report.issues]
    assert report.checked > 200


@pytest.mark.parametrize(
    ("question", "payload", "expected"),
    [
        ("BIO 今年 YTD 的 BP 和达成", {"metrics": ["IMS BP", "达成率"], "filters": [
            {"dimension": "BU", "values": ["生物外科"]}], "time": {"window": "ytd", "anchor": "2026-11"}},
         ["product_bu", "'BIO'", "'EN'"]),
        ("11 月对 LT 的进度", {"metrics": ["对预测达成"], "time": {"anchor": "2026-11"}},
         ["jjmc_module = 'IMS'", "LPAD"]),
        ("12 月预计销售额", {"metrics": ["月末预测"], "time": {"window": "mtd", "anchor": "2026-12-07"}},
         ["'2026-12-01'", "'2026-12-07'", "'2026-12-31'", "is_weekend"]),
        ("WCH 目标医院覆盖率", {"metrics": ["覆盖率"], "dimensions": ["bu"], "time": {"window": "ytd"}},
         ["cfg_customer_ncs_tag", "'非临科内会'"]),
        ("扣价增长", {"metrics": ["扣价增长"], "time": {"window": "ytd"}},
         ["ly_quantity_ea", "ly_amount"]),
        ("GD Alliance 签约完成率", {"metrics": ["签约完成率"], "filters": [
            {"dimension": "联盟", "values": ["广东联盟"]}]}, ["'GD Alliance'", "MAX(x.year_month)"]),
    ],
)
def test_typical_questions_compile(layer, question, payload, expected) -> None:
    compiled = compile_query(layer, resolve_query(layer, payload), dialect="mysql")
    for fragment in expected:
        assert fragment in compiled.sql, f"{question}：SQL 缺少 {fragment}"


def test_unsupported_cases_from_md_are_rejected(layer) -> None:
    from xiaoying_quick.modules.semantic import SemanticQueryError

    # LT 只有 Surgery 整体月度值，不能按 BU 拆；BP 挂单产品编码，不能按 SKU 拆
    for payload in (
        {"metrics": ["ims_lt"], "dimensions": ["bu"]},
        {"metrics": ["ims_bp"], "dimensions": ["product"]},
    ):
        with pytest.raises(SemanticQueryError) as info:
            resolve_query(layer, payload)
        assert info.value.kind == "unsupported_dimension"


def test_real_question_gaps_now_supported(layer) -> None:
    # 真实问题需要：医院级年度达成（BP 有 customer_code）、IMS 经 dim_hospital 取省份/分级
    for payload in (
        {"metrics": ["ims_bp"], "dimensions": ["hospital"]},
        {"metrics": ["ims_annual_achi"], "dimensions": ["hospital"]},
        {"metrics": ["ims_act"], "dimensions": ["province"]},
        {"metrics": ["ims_gap"], "dimensions": ["province", "hospital"]},
        {"metrics": ["sfx_penetration"], "dimensions": ["province"]},
        {"metrics": ["growth_hospitals"], "dimensions": ["segment"]},
        {"metrics": ["vbp_gap"], "dimensions": ["vbp_batch", "province"]},
    ):
        resolved = resolve_query(layer, payload)
        compile_query(layer, resolved, dialect="mysql")


def test_default_anchor_is_last_complete_month(layer) -> None:
    compiled = compile_query(layer, resolve_query(layer, {"metrics": ["ims_bp"]}), dialect="mysql")
    assert "'2026-11' AND '2026-11'" in compiled.sql


def test_catalog_fits_in_prompt(layer) -> None:
    text = prompt_catalog(layer, version=1)
    assert len(text) < 9000
    assert "ims_achi｜IMS 计划达成率" in text
