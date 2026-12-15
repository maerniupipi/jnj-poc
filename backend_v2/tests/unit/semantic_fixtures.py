"""语义层单元测试共用的迷你定义与 SQLite 数据。

三张表模拟真实场景里的关键难点：
- sales：月 × 产品 × 医院事实，带去年同期列；
- plan：计划只到月 × BU，粒度比实际粗；
- product：产品维表，BU 在两张事实表上取值写法不同（EN ↔ BIO）。
"""

from __future__ import annotations

import copy
import sqlite3
from typing import Any

_LAYER: dict[str, Any] = {
    "version": 1,
    "dialect": "mysql",
    "data_boundaries": {"sales": "2026-03", "plan": "2026-12"},
    "models": [
        {
            "id": "sales",
            "label": "销售事实",
            "table": "sales",
            "time": {"expr": "{t}.year_month", "grain": "month"},
            "joins": [
                {
                    "id": "product",
                    "table": "product",
                    "on": "{product}.product_code = {t}.product_code",
                }
            ],
            "measures": [
                {"id": "amount", "agg": "sum", "expr": "{t}.amount"},
                {"id": "amount_ly", "agg": "sum", "expr": "{t}.ly_amount"},
                {
                    "id": "vbp_amount",
                    "agg": "sum",
                    "expr": "{t}.amount",
                    "filter": "{t}.vbp_flag = 'VBP'",
                },
                {
                    "id": "hospitals",
                    "agg": "count_distinct",
                    "expr": "{t}.customer_code",
                    "filter": "{t}.amount > 0",
                },
            ],
        },
        {
            "id": "plan",
            "label": "计划",
            "table": "plan",
            "time": {"expr": "{t}.year_month", "grain": "month"},
            "measures": [{"id": "bp", "agg": "sum", "expr": "{t}.bp_amount"}],
        },
    ],
    "dimensions": [
        {
            "id": "bu",
            "label": "BU",
            "aliases": ["事业部"],
            "values": [
                {"value": "BIO", "label": "Bio", "aliases": ["生物外科"]},
                {"value": "WCH", "label": "缝线", "aliases": ["伤口闭合"]},
            ],
            "bindings": {
                "sales": {"expr": "{t}.lv2_code", "value_map": {"BIO": "EN", "WCH": "EU"}},
                "plan": {"expr": "{t}.product_bu"},
            },
        },
        {
            "id": "product_line",
            "label": "产品线",
            "aliases": ["品牌"],
            "bindings": {"sales": {"expr": "{product}.line"}},
        },
        {
            "id": "hospital",
            "label": "医院",
            "bindings": {"sales": {"expr": "{t}.customer_code"}},
        },
    ],
    "metrics": [
        {
            "id": "act",
            "type": "simple",
            "label": "实际销售额",
            "aliases": ["销售额", "业绩"],
            "unit": "amount",
            "model": "sales",
            "measure": "amount",
        },
        {
            "id": "act_ly",
            "type": "simple",
            "label": "去年同期销售额",
            "hidden": True,
            "unit": "amount",
            "model": "sales",
            "measure": "amount_ly",
        },
        {
            "id": "vbp_act",
            "type": "simple",
            "label": "VBP 销售额",
            "unit": "amount",
            "model": "sales",
            "measure": "vbp_amount",
        },
        {
            "id": "hospital_count",
            "type": "simple",
            "label": "医院家数",
            "unit": "count",
            "model": "sales",
            "measure": "hospitals",
        },
        {
            "id": "bp",
            "type": "simple",
            "label": "计划销售额",
            "aliases": ["BP", "目标"],
            "unit": "amount",
            "model": "plan",
            "measure": "bp",
        },
        {
            "id": "bp_full_year",
            "type": "simple",
            "label": "全年计划",
            "hidden": True,
            "unit": "amount",
            "model": "plan",
            "measure": "bp",
            "time_scope": "full_year",
        },
        {
            "id": "achi",
            "type": "derived",
            "label": "达成率",
            "aliases": ["完成率"],
            "unit": "ratio",
            "expr": "{act} / NULLIF({bp}, 0)",
        },
        {
            "id": "annual_achi",
            "type": "derived",
            "label": "全年达成率",
            "unit": "ratio",
            "expr": "{act} / NULLIF({bp_full_year}, 0)",
        },
        {
            "id": "gap",
            "type": "derived",
            "label": "Gap",
            "unit": "amount",
            "expr": "{act} - {bp}",
        },
        {
            "id": "yoy",
            "type": "derived",
            "label": "同比",
            "unit": "ratio",
            "expr": "({act} - {act_ly}) / NULLIF({act_ly}, 0)",
        },
        {
            "id": "price_change",
            "type": "template",
            "label": "价格变化",
            "unit": "ratio",
            "model": "sales",
            "dimensions": ["bu"],
            "sql": (
                "SELECT {{dims_outer}}SUM(CASE WHEN qty <= 0 OR ly_qty <= 0 THEN 0 "
                "ELSE (amt / qty - ly_amt / ly_qty) * ly_qty END) / NULLIF(SUM(ly_amt), 0) "
                "AS price_change FROM ("
                "SELECT {{dims_select}}{{t}}.product_code, SUM({{t}}.amount) AS amt, "
                "SUM({{t}}.qty) AS qty, SUM({{t}}.ly_amount) AS ly_amt, "
                "SUM({{t}}.ly_qty) AS ly_qty FROM sales {{t}} {{joins}} "
                "WHERE {{t}}.year_month BETWEEN {{time_start}} AND {{time_end}} {{filters}} "
                "GROUP BY {{dims_group}}{{t}}.product_code) sku {{group_by_outer}}"
            ),
        },
        {
            "id": "vol_growth",
            "type": "derived",
            "label": "量增长率",
            "unit": "ratio",
            "expr": "{yoy} - {price_change}",
        },
    ],
}


