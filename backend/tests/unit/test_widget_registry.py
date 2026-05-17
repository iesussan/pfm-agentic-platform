"""Tests del WidgetRegistry."""

import json
from pathlib import Path

from framework.widget_registry import WidgetRegistry


def test_empty_registry_resolves_none():
    reg = WidgetRegistry()
    assert reg.resolve("function_result", "any_tool") is None


def test_resolve_existing_mapping(tmp_path: Path):
    cfg = tmp_path / "result_widgets.json"
    cfg.write_text(
        json.dumps(
            {
                "function_result": {
                    "extract_transactions": "transactions-list-widget",
                    "categorize": "categorias-donut-widget",
                }
            }
        )
    )
    reg = WidgetRegistry.from_file(cfg)
    assert reg.resolve("function_result", "extract_transactions") == "transactions-list-widget"
    assert reg.resolve("function_result", "categorize") == "categorias-donut-widget"
    assert reg.resolve("function_result", "unknown_tool") is None


def test_from_file_missing_returns_empty():
    reg = WidgetRegistry.from_file("/tmp/definitely-does-not-exist.json")
    assert reg.resolve("function_result", "any") is None


def test_keys_lists_registered(tmp_path: Path):
    cfg = tmp_path / "result_widgets.json"
    cfg.write_text(json.dumps({"function_result": {"a": "w1", "b": "w2"}}))
    reg = WidgetRegistry.from_file(cfg)
    assert sorted(reg.keys()) == ["a", "b"]


def test_resolve_with_none_tool_returns_none():
    reg = WidgetRegistry({"function_result": {"x": "y"}})
    assert reg.resolve("function_result", None) is None
