"""Errores tipados y classifier puro para excepciones de Azure Foundry.

Centraliza la traducción de excepciones del SDK Azure (`azure.core.exceptions`,
`azure.identity`) a la taxonomía canónica de `framework.errors`. Aísla a los
providers y workflows del API del SDK y del manejo manual de status codes.

Referencias:
- `docs/adrs/ADR-004-observability-and-error-handling.md` §1 (taxonomía Foundry)
- `FEATURES/observability-and-error-handling/spec.md` §5.1 (D1)
"""

from __future__ import annotations

from framework.errors import (
    ConfigError,
    TransientError,
)


class FoundryRateLimitError(TransientError):
    """Foundry respondió HTTP 429. Reintentable con backoff."""

    error_code = "foundry.rate_limit"


class FoundryUnavailableError(TransientError):
    """Foundry no disponible (HTTP 5xx) o falla de conectividad transitoria.

    Subclase de `TransientError` (no de `AuthProviderError`): Foundry es
    servicio AI/ML, no proveedor de identidad. Reintentable con backoff.
    """

    error_code = "foundry.unavailable"


class FoundryAuthError(ConfigError):
    """Credenciales del backend hacia Foundry rechazadas (HTTP 401/403 o ClientAuthenticationError).

    Subclase de `ConfigError(ProgrammerError)` — NO de `InvalidCredentialsError`:
    la credencial rechazada es la **app identity** del backend (MI/SP), no la
    del usuario. Es un bug de despliegue/configuración, no falla del usuario.

    Mapeo HTTP: 500 (vía MRO ProgrammerError). retry=false. Log critical
    alerta al equipo de plataforma. No retryable: requiere intervención
    (rotar credencial, revisar RBAC, revisar variables de entorno).
    """

    error_code = "foundry.auth_failed"


def classify_foundry_exception(
    exc: BaseException,
) -> TransientError | ConfigError | None:
    """Mapea una excepción de Azure SDK a una clase de la taxonomía canónica.

    Retorna:
        - ``FoundryRateLimitError`` si el status code es 429.
        - ``FoundryAuthError`` si es ``ClientAuthenticationError`` o status 401/403.
        - ``FoundryUnavailableError`` si es ``ServiceRequestError`` (network),
          ``ServiceResponseError``, ``CredentialUnavailableError``, o status 5xx.
        - ``None`` si no se puede clasificar (caller decide si re-raise o envolver
          como `ProgrammerError`).

    Esta función es PURA: no hace I/O, no muta estado, no emite logs.
    Está pensada para llamarse desde ``except`` boundaries (workflows, providers).
    """

    try:
        from azure.core.exceptions import (  # type: ignore[import-untyped]
            ClientAuthenticationError,
            HttpResponseError,
            ServiceRequestError,
            ServiceResponseError,
        )
    except ImportError:  # pragma: no cover - azure SDK siempre instalado en runtime
        ClientAuthenticationError = HttpResponseError = ServiceRequestError = (  # type: ignore[assignment,misc]
            ServiceResponseError
        ) = ()

    try:
        from azure.identity import (  # type: ignore[import-untyped]
            CredentialUnavailableError,
        )
    except ImportError:  # pragma: no cover
        CredentialUnavailableError = ()  # type: ignore[assignment,misc]

    if isinstance(exc, CredentialUnavailableError):
        return FoundryUnavailableError(
            f"foundry credential unavailable: {type(exc).__name__}"
        )

    if isinstance(exc, ClientAuthenticationError):
        return FoundryAuthError(f"foundry auth failed: {type(exc).__name__}")

    if isinstance(exc, HttpResponseError):
        status = getattr(exc, "status_code", None)
        if status == 429:
            return FoundryRateLimitError("foundry rate limit hit (HTTP 429)")
        if status in (401, 403):
            return FoundryAuthError(f"foundry rejected credential (HTTP {status})")
        if status is not None and 500 <= status < 600:
            return FoundryUnavailableError(f"foundry unavailable (HTTP {status})")
        return None

    if isinstance(exc, (ServiceRequestError, ServiceResponseError)):
        return FoundryUnavailableError(f"foundry network error: {type(exc).__name__}")

    return None


__all__ = [
    "FoundryAuthError",
    "FoundryRateLimitError",
    "FoundryUnavailableError",
    "classify_foundry_exception",
]
