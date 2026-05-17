"""WidgetRegistry — mapping JSON tool_result → componente UI.

Lee un JSON externo con la estructura::

    {
      "function_result": {
        "<tool_name>": "<widget_name>"
      }
    }

El registry se carga UNA VEZ al startup y se consulta durante simplificación
de eventos SSE y al retornar mensajes históricos.
"""

from __future__ import annotations

import json
from pathlib import Path

from framework.utils.logging import get_logger

logger = get_logger()


class WidgetRegistry:
    """Lookup inmutable de asignaciones tool_result → widget."""

    def __init__(self, mapping: dict[str, dict[str, str]] | None = None) -> None:
        self._mapping: dict[str, dict[str, str]] = mapping or {
            "function_result": {},
        }

    @classmethod
    def from_file(cls, path: str | Path) -> WidgetRegistry:
        """Carga mapping desde JSON. Retorna registry vacío si el archivo no existe."""
        p = Path(path)
        if not p.is_file():
            logger.warning("widget config file not found, using empty registry", path=str(p))
            return cls()
        with p.open(encoding="utf-8") as f:
            data = json.load(f)
        logger.info(
            "widget registry loaded",
            path=str(p),
            entries=sum(len(v) for v in data.values()),
        )
        return cls(data)

    def resolve(self, content_type: str, tool_name: str | None) -> str | None:
        """Retorna el nombre del widget para un (content_type, tool_name), o None."""
        if tool_name is None:
            return None
        return self._mapping.get(content_type, {}).get(tool_name)

    def keys(self, content_type: str = "function_result") -> list[str]:
        return list(self._mapping.get(content_type, {}).keys())