def layer_raw() -> dict[str, Any]:
    return copy.deepcopy(_LAYER)


def sqlite_db() -> sqlite3.Connection:
    conn = sqlite3.connect(":memory:", check_same_thread=False)
    conn.executescript(
        """
        CREATE TABLE product (product_code TEXT, line TEXT);
        INSERT INTO product VALUES ('P1', 'SNOW'), ('P2', 'SNOW'), ('P3', 'VICRYL');
        CREATE TABLE sales (
          year_month TEXT, product_code TEXT, customer_code TEXT, lv2_code TEXT,
          vbp_flag TEXT, amount REAL, ly_amount REAL, qty REAL, ly_qty REAL
        );
        INSERT INTO sales VALUES
          ('2026-01', 'P1', 'H1', 'EN', 'VBP',     100, 80, 10, 10),
          ('2026-02', 'P1', 'H2', 'EN', 'Non-VBP', 200, 100, 20, 10),
          ('2026-02', 'P2', 'H1', 'EN', 'VBP',      50, 50,  5,  5),
          ('2026-03', 'P3', 'H3', 'EU', 'Non-VBP', 300, 200, 30, 25),
          ('2026-03', 'P3', 'H4', 'EU', 'Non-VBP',   0, 10,  0,  1),
          ('2025-12', 'P1', 'H1', 'EN', 'VBP',     999, 1,  1,  1);
        CREATE TABLE plan (year_month TEXT, product_bu TEXT, bp_amount REAL);
        INSERT INTO plan VALUES
          ('2026-01', 'BIO', 100), ('2026-02', 'BIO', 200), ('2026-03', 'BIO', 100),
          ('2026-01', 'WCH', 100), ('2026-02', 'WCH', 100), ('2026-03', 'WCH', 200),
          ('2026-04', 'WCH', 500), ('2026-12', 'BIO', 1000),
          ('2026-03', 'Robotics', 50);
        """
    )
    return conn
