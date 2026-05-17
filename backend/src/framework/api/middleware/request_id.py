"""Request-id middleware + helper puro `validate_correlation_id`.

Responsabilidades:
- Aceptar header `X-Request-Id` del cliente si es válido; generar uno nuevo si no.
- Bindear `correlation_id` a `structlog.contextvars` por request.
- Propagar el ID en el header de response para que el cliente lo capture.
- Limpiar context vars al final del request.

Referencias:
- spec §5.3 (AC9, D1 correlation_id)
- ADR-004 §3 (correlation flow)
"""

from __future__ import annotations

import re
import uuid

import structlog
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.requests import Request
from starlette.responses import Response
from starlette.types import ASGIApp

# Caracteres permitidos en correlation IDs externos: alfanumérico + '-' + '_'.
_SAFE_RE = re.compile(r"^[A-Za-z0-9_-]{1,128}$")

REQUEST_ID_HEADER = "X-Request-Id"
_CONTEXT_KEY = "correlation_id"


def validate_correlation_id(value: str | None) -> str:
    """Devuelve un correlation_id seguro para uso interno y como header.

    - Si `value` matchea `[A-Za-z0-9_-]{1,128}`, lo devuelve tal cual
      (permite tracing externo con formato propio del cliente).
    - Cualquier otro caso (None, vacío, whitespace, demasiado largo,
      caracteres no permitidos) → genera un nuevo `uuid4`.

    Es PURA: no muta estado, no hace I/O.
    """
    if value is None:
        return str(uuid.uuid4())
    stripped = value.strip()
    if not stripped:
        return str(uuid.uuid4())
    if _SAFE_RE.match(stripped):
        return stripped
    return str(uuid.uuid4())


class RequestIdMiddleware(BaseHTTPMiddleware):
    """Middleware que asegura un `correlation_id` por request.

    Flow:
    1. Lee `X-Request-Id` del request.
    2. Valida/genera vía `validate_correlation_id`.
    3. Bindea a `structlog.contextvars` para que todos los logs del request
       lo incluyan.
    4. Propaga el ID en `X-Request-Id` del response.
    5. Limpia context vars al terminar (evita leak entre requests del mismo
       worker).
    """

    def __init__(self, app: ASGIApp) -> None:
        super().__init__(app)

    async def dispatch(self, request: Request, call_next):  # type: ignore[no-untyped-def]
        incoming = request.headers.get(REQUEST_ID_HEADER)
        correlation_id = validate_correlation_id(incoming)
        structlog.contextvars.bind_contextvars(**{_CONTEXT_KEY: correlation_id})
        # Exponer en request.state para handlers/routes que lo necesiten.
        request.state.correlation_id = correlation_id
        try:
            response: Response = await call_next(request)
        finally:
            structlog.contextvars.unbind_contextvars(_CONTEXT_KEY)
        response.headers[REQUEST_ID_HEADER] = correlation_id
        return response


__all__ = [
    "REQUEST_ID_HEADER",
    "RequestIdMiddleware",
    "validate_correlation_id",
]
