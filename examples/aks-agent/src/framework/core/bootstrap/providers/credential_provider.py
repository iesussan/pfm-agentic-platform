"""CredentialProvider — Azure DefaultAzureCredential lifecycle."""

from __future__ import annotations

from azure.identity.aio import DefaultAzureCredential

from framework.api.auth import _azure_scheme
from framework.core.bootstrap.base import BaseProvider, HealthResult
from framework.utils.logging import get_logger

logger = get_logger()


class CredentialProvider(BaseProvider):
    name = "credential"

    def __init__(self) -> None:
        self._credential: DefaultAzureCredential | None = None

    async def startup(self) -> HealthResult:
        # Load OpenID config for Entra ID auth (if configured)
        if _azure_scheme is not None:
            await _azure_scheme.openid_config.load_config()
            logger.info("credential: Entra ID OpenID config loaded")

        self._credential = DefaultAzureCredential(exclude_environment_credential=True)
        return HealthResult(ok=True, detail="credential acquired")

    async def shutdown(self) -> None:
        if self._credential is not None:
            await self._credential.close()
            self._credential = None

    def mount(self, state) -> None:
        state.credential = self._credential
