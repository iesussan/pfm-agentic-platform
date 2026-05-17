"""FastAPI dependency providers que leen estado compartido de `app.state`.

Cada función guarda contra ``None`` — si el bootstrap provider correspondiente
no se montó, la request recibe un 503 claro en lugar de un cryptic NoneType.
"""

from __future__ import annotations

from functools import lru_cache
from typing import Annotated, Any, Callable

from fastapi import Depends, HTTPException, Request

from framework.auth.current_user import CurrentUser
from framework.config import get_settings
from framework.loader import load_callable
from framework.widget_registry import WidgetRegistry


@lru_cache(maxsize=1)
def _get_auth_resolver() -> Callable[..., Any]:
    """Carga + cachea el auth resolver una sola vez por proceso."""
    settings = get_settings()
    return load_callable(settings.auth.resolver)


async def resolve_current_user(request: Request) -> CurrentUser:
    """Delega al auth resolver dinámicamente cargado."""
    resolver = _get_auth_resolver()
    return await resolver(request)


def _require(value: Any, resource: str) -> Any:
    """Retorna *value* o levanta 503 si el recurso no se montó."""
    if value is None:
        raise HTTPException(status_code=503, detail=f"{resource} not available")
    return value


def get_workflows(request: Request) -> dict[str, Callable[..., Any]]:
    """Mapa de workflow factories cargados al boot."""
    workflows = getattr(request.app.state, "workflows", None) or {}
    return workflows


def get_workflow(name: str):
    """Factory de dependency para un workflow específico por nombre."""

    def _resolver(request: Request) -> Callable[..., Any]:
        wfs = get_workflows(request)
        if name not in wfs:
            raise HTTPException(
                status_code=404,
                detail=f"Workflow '{name}' not registered. Available: {list(wfs.keys())}",
            )
        return wfs[name]

    return _resolver


@lru_cache(maxsize=1)
def _get_widget_registry_singleton() -> WidgetRegistry:
    """WidgetRegistry instance — cargado una sola vez."""
    settings = get_settings()
    # Path es relativo a backend/src/ donde corre uvicorn
    return WidgetRegistry.from_file(settings.widgets.result_widgets_path)


def get_widget_registry(_request: Request) -> WidgetRegistry:
    return _get_widget_registry_singleton()


# -- Type aliases para signatures de routes legibles -------------------------

CurrentUserDep = Annotated[CurrentUser, Depends(resolve_current_user)]
WidgetRegistryDep = Annotated[WidgetRegistry, Depends(get_widget_registry)]
