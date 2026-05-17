"""Contracts — Protocols that agent factories and auth resolvers must satisfy.

These protocols define the interface between the framework and user-provided
callables loaded dynamically at startup via ``framework.loader.load_callable``.
"""

from __future__ import annotations

from typing import Any, Protocol, runtime_checkable

from fastapi import Request


@runtime_checkable
class AgentFactory(Protocol):
    """Callable that builds an agent for a given request.

    The framework calls this once per HTTP request (injected via ``Depends``).
    It receives the current ``Request``, the authenticated user, optional
    context providers, and the provider registry.

    Format in settings: ``"module.path:function_name"``
    Example: ``"assistants.aks_manager.agent:create_aks_manager"``
    """

    async def __call__(
        self,
        request: Request,
        current_user: Any,
        context_providers: list[Any] | None = None,
        providers: Any | None = None,
    ) -> Any: ...


@runtime_checkable
class AuthResolver(Protocol):
    """Callable that extracts the authenticated user from a request.

    Format in settings: ``"module.path:function_name"``
    Example: ``"framework.api.auth:get_current_user"``
    """

    async def __call__(self, request: Request) -> Any: ...
