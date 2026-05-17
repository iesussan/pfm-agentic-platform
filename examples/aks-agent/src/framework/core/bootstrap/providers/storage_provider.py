"""StorageProvider — history provider registry lifecycle."""

from __future__ import annotations

from typing import Any

from framework.config import get_settings
from framework.core.bootstrap.base import BaseProvider, HealthResult
from framework.history_provider.registry import build_providers
from framework.utils.logging import get_logger

logger = get_logger()


class StorageProvider(BaseProvider):
    name = "providers"

    def __init__(self) -> None:
        self._providers: Any = None

    async def startup(self) -> HealthResult:
        settings = get_settings()
        self._providers = build_providers(settings)
        probe = self._providers.verify()
        all_ok = all(p.get("ok", False) for p in probe.values())

        if not all_ok:
            failed = [n for n, p in probe.items() if not p.get("ok")]
            logger.error("storage: provider verification failed", failed=failed, probe=probe)
            return HealthResult(
                ok=False,
                detail="some providers failed verification",
                extra={
                    "backend": settings.storage_backend,
                    "enabled": settings.enabled_providers_list,
                    "probe": probe,
                },
            )

        logger.info("storage: all providers verified", probe=probe)
        return HealthResult(
            ok=True,
            detail="all providers verified",
            extra={
                "backend": settings.storage_backend,
                "enabled": settings.enabled_providers_list,
                "probe": probe,
            },
        )

    async def shutdown(self) -> None:
        self._providers = None

    def mount(self, state) -> None:
        state.providers = self._providers
