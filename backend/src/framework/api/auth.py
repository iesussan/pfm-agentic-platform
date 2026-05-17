"""Dev auth resolver — placeholder para framework-base@0.1.0.

Retorna un `CurrentUser` mock para entornos no-prod. Reemplazado por
`framework.auth.oauth_resolver:resolve_oauth_user` cuando se activa el feature
`auth-oauth@0.1.0` (vía `[auth].resolver` en config TOML).

Activación gateada por `app.environment != "prod"`.

NOTA: `CurrentUser` vive en `framework.auth.current_user`. Importar desde ahí
en código nuevo, no desde este módulo.
"""

from __future__ import annotations

from fastapi import HTTPException, Request, status

from framework.auth.current_user import CurrentUser
from framework.config import get_settings

__all__ = ["resolve_dev_user"]


_DEV_USER = CurrentUser(
    user_id="00000000-0000-0000-0000-000000000001",
    email="dev@miluca.local",
    name="Dev",
    last_name="User",
    auth_scheme="dev",
)


async def resolve_dev_user(request: Request) -> CurrentUser:
    """Resolver placeholder — solo en local/dev. En prod retorna 503."""
    settings = get_settings()
    if settings.app.is_prod:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="resolve_dev_user no debe usarse en prod. Configura `auth.resolver` real.",
        )
    del request  # unused
    return _DEV_USER
