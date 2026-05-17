"""Contracts — Protocols que `WorkflowFactory` y `AuthResolver` deben cumplir.

Estos protocolos definen el contrato entre el framework y los callables que
se cargan dinámicamente al boot vía ``framework.loader.load_callable``.
"""

from __future__ import annotations

from typing import Any, Protocol, runtime_checkable

from fastapi import Request


@runtime_checkable
class WorkflowFactory(Protocol):
    """Callable que construye un Workflow MAF para una request dada.

    El framework lo invoca por request (via ``Depends``). Recibe el ``Request``
    actual, el usuario autenticado, los context providers opcionales, y la
    `ProviderRegistry`.

    Formato en settings: ``"module.path:function_name"``
    Ejemplo: ``"workflows.monthly_analysis.workflow:create_monthly_analysis"``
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
    """Callable que extrae el usuario autenticado del Request.

    Formato en settings: ``"module.path:function_name"``
    Ejemplo placeholder: ``"framework.api.auth:resolve_dev_user"``
    Ejemplo real (feature auth-oauth): ``"app.auth.resolver:resolve_current_user"``
    """

    async def __call__(self, request: Request) -> Any: ...
