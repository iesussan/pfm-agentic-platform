"""FastAPI dependency providers that read shared state from app.state.

Each function guards against ``None`` — if the corresponding bootstrap
provider did not mount, the request gets a clear 503 instead of a
cryptic ``NoneType`` traceback.
"""

from __future__ import annotations

from functools import lru_cache
from typing import Annotated, Any

from agent_framework.foundry import FoundryChatClient
from fastapi import Depends, HTTPException, Request

from framework.api.auth import CurrentUser
from framework.config import get_settings
from framework.history_provider import ConversationProvider, SessionProvider
from framework.history_provider.context_provider import ContextProvider
from framework.history_provider.registry import ProviderRegistry
from framework.loader import load_callable
from framework.utils.mcp import MCPRegistry
from framework.widget_registry import WidgetRegistry


@lru_cache(maxsize=1)
def _get_auth_resolver():
    """Load and cache the auth resolver callable from settings (once per process)."""
    settings = get_settings()
    return load_callable(settings.auth_resolver)


async def resolve_current_user(request: Request) -> CurrentUser:
    """Delegate to the dynamically-loaded auth resolver."""
    resolver = _get_auth_resolver()
    return await resolver(request)


def _require(value: Any, resource: str) -> Any:
    """Return *value* or raise 503 if the resource was not mounted."""
    if value is None:
        raise HTTPException(status_code=503, detail=f"{resource} not available")
    return value


def get_providers(request: Request) -> ProviderRegistry:
    return _require(request.app.state.providers, "Storage providers")

def get_mcp_registry(request: Request) -> MCPRegistry:
    """Return the MCP server registry mounted at startup."""
    registry = request.app.state.mcp_registry
    if registry is None:
        return MCPRegistry()
    return registry

def get_agent(request: Request, current_user: CurrentUserDep) -> Any:
    factory = _require(request.app.state.agent_factory, "Agent")
    return factory(request, current_user)

def get_client(request: Request) -> FoundryChatClient:
    return _require(request.app.state.client, "Foundry client")

def get_session_provider(request: Request) -> SessionProvider:
    providers = _require(request.app.state.providers, "Storage providers")
    return providers.session

def get_conversation_provider(request: Request) -> ConversationProvider:
    providers = _require(request.app.state.providers, "Storage providers")
    return providers.conversation

def get_context_provider(request: Request, current_user: CurrentUserDep) -> ContextProvider | None:
    providers = _require(request.app.state.providers, "Storage providers")
    return providers.create_context_provider(current_user)


# Convenience type aliases for dependencies, to keep route signatures clean and self-documenting.
CurrentUserDep = Annotated[CurrentUser, Depends(resolve_current_user)]

AgentDep = Annotated[Any, Depends(get_agent)]

ClientDep = Annotated[FoundryChatClient, Depends(get_client)]

SessionProviderDep = Annotated[SessionProvider, Depends(get_session_provider)]

ConversationProviderDep = Annotated[ConversationProvider, Depends(get_conversation_provider)]

MCPRegistryDep = Annotated[MCPRegistry, Depends(get_mcp_registry)]


def get_widget_registry(request: Request) -> WidgetRegistry:
    """Return the widget registry loaded at startup."""
    registry = getattr(request.app.state, "widget_registry", None)
    return registry or WidgetRegistry()


WidgetRegistryDep = Annotated[WidgetRegistry, Depends(get_widget_registry)]
