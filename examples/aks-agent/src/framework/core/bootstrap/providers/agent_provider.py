"""AgentProvider — Foundry client + agent factory lifecycle."""

from __future__ import annotations

from typing import Any

from fastapi import HTTPException

from framework.agent_factory import create_client
from framework.config import get_settings
from framework.core.bootstrap.base import BaseProvider, HealthResult
from framework.loader import LoadError, load_callable, validate_factory_signature
from framework.utils.logging import get_logger

logger = get_logger()


def _unavailable_agent_factory(request: Any, current_user: Any) -> None:
    raise HTTPException(
        status_code=503,
        detail="Agent not available — AZURE_AI_PROJECT_ENDPOINT is not configured",
    )


class AgentProvider(BaseProvider):
    name = "agent"

    def __init__(self) -> None:
        self._client: Any = None
        self._agent_factory = _unavailable_agent_factory

    async def startup(self) -> HealthResult:
        settings = get_settings()

        if not settings.foundry_project_endpoint:
            logger.warning("agent: AZURE_AI_PROJECT_ENDPOINT not set — agent will not initialise")
            return HealthResult(ok=False, detail="endpoint not configured")

        # Load and validate the user-provided agent factory at startup (fail-fast)
        try:
            user_factory = load_callable(settings.agent_factory)
            validate_factory_signature(user_factory, min_params=2)
            logger.info(
                "agent: factory loaded",
                factory=settings.agent_factory,
                callable=user_factory.__qualname__,
            )
        except LoadError as exc:
            logger.error("agent: failed to load factory", error=str(exc))
            return HealthResult(ok=False, detail=f"factory load error: {exc}")

        return HealthResult(ok=True, detail="agent configured")

    async def shutdown(self) -> None:
        self._client = None
        self._agent_factory = _unavailable_agent_factory

    def mount(self, state) -> None:
        settings = get_settings()
        credential = getattr(state, "credential", None)
        self._client = create_client(credential)
        state.client = self._client

        from framework.history_provider.registry import ProviderRegistry

        providers: ProviderRegistry | None = getattr(state, "providers", None)

        # Load the user-provided agent factory (already validated in startup)
        user_factory = load_callable(settings.agent_factory)

        def _factory(request: Any, current_user: Any):
            return user_factory(
                request=request,
                current_user=current_user,
                context_providers=providers.agent_context_providers(current_user) if providers else None,
                providers=providers,
            )

        self._agent_factory = _factory
        state.agent_factory = self._agent_factory
        logger.info("agent: factory mounted", factory=settings.agent_factory)
