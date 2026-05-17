"""BlobProvider — Azure Blob Storage client lifecycle.

Soporta dos auth modes:
  - `connection_string`: para Azurite local (emulador) o Storage Account remoto
                         con conexión clásica.
  - `managed_identity` : para Azure Storage remoto via DefaultAzureCredential
                         (sin SAS keys persistentes).

Provider verifica acceso al container `pdfs` en startup (lo crea si no existe
y el modo es connection_string + Azurite — para conveniencia local).
"""

from __future__ import annotations

import asyncio
from typing import Any

from azure.storage.blob.aio import BlobServiceClient

from framework.config import get_settings
from framework.core.bootstrap.base import (
    BaseProvider,
    HealthResult,
    MountConfigurationError,
    mark_mount_failed,
)
from framework.utils.logging import get_logger

logger = get_logger()


class BlobProvider(BaseProvider):
    name = "blob"

    def __init__(self) -> None:
        self._client: BlobServiceClient | None = None

    async def startup(self) -> HealthResult:
        settings = get_settings()

        if settings.blob.auth_mode == "connection_string":
            if not settings.blob.connection_string:
                return HealthResult(
                    ok=False,
                    detail="blob.connection_string vacío con auth_mode=connection_string",
                )
            try:
                self._client = BlobServiceClient.from_connection_string(
                    settings.blob.connection_string
                )
            except Exception as exc:  # noqa: BLE001 - last-resort: blob init boundary (GAP-X)
                # GAP-X: detail expuesto en /health/readiness debe ser clase.
                # Log estructurado con exc_info=True para preservar stacktrace
                # (sin él, el detail-sólo-clase impide diagnóstico operativo).
                error_type = type(exc).__name__
                logger.error(
                    "blob: from_connection_string failed",
                    event_code="bootstrap.blob_init_failed",
                    error_type=error_type,
                    exc_info=True,
                )
                return HealthResult(ok=False, detail=error_type)
        else:  # managed_identity
            return HealthResult(
                ok=False,
                detail="auth_mode=managed_identity requires credential — montado en mount()",
            )

        # Verificar acceso al container; crear si no existe (conveniencia Azurite)
        return await self._verify_or_create_container(settings.blob.container_pdfs)

    async def _verify_or_create_container(self, container_name: str) -> HealthResult:
        if self._client is None:
            return HealthResult(ok=False, detail="blob client not initialized")

        try:
            container_client = self._client.get_container_client(container_name)
            # Timeout 3s para fallar rápido si Azurite/Storage no responde
            exists = await asyncio.wait_for(container_client.exists(), timeout=3.0)
            if not exists:
                await asyncio.wait_for(container_client.create_container(), timeout=3.0)
                logger.info("blob: container created (was missing)", container=container_name)
            else:
                logger.info("blob: container exists", container=container_name)
            return HealthResult(
                ok=True,
                detail="blob client ready",
                extra={
                    "container": container_name,
                    "auth_mode": get_settings().blob.auth_mode,
                },
            )
        except asyncio.TimeoutError:
            return HealthResult(
                ok=False,
                detail=f"blob {container_name} no responde en 3s — verifica Azurite/Storage",
                extra={"container": container_name},
            )
        except Exception as exc:  # noqa: BLE001 - last-resort: container access boundary (GAP-Y)
            # GAP-Y: detail expuesto en /health/readiness debe ser clase.
            # Log estructurado con exc_info=True para preservar stacktrace.
            error_type = type(exc).__name__
            logger.error(
                "blob: container access failed",
                event_code="bootstrap.blob_container_access_failed",
                container=container_name,
                error_type=error_type,
                exc_info=True,
            )
            return HealthResult(
                ok=False,
                detail=error_type,
                extra={"container": container_name},
            )

    async def shutdown(self) -> None:
        if self._client is not None:
            await self._client.close()
            self._client = None

    def mount(self, state: Any) -> None:
        settings = get_settings()

        # Para managed_identity, recién aquí podemos construir el cliente
        # porque necesitamos la credential ya montada.
        if settings.blob.auth_mode == "managed_identity" and self._client is None:
            credential = getattr(state, "credential", None)
            if credential is None:
                # AC7 + GAP-BB: mount sin credential = provider degradado.
                # MountConfigurationError distingue del cliente externo raise.
                mark_mount_failed(
                    state,
                    self.name,
                    MountConfigurationError("credential not available at mount time"),
                    logger,
                )
                return
            try:
                self._client = BlobServiceClient(
                    account_url=settings.blob.account_url,
                    credential=credential,
                )
                logger.info(
                    "blob: client mounted with MI",
                    account_url=settings.blob.account_url,
                )
            except Exception as exc:  # noqa: BLE001 - last-resort: blob mount boundary (AC7)
                # AC7: marcar degraded con detail sanitizado (GAP-P).
                self._client = None
                mark_mount_failed(state, self.name, exc, logger)
                return

        state.blob_client = self._client
