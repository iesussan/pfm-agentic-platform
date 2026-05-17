"""Taxonomía canónica de errores del backend miluca.

Toda excepción de dominio derivada de `AppError` se traduce a un envelope
HTTP/SSE canónico por los handlers globales (`framework/api/error_handlers.py`).
Excepciones que no derivan de `AppError` se consideran `ProgrammerError`
implícito: el handler global las envuelve como tal y emite log critical.

Referencias:
- `docs/adrs/ADR-004-observability-and-error-handling.md` §1 (taxonomía)
- `FEATURES/observability-and-error-handling/spec.md` §5.1 (D1)
"""

from __future__ import annotations


class AppError(Exception):
    """Raíz de la jerarquía de errores de dominio.

    Atributos:
        message: mensaje técnico/legible para logs (en inglés, sin PII).
        error_code: identificador canónico ``<componente>.<motivo>`` para
            agrupar y mapear en clientes (ej. ``"auth.invalid_credentials"``).
    """

    error_code: str = "miluca.unknown"

    def __init__(self, message: str, *, error_code: str | None = None) -> None:
        super().__init__(message)
        self.message = message
        if error_code is not None:
            self.error_code = error_code

    def __str__(self) -> str:  # pragma: no cover - trivial
        return self.message


class BusinessRuleError(AppError):
    """Violación de regla de negocio determinística. HTTP 422.

    El cliente envió input válido sintácticamente pero el dominio rechaza la
    operación (ej. archivo no es un BCP Visa, monto excede límite).
    """

    error_code = "business.rule_violation"


class TransientError(AppError):
    """Falla temporal recuperable con retry. HTTP 503.

    Causas típicas: timeout, rate limit, dependencia caída momentáneamente.
    """

    error_code = "transient.unavailable"


class AuthProviderError(TransientError):
    """Falla del proveedor de identidad o JWKS. HTTP 503.

    Distinguible de `InvalidCredentialsError` (401): aquí el proveedor está
    caído o respondiendo error de infraestructura, no hay rechazo de credencial.
    Subclase de `TransientError` porque el retry es válido.
    """

    error_code = "auth.provider_unavailable"


class InvalidCredentialsError(AppError):
    """Credenciales rechazadas por el proveedor o tenant. HTTP 401.

    El proveedor está sano pero rechazó el token (firma inválida, expirado,
    audience/issuer no autorizado, email no verificado).
    """

    error_code = "auth.invalid_credentials"


class DataCorruptionError(AppError):
    """Estado de datos viola invariantes esperados. HTTP 409.

    Ejemplo: upsert que debía retornar fila no retorna ninguna; columna
    requerida nula tras escritura.
    """

    error_code = "data.corruption"


class ProgrammerError(AppError):
    """Bug del código del backend. HTTP 500.

    Se emite log critical con `exc_info=True`. El cliente recibe envelope
    canónico sin detalles internos.
    """

    error_code = "programmer.bug"


class ConfigError(ProgrammerError):
    """Configuración inválida o faltante. HTTP 500 si leaks.

    Usado durante startup para fail-fast (ej. `log_salt` vacío en prod).
    Hereda de `ProgrammerError` para que la jerarquía MRO mapee a 500 en
    caso improbable de que llegue al handler global desde un request.
    """

    error_code = "config.invalid"


__all__ = [
    "AuthProviderError",
    "BusinessRuleError",
    "ConfigError",
    "DataCorruptionError",
    "InvalidCredentialsError",
    "AppError",
    "ProgrammerError",
    "TransientError",
]
