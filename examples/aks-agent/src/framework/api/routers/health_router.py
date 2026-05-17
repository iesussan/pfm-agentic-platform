"""Health-check endpoints following Kubernetes probe conventions.

- **liveness**  — "Is the process alive?"  Always 200 if the event loop
  can dispatch the request.  Kubernetes restarts the pod when this fails.
- **readiness** — "Can this instance serve traffic?"  Returns 200 only
  when every *critical* component (storage providers) is initialised.
  Kubernetes removes the pod from the Service load-balancer when this fails.
- **startup**   — "Did boot complete successfully?"  Returns per-component
  detail.  Useful for dashboards, CI smoke tests, and the Kubernetes
  ``startupProbe``.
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
    """Build a per-component health map from ``app.state.health``."""
    health: dict[str, dict[str, Any]] = getattr(app_state, "health", {})
    if not health:
        return {"app": {"ok": False, "detail": "lifespan has not completed"}}
    return health


# -----------------------------------------------------------------------
# GET /health/liveness — process responsiveness; no dependency check
# -----------------------------------------------------------------------
@router.get("/liveness")
async def liveness() -> dict[str, str]:
    return {"status": "alive"}


# -----------------------------------------------------------------------
# GET /health/readiness — can we serve traffic?
# -----------------------------------------------------------------------
@router.get("/readiness")
async def readiness(request: Request) -> JSONResponse:
    components = _component_status(request.app.state)
    # Storage providers are the hard gate — the service cannot operate without them.
    providers_ok = components.get("providers", {}).get("ok", False)
    if not providers_ok:
        return JSONResponse(
            status_code=503,
            content={"status": "not_ready", "components": components},
        )
    return JSONResponse(
        status_code=200,
        content={"status": "ready", "components": components},
    )


# -----------------------------------------------------------------------
# GET /health/startup — detailed component report
# -----------------------------------------------------------------------
@router.get("/startup")
async def startup(request: Request) -> JSONResponse:
    components = _component_status(request.app.state)
    all_ok = all(c.get("ok", False) for c in components.values())
    return JSONResponse(
        status_code=200 if all_ok else 503,
        content={"status": "healthy" if all_ok else "degraded", "components": components},
    )
