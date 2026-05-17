"""WorkflowProvider — carga workflow factories dinámicamente desde Settings.

Análogo al `AgentProvider` de aks-agent: lee `settings.workflows.factories`
(dict de `nombre → "module:func"`), valida cada factory en startup
(fail-fast), y monta `app.state.workflows` como dict de callables listos
para invocar.
"""

from __future__ import annotations

from typing import Any, Callable

from framework.config import get_settings
from framework.core.bootstrap.base import BaseProvider, HealthResult
from framework.loader import LoadError, load_callable, validate_factory_signature
from framework.utils.logging import get_logger

logger = get_logger()


class WorkflowProvider(BaseProvider):
    name = "workflow"

    def __init__(self) -> None:
        self._factories: dict[str, Callable[..., Any]] = {}

    async def startup(self) -> HealthResult:
        settings = get_settings()
        factories_map = settings.workflows.factories

        if not factories_map:
            logger.warning(
                "workflow: no factories configured — `[workflows.factories]` empty in TOML"
            )
            return HealthResult(
                ok=True,
                detail="no workflows configured",
                extra={"count": 0, "names": []},
            )

        loaded: dict[str, Callable[..., Any]] = {}
        errors: list[str] = []
        for name, dotted in factories_map.items():
            try:
                fn = load_callable(dotted)
                validate_factory_signature(fn, min_params=2)
                loaded[name] = fn
                logger.info(
                    "workflow: factory loaded",
                    workflow=name,
                    factory=dotted,
                )
            except LoadError as exc:
                # GAP-RR: extra.errors se expone vía `**result.extra` en JSON
                # público de /health/*. Cada entry debe ser "<name>: <ErrorType>",
                # nunca "<name>: <str(exc)>" (puede contener paths internos).
                error_type = type(exc).__name__
                errors.append(f"{name}: {error_type}")
                logger.error(
                    "workflow: failed to load factory",
                    workflow=name,
                    factory=dotted,
                    error_type=error_type,
                    exc_info=True,
                )

        if errors:
            return HealthResult(
                ok=False,
                detail=f"failed to load {len(errors)} factory(ies)",
                extra={"errors": errors, "loaded": list(loaded.keys())},
            )

        self._factories = loaded
        return HealthResult(
            ok=True,
            detail=f"loaded {len(loaded)} workflow factory(ies)",
            extra={"count": len(loaded), "names": list(loaded.keys())},
        )

    async def shutdown(self) -> None:
        self._factories = {}

    def mount(self, state: Any) -> None:
        state.workflows = self._factories
