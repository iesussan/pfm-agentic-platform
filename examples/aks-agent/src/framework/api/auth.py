"""JWT utilities and FastAPI security dependency.

Supports two authentication schemes:
  - Internal HS256 JWT (issued by POST /accounts/register)
  - Microsoft Entra ID (validated via fastapi-azure-auth)

Dependencies:
  - get_current_user           — accepts only internal JWT (legacy)
  - get_current_user_flexible  — accepts internal OR Entra ID JWT
  - get_admin_user             — accepts only Entra ID JWT
"""

from __future__ import annotations

import logging
from dataclasses import dataclass

from fastapi import HTTPException, Request, status
from fastapi.security import SecurityScopes
from fastapi_azure_auth import SingleTenantAzureAuthorizationCodeBearer
from fastapi_azure_auth.user import User as EntraUser

from framework.config import get_settings

logger = logging.getLogger(__name__)

settings = get_settings()

# ---------------------------------------------------------------------------
# Entra ID configuration (optional — required for admin endpoints)
# ---------------------------------------------------------------------------
_TENANT_ID: str | None = settings.tenant_id
_APP_CLIENT_ID: str | None = settings.app_client_id

_azure_scheme: SingleTenantAzureAuthorizationCodeBearer | None = None

if _TENANT_ID and _APP_CLIENT_ID:
    _azure_scheme = SingleTenantAzureAuthorizationCodeBearer(
        app_client_id=_APP_CLIENT_ID,
        tenant_id=_TENANT_ID,
        auto_error=False,
        allow_guest_users=True,
        scopes={f"api://{_APP_CLIENT_ID}/access_as_user": "access_as_user"}
    )
    logger.info("Entra ID auth configured (tenant=%s)", _TENANT_ID)
else:
    logger.warning(
        "Entra ID auth not configured — TENANT_ID or APP_CLIENT_ID missing. "
        "Admin endpoints will reject all requests."
    )


@dataclass(frozen=True)
class CurrentUser:
    """Datos del usuario autenticado extraídos del JWT."""

    user_id: str
    email: str
    name: str
    last_name: str
    auth_scheme: str = "internal"  # "internal" or "entra_id"
    def default_context(self) -> str:
        """Genera un contexto de texto con la información del usuario."""
        return f"Considera que el usuario autenticado es: {self.name} {self.last_name} (email: {self.email})"

def _entra_user_to_current_user(entra_user: EntraUser) -> CurrentUser:
    """Convierte un User de fastapi-azure-auth a CurrentUser."""
    return CurrentUser(
        user_id=entra_user.oid or entra_user.sub,
        email=entra_user.preferred_username or getattr(entra_user, "email", None) or "",
        name=entra_user.given_name or "",
        last_name=entra_user.family_name or "",
        auth_scheme="entra_id",
    )


# ---------------------------------------------------------------------------
# FastAPI dependencies
# ---------------------------------------------------------------------------
async def get_current_user(
    request: Request,
) -> CurrentUser:
    """FastAPI dependency que solo acepta tokens de Entra ID.

    Returns 403 si el token es un JWT interno válido pero no de Entra ID.
    Returns 503 si Entra ID no está configurado.
    Returns 401 si el token es inválido.
    """
    if _azure_scheme is None:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Entra ID auth not configured",
        )

    entra_user = await _azure_scheme(request, SecurityScopes())
    if entra_user is not None:
        return _entra_user_to_current_user(entra_user)

    raise HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Token Entra ID inválido",
    )

