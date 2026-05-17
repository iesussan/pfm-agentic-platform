"""Health-check endpoints siguiendo convenciones de Kubernetes probes.

- **liveness**  — "¿El proceso está vivo?". Siempre 200 si el event loop responde.
- **readiness** — "¿Esta instancia puede servir tráfico?". 200 solo cuando todos
  los componentes críticos están inicializados.
- **startup**   — "¿El boot completó exitosamente?". Reporte por componente.
"""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse

from framework.utils.logging import get_logger

logger = get_logger()

router = APIRouter(
    prefix="/health",
    tags=["health"],
)


def _component_status(app_state: Any) -> dict[str, dict[str, Any]]:
    """Construye un mapa por-componente desde ``app.state.health``."""
    health: dict[str, dict[str, Any]] = getattr(app_state, "health", {}) or {}
    if not health:
        return {"app": {"ok": False, "detail": "lifespan has not completed"}}
    return health


@router.get("/liveness")
async def liveness() -> dict[str, str]:
    """Health probe simple — siempre 200 si el event loop dispatcha la request."""
    return {"status": "alive"}


@router.get("/readiness")
async def readiness(request: Request) -> JSONResponse:
    """Indica si la instancia puede servir tráfico real.

    Retorna 503 si algún provider crítico no está OK.
    En `framework-base@0.1.0` los providers críticos son: ``providers``,
    ``foundry``, ``blob``. Sin ellos no se pueden ejecutar workflows ni
    persistir checkpoints.
    """
    components = _component_status(request.app.state)

    # Critical providers — sin estos no podemos servir.
    # "migration" añadido en T2.6 (AC10): un schema drift o falla de
    # auto-migrate debe dejar readiness en 503 para evitar tráfico contra
    # una DB inconsistente.
    critical = ["providers", "foundry", "blob", "migration"]
    missing = [c for c in critical if not components.get(c, {}).get("ok", False)]

    if missing:
        return JSONResponse(
            status_code=503,
            content={
                "status": "not_ready",
                "missing_critical": missing,
                "components": components,
            },
        )

    return JSONResponse(
        status_code=200,
        content={"status": "ready", "components": components},
    )


@router.get("/startup")
async def startup(request: Request) -> JSONResponse:
    """Reporte detallado por componente — útil para dashboards y CI smoke tests."""
    components = _component_status(request.app.state)
    all_ok = all(c.get("ok", False) for c in components.values())
    return JSONResponse(
        status_code=200 if all_ok else 503,
        content={
            "status": "healthy" if all_ok else "degraded",
            "components": components,
        },
    )
