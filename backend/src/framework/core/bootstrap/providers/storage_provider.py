"""StorageProvider — bootstrap wrapper de la history_provider.ProviderRegistry."""

from __future__ import annotations

from typing import Any

from framework.config import get_settings
from framework.core.bootstrap.base import BaseProvider, HealthResult
from framework.history_provider.registry import ProviderRegistry, build_providers
from framework.utils.logging import get_logger

logger = get_logger()


class StorageProvider(BaseProvider):
    name = "providers"

    def __init__(self) -> None:
        self._providers: ProviderRegistry | None = None

    async def startup(self) -> HealthResult:
        settings = get_settings()
        try:
            self._providers = build_providers(settings)
        except Exception as exc:  # noqa: BLE001 - last-resort: storage startup boundary (GAP-PP)
            # GAP-PP: detail expuesto vía /health/readiness (StorageProvider.name
            # ="providers" es critical) debe ser clase, no str(exc) (puede
            # contener DSN, paths internos, secrets de Storage Account).
            error_type = type(exc).__name__
            logger.error(
                "storage: build_providers failed",
                error_type=error_type,
                exc_info=True,
            )
            return HealthResult(ok=False, detail=error_type)

        probe = self._providers.verify()
        all_ok = all(p.get("ok", False) for p in probe.values()) if probe else True

        if not all_ok:
            failed = [n for n, p in probe.items() if not p.get("ok")]
            logger.error("storage: provider verification failed", failed=failed, probe=probe)
            return HealthResult(
                ok=False,
                detail="some providers failed verification",
                extra={
                    "backend": settings.storage.backend,
                    "enabled": settings.storage.enabled_providers,
                    "probe": probe,
                },
            )

        logger.info("storage: all providers verified", probe=probe)
        return HealthResult(
            ok=True,
            detail="all providers verified",
            extra={
                "backend": settings.storage.backend,
                "enabled": settings.storage.enabled_providers,
                "probe": probe,
            },
        )

    async def shutdown(self) -> None:
        self._providers = None

    def mount(self, state: Any) -> None:
        state.providers = self._providers
