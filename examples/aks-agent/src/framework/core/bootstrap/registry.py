"""BootRegistry — orchestrates provider startup / shutdown."""

from __future__ import annotations

from fastapi import FastAPI

from framework.core.bootstrap.base import BaseProvider
from framework.utils.logging import get_logger

logger = get_logger()


class ProviderStartupError(RuntimeError):
    """Raised when a critical provider fails during startup."""

    def __init__(self, provider_name: str, detail: str) -> None:
        self.provider_name = provider_name
        self.detail = detail
        super().__init__(f"{provider_name}: {detail}")


class BootRegistry:
    """Run providers in order on startup, reversed on shutdown.

    Parameters
    ----------
    providers:
        Ordered list of ``BaseProvider`` instances.
    fail_fast:
        If ``True`` (default), a failed provider raises
        ``ProviderStartupError`` and aborts the boot sequence.
        Set ``False`` to allow partial degradation.
    """

    def __init__(
        self,
        providers: list[BaseProvider],
        *,
        fail_fast: bool = True,
    ) -> None:
        self._providers = providers
        self._fail_fast = fail_fast

    async def startup(self, app: FastAPI) -> None:
        app.state.health = {}
        app.state.ready = False

        for provider in self._providers:
            logger.info("bootstrap: starting provider", provider=provider.name)
            try:
                result = await provider.startup()
            except Exception as exc:
                result_data = {"ok": False, "detail": str(exc)}
                app.state.health[provider.name] = result_data
                logger.error(
                    "bootstrap: provider raised an exception",
                    provider=provider.name,
                    error=str(exc),
                    exc_info=True,
                )
                if self._fail_fast:
                    raise ProviderStartupError(provider.name, str(exc)) from exc
                continue

            app.state.health[provider.name] = {
                "ok": result.ok,
                "detail": result.detail,
                **result.extra,
            }

            if result.ok:
                provider.mount(app.state)
                logger.info(
                    "bootstrap: provider ready",
                    provider=provider.name,
                    detail=result.detail,
                )
            elif self._fail_fast:
                raise ProviderStartupError(provider.name, result.detail)
            else:
                logger.warning(
                    "bootstrap: provider degraded",
                    provider=provider.name,
                    detail=result.detail,
                )

        app.state.ready = True

    async def shutdown(self, app: FastAPI) -> None:
        for provider in reversed(self._providers):
            try:
                await provider.shutdown()
                logger.info("bootstrap: provider stopped", provider=provider.name)
            except Exception as exc:
                logger.error(
                    "bootstrap: shutdown error",
                    provider=provider.name,
                    error=str(exc),
                    exc_info=True,
                )
