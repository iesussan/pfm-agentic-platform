"""Workflows router — list + invoke con SSE streaming.

Endpoints expuestos:
  - GET  /workflows           → introspección (lista nombres registrados)
  - POST /workflows/{name}    → invoca el workflow y retorna SSE stream

El cuerpo del POST es JSON arbitrario; cada workflow factory decide cómo
interpretarlo. El runtime envuelve los eventos del workflow en SSE
(`data: <json>\\n\\n`) con headers anti-buffer para que proxies/CDN no
acumulen frames.

Background tasks (persistencia post-stream) se mantienen vivos via
`_background_tasks` set + done_callback para evitar GC.

**T3.1/T3.2 (AC5/AC6/AC8, D4)**: el envelope SSE de error se genera vía
`_classify_for_envelope(exc, correlation_id)` (puro), garantizando:
  - `BusinessRuleError` → `error_code="business.*"` + `message=str(exc)`
    (mensaje user-facing controlado por el workflow).
  - `TransientError` (incluye `Foundry*`) → `error_code="transient.*"` +
    `retry=true` + `message=str(exc)`.
  - `AuthProviderError` → `message="Authentication provider unavailable."`
    (NO str(exc): provider messages pueden contener tenant_id, URLs, etc.).
  - `InvalidCredentialsError` → `message="Invalid credentials."` (NO str(exc)).
  - Cualquier otra excepción (incluye `ProgrammerError`, `DataCorruptionError`,
    bugs como `ZeroDivisionError`) → `error_code="internal"` + reference al
    correlation_id, SIN str(exc) ni type(exc).__name__ en el envelope.
  - El log `workflow.stream_error_internal` (critical, con `exc_info=True`)
    es el lugar canónico para inspeccionar el bug real; el cliente solo ve
    el envelope sanitizado.
"""

from __future__ import annotations

import asyncio
import json
from collections.abc import AsyncGenerator
from typing import Any, Callable

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import StreamingResponse

from framework.api.dependencies import CurrentUserDep
from framework.api.middleware.request_id import validate_correlation_id
from framework.errors import (
    AuthProviderError,
    BusinessRuleError,
    InvalidCredentialsError,
    TransientError,
)
from framework.utils.logging import get_logger

logger = get_logger(component="api.workflows_router")

router = APIRouter(
    prefix="/workflows",
    tags=["workflows"],
)


# Strong refs a fire-and-forget tasks (evitar GC mientras corren)
_background_tasks: set[asyncio.Task] = set()  # type: ignore[type-arg]


# ---------------------------------------------------------------------------
# SSE envelope classifier (spec §5.6, AC5/AC6/AC8, D4)
# ---------------------------------------------------------------------------


def _classify_for_envelope(exc: Exception, correlation_id: str) -> dict[str, Any]:
    """Mapea ``exc`` a un envelope SSE canónico sin filtrar datos sensibles.

    Shape: ``{"type": "error", "content": {"error_code", "message", "retry",
    "correlation_id"}}``. Función PURA: no I/O, no log.

    El log critical para casos no clasificados se hace en el caller, NO acá
    (separa concerns: este classifier solo construye el payload del cliente).
    """
    if isinstance(exc, BusinessRuleError):
        return {
            "type": "error",
            "content": {
                "error_code": getattr(
                    exc, "error_code", f"business.{type(exc).__name__}"
                ),
                "message": str(exc),
                "retry": False,
                "correlation_id": correlation_id,
            },
        }
    if isinstance(exc, AuthProviderError):
        # AuthProviderError ES TransientError pero su message no debe filtrarse
        # (provider messages contienen tenant_id, jwks_uri, tokens).
        return {
            "type": "error",
            "content": {
                "error_code": getattr(
                    exc, "error_code", f"auth.{type(exc).__name__}"
                ),
                "message": "Authentication provider unavailable.",
                "retry": True,
                "correlation_id": correlation_id,
            },
        }
    if isinstance(exc, TransientError):
        return {
            "type": "error",
            "content": {
                "error_code": getattr(
                    exc, "error_code", f"transient.{type(exc).__name__}"
                ),
                "message": str(exc),
                "retry": True,
                "correlation_id": correlation_id,
            },
        }
    if isinstance(exc, InvalidCredentialsError):
        return {
            "type": "error",
            "content": {
                "error_code": getattr(
                    exc, "error_code", f"auth.{type(exc).__name__}"
                ),
                "message": "Invalid credentials.",
                "retry": False,
                "correlation_id": correlation_id,
            },
        }
    # Caso `internal`: incluye ProgrammerError, DataCorruptionError, AppError raíz,
    # y cualquier bug (RuntimeError, ZeroDivisionError, etc.). El cliente NO debe
    # ver str(exc) ni type(exc).__name__ — el log critical en el caller preserva
    # toda la info diagnóstica.
    return {
        "type": "error",
        "content": {
            "error_code": "internal",
            "message": f"Internal error. Reference: {correlation_id}",
            "retry": False,
            "correlation_id": correlation_id,
        },
    }


