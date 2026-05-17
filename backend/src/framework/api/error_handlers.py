"""Handlers globales de errores HTTP — envelope canónico con `correlation_id`.

Convierte excepciones del backend en respuestas JSON con shape estable:

```json
{
  "error_code": "<componente>.<motivo>",
  "message": "<en, sin PII>",
  "correlation_id": "<X-Request-Id propagado>",
  "retry": <bool>
}
```

Mapping clase → HTTP status (`_STATUS_MAP`) se resuelve por MRO: cualquier
subclase de una clase mapeada hereda su status. Ejemplos:
- `FoundryRateLimitError` → `TransientError` → 503.
- `FoundryAuthError` → `ConfigError` → `ProgrammerError` → 500
  (la credencial rechazada es la app identity del backend, no del usuario).

Referencias:
- spec §5.6, §5.7, AC15
- ADR-004 §8bis (HTTP envelope)
"""

from __future__ import annotations

from typing import Any

from fastapi import FastAPI
from fastapi.exceptions import RequestValidationError
from starlette.exceptions import HTTPException
from starlette.requests import Request
from starlette.responses import JSONResponse

from framework.errors import (
    AppError,
    AuthProviderError,
    BusinessRuleError,
    DataCorruptionError,
    InvalidCredentialsError,
    ProgrammerError,
    TransientError,
)
from framework.utils.logging import get_logger

_logger = get_logger(component="api.error_handlers")

# Mapeo canónico clase → HTTP status. Se resuelve por MRO en `_status_for_exception`.
_STATUS_MAP: dict[type[AppError], int] = {
    BusinessRuleError: 422,
    InvalidCredentialsError: 401,
    AuthProviderError: 503,
    TransientError: 503,
    DataCorruptionError: 409,
    ProgrammerError: 500,
    AppError: 500,
}

# Clases cuyo `retry` por default es True (recuperables con retry del cliente).
_RETRYABLE_BASES: tuple[type[AppError], ...] = (TransientError,)


def _status_for_exception(exc: BaseException) -> int:
    """Resuelve el HTTP status para `exc` recorriendo su MRO contra `_STATUS_MAP`."""
    for cls in type(exc).__mro__:
        if cls in _STATUS_MAP:
            return _STATUS_MAP[cls]
    return 500


def _is_retryable(exc: AppError) -> bool:
    return isinstance(exc, _RETRYABLE_BASES)


def _correlation_id_from(request: Request) -> str | None:
    state_cid = getattr(request.state, "correlation_id", None)
    if state_cid:
        return str(state_cid)
    header_cid = request.headers.get("X-Request-Id")
    return header_cid


def _build_error_body(exc: AppError, correlation_id: str | None) -> dict[str, Any]:
    return {
        "error_code": exc.error_code,
        "message": exc.message,
        "correlation_id": correlation_id,
        "retry": _is_retryable(exc),
    }


async def _app_error_handler(request: Request, exc: Exception) -> JSONResponse:
    if not isinstance(exc, AppError):  # pragma: no cover - tipo siempre garantizado por FastAPI
        raise exc
    correlation_id = _correlation_id_from(request)
    status = _status_for_exception(exc)

    log = _logger.bind(
        event_code="http.app_error",
        error_code=exc.error_code,
        error_type=type(exc).__name__,
        http_status=status,
        correlation_id=correlation_id,
    )
    # BUG-2 fix: routing por tipo, no por status. TransientError/AuthProviderError
    # son failure modes esperados (timeout, JWKS down) → warning, no critical.
    # Solo ProgrammerError y DataCorruptionError ameritan critical+exc_info.
    if isinstance(exc, ProgrammerError):
        log.critical("http: programmer error returned 500", exc_info=True)
    elif isinstance(exc, DataCorruptionError):
        log.critical("http: data integrity violation", exc_info=True)
    elif isinstance(exc, TransientError):
        # incluye AuthProviderError, FoundryRateLimitError, FoundryUnavailableError
        log.warning("http: transient error returned 5xx")
    elif isinstance(exc, InvalidCredentialsError):
        log.info("http: credentials rejected")
    elif isinstance(exc, BusinessRuleError):
        log.info("http: business rule violation")
    else:
        # AppError base no clasificado: tratamos como bug.
        log.critical("http: unclassified AppError", exc_info=True)

    return JSONResponse(status_code=status, content=_build_error_body(exc, correlation_id))


async def _http_exception_handler(request: Request, exc: Exception) -> JSONResponse:
    if not isinstance(exc, HTTPException):  # pragma: no cover
        raise exc
    correlation_id = _correlation_id_from(request)
    detail = exc.detail
    body: dict[str, Any] = {
        "error_code": f"http.{exc.status_code}",
        "message": str(detail) if detail is not None else "",
        "correlation_id": correlation_id,
        "retry": exc.status_code >= 500,
    }
    _logger.info(
        "http: starlette HTTPException",
        event_code="http.exception",
        http_status=exc.status_code,
        correlation_id=correlation_id,
    )
    return JSONResponse(status_code=exc.status_code, content=body, headers=exc.headers or None)


async def _validation_error_handler(
    request: Request, exc: Exception
) -> JSONResponse:
    if not isinstance(exc, RequestValidationError):  # pragma: no cover
        raise exc
    correlation_id = _correlation_id_from(request)
    body: dict[str, Any] = {
        "error_code": "http.validation_error",
        "message": "request validation failed",
        "correlation_id": correlation_id,
        "retry": False,
        "errors": exc.errors(),
    }
    _logger.info(
        "http: request validation failed",
        event_code="http.validation_error",
        correlation_id=correlation_id,
        n_errors=len(exc.errors()),
    )
    return JSONResponse(status_code=422, content=body)


async def _unhandled_exception_handler(request: Request, exc: Exception) -> JSONResponse:
    correlation_id = _correlation_id_from(request)
    _logger.critical(
        "http: unhandled exception escaped to global handler",
        event_code="http.unhandled_exception",
        error_type=type(exc).__name__,
        correlation_id=correlation_id,
        exc_info=True,
    )
    body: dict[str, Any] = {
        "error_code": "programmer.bug",
        "message": "internal server error",
        "correlation_id": correlation_id,
        "retry": False,
    }
    return JSONResponse(status_code=500, content=body)


def register_error_handlers(app: FastAPI) -> None:
    """Registra handlers globales para `AppError`, `HTTPException`,
    `RequestValidationError` y `Exception` no clasificado.

    Llamar desde `create_app()` después de montar middleware.
    """
    app.add_exception_handler(AppError, _app_error_handler)
    app.add_exception_handler(HTTPException, _http_exception_handler)
    app.add_exception_handler(RequestValidationError, _validation_error_handler)
    app.add_exception_handler(Exception, _unhandled_exception_handler)


__all__ = [
    "register_error_handlers",
]
