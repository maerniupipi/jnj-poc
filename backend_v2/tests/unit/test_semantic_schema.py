from __future__ import annotations

from semantic_fixtures import layer_raw

from xiaoying_quick.modules.semantic.schema import parse_layer


def _errors(raw) -> list[str]:
    layer, errors = parse_layer(raw)
    assert (layer is None) == bool(errors)
    return errors


def test_fixture_layer_parses() -> None:
    layer, errors = parse_layer(layer_raw())
    assert errors == []
    assert layer is not None
    assert layer.metric("achi").references() == ("act", "bp")
    assert [m.id for m in layer.leaf_metrics("vol_growth")] == ["act", "act_ly", "price_change"]
    assert layer.dimension("bu").bindings["sales"].value_map == {"BIO": "EN", "WCH": "EU"}


def test_duplicate_metric_id() -> None:
    raw = layer_raw()
    raw["metrics"].append(dict(raw["metrics"][0]))
    assert any("指标 id「act」重复" in e for e in _errors(raw))


def test_derived_unknown_reference() -> None:
    raw = layer_raw()
    raw["metrics"].append({"id": "bad", "type": "derived", "expr": "{nope} / 2"})
    assert any("不存在的指标 nope" in e for e in _errors(raw))


def test_derived_cycle() -> None:
    raw = layer_raw()
    raw["metrics"] += [
        {"id": "a1", "type": "derived", "expr": "{b1} + 1"},
        {"id": "b1", "type": "derived", "expr": "{a1} + 1"},
    ]
    assert any("循环引用" in e for e in _errors(raw))


def test_binding_to_unknown_model() -> None:
    raw = layer_raw()
    raw["dimensions"][0]["bindings"]["ghost"] = {"expr": "{t}.x"}
    assert any("不存在的模型 ghost" in e for e in _errors(raw))


def test_bad_aggregation() -> None:
    raw = layer_raw()
    raw["models"][0]["measures"][0]["agg"] = "median"
    assert any("agg「median」不支持" in e for e in _errors(raw))


def test_template_requires_sql() -> None:
    raw = layer_raw()
    raw["metrics"].append({"id": "tpl", "type": "template", "model": "sales"})
    assert any("模板指标 tpl" in e for e in _errors(raw))


def test_simple_unknown_measure() -> None:
    raw = layer_raw()
    raw["metrics"].append({"id": "x1", "type": "simple", "model": "sales", "measure": "nope"})
    assert any("不存在的度量 sales.nope" in e for e in _errors(raw))


def test_invalid_id_and_builtin_dimension_clash() -> None:
    raw = layer_raw()
    raw["dimensions"].append({"id": "month", "label": "月"})
    raw["metrics"].append({"id": "Bad-Id", "type": "simple", "model": "sales", "measure": "amount"})
    errors = _errors(raw)
    assert any("内置时间维度" in e for e in errors)
    assert any("Bad-Id" in e for e in errors)


def test_not_an_object() -> None:
    assert _errors([1, 2]) == ["语义层必须是 JSON 对象"]
