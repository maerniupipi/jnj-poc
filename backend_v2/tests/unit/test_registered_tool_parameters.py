from __future__ import annotations

from xiaoying_quick.modules.registered_tools import parameter_schema


def test_parameter_schema_supports_nested_objects_and_lists() -> None:
    schema = parameter_schema(
        [
            {
                "name": "features",
                "type": "OBJECT",
                "required": True,
                "description": "特性",
                "children": [
                    {"name": "region", "type": "STRING", "required": True, "children": []}
                ],
            },
            {
                "name": "items",
                "type": "LIST<Object>",
                "children": [
                    {"name": "amount", "type": "NUMBER", "children": []}
                ],
            },
        ]
    )
    assert schema["required"] == ["features"]
    assert schema["properties"]["features"]["properties"]["region"]["type"] == "string"
    assert schema["properties"]["items"]["items"]["properties"]["amount"]["type"] == "number"
