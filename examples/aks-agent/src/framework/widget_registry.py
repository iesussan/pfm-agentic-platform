"""Result-widget registry — maps tool results to UI widget names.

Loads an external JSON file with the structure::

    {
      "function_result": {
        "<function_name>": "<widget_name>"
      },
      "mcp_server_tool_result": {
        "<tool_name>": "<widget_name>"
      }
    }

The registry is loaded once at startup and queried during SSE
simplification and when returning historical messages.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from framework.utils.logging import get_logger

logger = get_logger()


class WidgetRegistry:
    """Immutable lookup for result_widget assignments."""

    def __init__(self, mapping: dict[str, dict[str, str]] | None = None) -> None:
        self._mapping: dict[str, dict[str, str]] = mapping or {
            "function_result": {},
            "mcp_server_tool_result": {},
        }

    # ------------------------------------------------------------------
    # Factory
    # ------------------------------------------------------------------

    @classmethod
    def from_file(cls, path: str | Path) -> WidgetRegistry:
        """Load a widget mapping from a JSON file.

        Returns an empty registry if the file does not exist.
        """
        p = Path(path)
        if not p.is_file():
            logger.warning("widget config file not found, using empty registry", path=str(p))
            return cls()
        with p.open(encoding="utf-8") as f:
            data = json.load(f)
        logger.info("widget registry loaded", path=str(p), entries=sum(len(v) for v in data.values()))
        return cls(data)

    # ------------------------------------------------------------------
    # Lookup
    # ------------------------------------------------------------------

    def resolve(self, content_type: str, tool_name: str | None) -> str | None:
        """Return the widget name for a given content type + tool name, or ``None``."""
        if tool_name is None:
            return None
        return self._mapping.get(content_type, {}).get(tool_name)
