"""CredentialProvider — DefaultAzureCredential lifecycle.

En local: resuelve a `AzureCliCredential` (sesión `az login` activa).
En Container Apps: resuelve a `ManagedIdentityCredential`.
Sin API keys en código.
"""

from __future__ import annotations

from typing import Any

from azure.core.exceptions import ClientAuthenticationError
from azure.identity import CredentialUnavailableError
from azure.identity.aio import DefaultAzureCredential

from framework.core.bootstrap.base import BaseProvider, HealthResult
from framework.utils.logging import get_logger

logger = get_logger()


class CredentialProvider(BaseProvider):
    name = "credential"

    def __init__(self) -> None:
        self._credential: DefaultAzureCredential | None = None

    async def startup(self) -> HealthResult:
        # exclude_environment_credential evita conflictos con AZURE_* leaks
        self._credential = DefaultAzureCredential(exclude_environment_credential=True)

        # Probe ligero: pedir un token al management plane (gratis y rápido).
        # T2.3: clasificación específica antes del catch-all para que el operador
        # distinga config inválida (ERROR) vs dev sin az login (WARNING) vs
        # bug inesperado (ERROR). detail en /health/* sigue siendo type-name
        # estable (GAP-QQ: nunca str(exc) para no leakear tenant_id/sub_id).
        try:
            token = await self._credential.get_token("https://management.azure.com/.default")
            if not token or not token.token:
                return HealthResult(
                    ok=False,
                    detail="EmptyToken",
                )
        except CredentialUnavailableError as exc:
            # T2.3: chain agotado (az login missing, no MI metadata endpoint).
            # En dev es el caso típico de "olvidé az login" → WARNING + hint.
            # En prod = bug de configuración, pero la clasificación de severity
            # la hace el handler que consume /health/* (no aquí: aquí solo
            # clasificamos taxonomía).
            # IMPORTANTE: este except DEBE ir antes de ClientAuthenticationError
            # porque CredentialUnavailableError ES subclase de ClientAuthenticationError
            # (azure.identity inheritance).
            error_type = type(exc).__name__
            logger.warning(
                "credential: chain exhausted — run `az login` if local",
                event_code="credential.unavailable",
                error_type=error_type,
                exc_info=True,
            )
            return HealthResult(ok=False, detail=error_type)
        except ClientAuthenticationError as exc:
            # T2.3: AAD rechazó las credenciales (token denied, wrong tenant,
            # MI sin permisos en prod). NO es dev olvidando az login — es
            # config inválida. ERROR level + event_code específico para alerta.
            error_type = type(exc).__name__
            logger.error(
                "credential: AAD authentication rejected",
                event_code="credential.client_auth_failed",
                error_type=error_type,
                exc_info=True,
            )
            return HealthResult(ok=False, detail=error_type)
        except Exception as exc:  # noqa: BLE001 - last-resort: credential probe boundary (GAP-QQ) — async azure SDK puede raise tipos no en la jerarquía pública (httpx, ssl, anyio); ClientAuthenticationError y CredentialUnavailableError ya clasificados arriba
            # GAP-QQ: detail expuesto vía /health/* debe ser clase. str(exc) de
            # DefaultAzureCredential típicamente contiene tenant_id, subscription_id,
            # client_id. El hint "Run `az login`" queda en log warning (dev OK,
            # prod no expuesto al cliente).
            # T2.3: catch-all = bug genuino (no clasificable) → ERROR + event_code
            # distinto para que dashboards puedan alertar separado.
            error_type = type(exc).__name__
            logger.error(
                "credential: probe failed with unexpected exception",
                event_code="credential.probe_unexpected",
                error_type=error_type,
                exc_info=True,
            )
            return HealthResult(
                ok=False,
                detail=error_type,
            )

        logger.info("credential: DefaultAzureCredential acquired")
        return HealthResult(ok=True, detail="credential acquired")

    async def shutdown(self) -> None:
        if self._credential is not None:
            await self._credential.close()
            self._credential = None

    def mount(self, state: Any) -> None:
        state.credential = self._credential