@router.get("")
async def list_workflows(request: Request) -> dict[str, list[str]]:
    """Lista los nombres de workflows registrados via `[workflows.factories]`."""
    workflows: dict[str, Callable[..., Any]] = getattr(request.app.state, "workflows", {}) or {}
    return {"workflows": list(workflows.keys())}


@router.post("/{name}")
async def invoke_workflow(
    name: str,
    request: Request,
    current_user: CurrentUserDep,
) -> StreamingResponse:
    """Invoca el workflow `name` y retorna sus eventos como SSE."""
    workflows: dict[str, Callable[..., Any]] = getattr(request.app.state, "workflows", {}) or {}
    factory = workflows.get(name)
    if factory is None:
        raise HTTPException(
            status_code=404,
            detail=f"Workflow '{name}' not registered. Available: {list(workflows.keys())}",
        )

    # Llamamos al factory — puede retornar un async iterator directamente
    # (caso echo) o un objeto con .stream() / .run_streaming() (caso MAF Workflow).
    result = factory(request=request, current_user=current_user)

    # correlation_id viene del RequestIdMiddleware (AC9). Fallback defensivo
    # genera uno nuevo si el middleware no estuviera montado (no debería ocurrir
    # en producción; preserva robustez para tests aislados).
    correlation_id: str = (
        getattr(request.state, "correlation_id", None)
        or validate_correlation_id(None)
    )

    async def event_stream() -> AsyncGenerator[str, None]:
        try:
            iterable = _to_async_iter(result)
            async for event in iterable:
                yield f"data: {json.dumps(event)}\n\n"
        except Exception as exc:  # noqa: BLE001 - boundary: SSE stream catch-all classified via _classify_for_envelope (anti-leak per AC5/AC6/AC8; unclassified path logged critical with exc_info=True below)
            envelope = _classify_for_envelope(exc, correlation_id)
            error_code = envelope["content"]["error_code"]
            error_type = type(exc).__name__
            if error_code == "internal":
                # Bug no clasificado: log critical con stacktrace para diagnóstico
                # operativo. El envelope al cliente NO contiene str(exc) ni type.
                # Cubre cualquier excepción no-AppError (RuntimeError, ZeroDivision,
                # TypeError de _to_async_iter, etc.) y AppError genéricas
                # (ProgrammerError, DataCorruptionError, AppError base).
                logger.critical(
                    "workflow: stream error not classified",
                    event_code="workflow.stream_error_internal",
                    workflow=name,
                    correlation_id=correlation_id,
                    error_type=error_type,
                    exc_info=True,
                )
            else:
                # Error clasificado (Business/Transient/Auth/InvalidCreds):
                # warning level — comportamiento esperable, no es bug. El
                # classifier sólo asigna error_code != "internal" cuando
                # `exc` es AppError subclass (invariante del classifier).
                logger.warning(
                    "workflow: stream error classified",
                    event_code="workflow.stream_error_classified",
                    workflow=name,
                    correlation_id=correlation_id,
                    error_type=error_type,
                    error_code=error_code,
                )
            yield f"data: {json.dumps(envelope)}\n\n"
            stream_end = {"type": "stream_end", "content": {}}
            yield f"data: {json.dumps(stream_end)}\n\n"

    return StreamingResponse(
        event_stream(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _to_async_iter(obj: Any):
    """Normaliza `obj` a async iterator.

    Acepta:
      - async generator (already iterable)
      - awaitable que retorna un async iterator (await first)
      - cualquier objeto con __aiter__
    """
    if hasattr(obj, "__aiter__"):
        return obj.__aiter__()
    raise TypeError(
        f"Workflow factory output is not async-iterable: got {type(obj).__name__}"
    )

