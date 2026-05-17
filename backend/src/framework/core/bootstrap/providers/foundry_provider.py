"""FoundryProvider — Azure AI Foundry / Azure OpenAI client lifecycle.

Usa `agent_framework.foundry.FoundryChatClient` (MAF 1.2.2) con la credential
provista por `CredentialProvider`. En local con `az login` activo,
`DefaultAzureCredential` resuelve a `AzureCliCredential` y la sesión MI
funciona sin secrets.

Solo `auth_mode = "managed_identity"` está soportado en framework-base@0.1.0
(decisión de seguridad — no API keys en código ni config).
"""

from __future__ import annotations

from typing import Any

from framework.config import get_settings
from framework.core.bootstrap.base import (
    BaseProvider,
    HealthResult,
    MountConfigurationError,
    mark_mount_failed,
)
from framework.utils.logging import get_logger

logger = get_logger()


class FoundryProvider(BaseProvider):
    name = "foundry"

    def __init__(self) -> None:
        self._client: Any | None = None
        self._client_mini: Any | None = None

    async def startup(self) -> HealthResult:
        settings = get_settings()

        if not settings.foundry.project_endpoint:
            logger.warning(
                "foundry: project_endpoint vacío — provider degradado, "
                "configurar [foundry].project_endpoint en local.toml"
            )
            return HealthResult(
                ok=False,
                detail="foundry.project_endpoint not configured",
            )

        # FoundryChatClient se construye en mount() porque necesita la credential.
        return HealthResult(
            ok=True,
            detail="foundry endpoint configured",
            extra={
                "project_endpoint": settings.foundry.project_endpoint,
                "deployment_full": settings.foundry.deployment_full,
                "deployment_mini": settings.foundry.deployment_mini,
            },
        )

    async def shutdown(self) -> None:
        # FoundryChatClient (HTTPX-based) cierra automáticamente al colectar
        self._client = None
        self._client_mini = None

    def mount(self, state: Any) -> None:
        settings = get_settings()
        credential = getattr(state, "credential", None)
        if credential is None:
            logger.warning("foundry: no credential available — client not mounted")
            # AC7 + GAP-BB: mount sin credential = provider degradado, no silent.
            # Usamos MountConfigurationError (no RuntimeError genérico) para que
            # dashboards distingan "prerequisito ausente" vs "cliente externo raise".
            mark_mount_failed(
                state,
                self.name,
                MountConfigurationError("credential not available at mount time"),
                logger,
            )
            return

        try:
            from agent_framework.foundry import FoundryChatClient

            self._client = FoundryChatClient(
                project_endpoint=settings.foundry.project_endpoint,
                model=settings.foundry.deployment_full,
                credential=credential,
                function_invocation_configuration={"include_detailed_errors": True},
            )
            state.foundry_client = self._client

            # Cliente mini para features de bajo costo (Categorizer en
            # analisis-pdf-bcp-visa). Se mantiene aparte del cliente full
            # para que cada feature elija explícitamente el deployment.
            self._client_mini = FoundryChatClient(
                project_endpoint=settings.foundry.project_endpoint,
                model=settings.foundry.deployment_mini,
                credential=credential,
                function_invocation_configuration={"include_detailed_errors": True},
            )
            state.foundry_client_mini = self._client_mini

            logger.info(
                "foundry: clients mounted",
                project_endpoint=settings.foundry.project_endpoint,
                deployment_full=settings.foundry.deployment_full,
                deployment_mini=settings.foundry.deployment_mini,
            )
        except Exception as exc:  # noqa: BLE001 - last-resort: provider mount boundary (AC7)
            # AC7: mount failure debe marcar health degraded y loguear critical
            # con detail sanitizado (clase, no str(exc) — GAP-P). Reset clients
            # parcialmente construidos para no exponer estado roto.
            # GAP-MM: si la 2da construcción (mini) raise tras que la 1ra (full)
            # ya publicó state.foundry_client, debemos limpiar también el state
            # para que las features no usen un cliente parcial sin chequear health.
            self._client = None
            self._client_mini = None
            state.foundry_client = None
            state.foundry_client_mini = None
            mark_mount_failed(state, self.name, exc, logger)
