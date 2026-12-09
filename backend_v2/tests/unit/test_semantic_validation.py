from __future__ import annotations

from semantic_fixtures import layer_raw, sqlite_db

from xiaoying_quick.modules.semantic import (
    lab_formulas,
    lab_glossary,
    parse_layer,
    prompt_catalog,
    validate_content,
)


def test_fixture_compiles_for_every_metric_and_dimension() -> None:
    _, report = validate_content(layer_raw(), dialect="sqlite")
    assert report.ok, report.as_dict()
    assert report.checked > len(layer_raw()["metrics"])
    assert report.probed is False and "只做了编译检查" in report.probe_note


def test_probe_against_sqlite() -> None:
    db = sqlite_db()
    _, report = validate_content(layer_raw(), probe=lambda sql: db.execute(sql).fetchall(), dialect="sqlite")
    assert report.ok, report.as_dict()
    assert report.probed is True


def test_probe_reports_missing_column() -> None:
    raw = layer_raw()
    raw["models"][0]["measures"][0]["expr"] = "{t}.no_such_column"
    db = sqlite_db()
    _, report = validate_content(raw, probe=lambda sql: db.execute(sql).fetchall(), dialect="sqlite")
    assert not report.ok
    assert {i.metric for i in report.issues} >= {"act", "achi"}
    assert any("no_such_column" in i.message for i in report.issues)


def test_structure_errors_short_circuit() -> None:
    raw = layer_raw()
    raw["metrics"].append({"id": "bad", "type": "derived", "expr": "{nope}"})
    layer, report = validate_content(raw)
    assert layer is None and not report.ok
    assert report.checked == 0


def test_template_unknown_placeholder() -> None:
    raw = layer_raw()
    raw["metrics"].append(
        {"id": "tpl", "type": "template", "model": "sales", "sql": "SELECT {{nope}} AS tpl"}
    )
    _, report = validate_content(raw, dialect="sqlite")
    assert any(i.metric == "tpl" and "nope" in i.message for i in report.issues)


def test_prompt_catalog() -> None:
    layer, _ = parse_layer(layer_raw())
    text = prompt_catalog(layer, version=3)
    assert "v3" in text
    assert "achi｜达成率｜完成率｜比率（小数）｜月份、年份、BU｜" in text
    assert "act_ly" not in text
    assert "BIO(Bio/生物外科)" in text
    assert len(text) < 4000


def test_lab_glossary_and_formulas() -> None:
    layer, _ = parse_layer(layer_raw())
    glossary = lab_glossary(layer)
    assert glossary["完成率"] == "达成率"
    assert glossary["生物外科"] == "BU=BIO"
    formulas = lab_formulas(layer, "今年 BIO 的达成率")
    assert formulas.startswith("达成率：实际销售额 / NULLIF(计划销售额, 0)")
    assert "SUM(amount)，表 sales" in lab_formulas(layer, "无关问题")
