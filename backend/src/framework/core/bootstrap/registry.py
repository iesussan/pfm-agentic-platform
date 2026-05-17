"""BootRegistry — orquesta startup/shutdown de providers."""

from __future__ import annotations

from fastapi import FastAPI

from framework.core.bootstrap.base import BaseProvider
from framework.utils.logging import get_logger

logger = get_logger()


class ProviderStartupError(RuntimeError):
    """Levantado cuando un provider crítico falla en startup."""

    def __init__(self, provider_name: str, detail: str) -> None:
        self.provider_name = provider_name
        self.detail = detail
        super().__init__(f"{provider_name}: {detail}")


class BootRegistry:
    """Corre providers en orden al startup, reverso al shutdown.

    Parameters
    ----------
    providers:
        Lista ordenada de `BaseProvider`.
    fail_fast:
        Si ``True`` (default), un provider que falla aborta el boot con
        `ProviderStartupError`. ``False`` permite degradación parcial.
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
            except Exception as exc:  # noqa: BLE001 - last-resort: registry startup boundary
                # GAP-W: detail expuesto vía /health/readiness debe ser clase
                # (no str(exc), que filtra DSN/credentials). El mensaje
                # completo + stacktrace quedan en el log critical de abajo.
                error_type = type(exc).__name__
                result_data = {"ok": False, "detail": error_type}
                app.state.health[provider.name] = result_data
                logger.error(
                    "bootstrap: provider raised an exception",
                    provider=provider.name,
                    error_type=error_type,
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
                logger.info(
                    "bootstrap: provider stopped",
                    event_code="bootstrap.provider_stopped",
                    provider=provider.name,
                )
            except Exception as exc:  # noqa: BLE001 - last-resort: shutdown boundary (best-effort cleanup of all providers; never re-raise to avoid masking earlier shutdown errors)
                # Anti-leak (AC4/AC12): error_type clase, no str(exc). Aunque
                # shutdown logs son internos, providers podrían incluir DSN/secrets
                # en mensajes (psycopg, azure SDK).
                logger.error(
                    "bootstrap: shutdown error",
                    event_code="bootstrap.shutdown_error",
                    provider=provider.name,
                    error_type=type(exc).__name__,
                    exc_info=True,
                )
