"""Auth routes — Modelo A federación pura.

Endpoints públicos del feature `auth-oauth@v0.1.0`:

- `GET  /auth/me`     → retorna el usuario autenticado (CurrentUser).
- `POST /auth/logout` → handler informativo. Modelo A no tiene server-side
  token state, el frontend limpia su storage. Revocación server-side queda
  diferida a v0.2.0.
"""

from __future__ import annotations

from fastapi import APIRouter
from pydantic import BaseModel

from framework.api.dependencies import CurrentUserDep
from framework.auth.current_user import CurrentUser


router = APIRouter(prefix="/auth", tags=["auth"])


class UserPublic(BaseModel):
    """Payload público del usuario autenticado."""

    user_id: str
    email: str
    name: str
    last_name: str
    auth_scheme: str

    @classmethod
    def from_current(cls, user: CurrentUser) -> "UserPublic":
        return cls(
            user_id=user.user_id,
            email=user.email,
            name=user.name,
            last_name=user.last_name,
            auth_scheme=user.auth_scheme,
        )


class LogoutResponse(BaseModel):
    """Respuesta de logout — informativa, sin server-side state en v0.1.0."""

    message: str = "logged out"


@router.get("/me", response_model=UserPublic, summary="Get authenticated user profile")
async def get_me(user: CurrentUserDep) -> UserPublic:
    """Retorna el perfil del usuario autenticado."""
    return UserPublic.from_current(user)


@router.post(
    "/logout",
    response_model=LogoutResponse,
    summary="Logout (stateless en v0.1.0)",
)
async def logout(_user: CurrentUserDep) -> LogoutResponse:
    """Logout informativo — Modelo A no tiene server-side token state.

    El frontend debe limpiar su storage local. Diferido a v0.2.0: blacklist.
    """
    return LogoutResponse(message="logged out")
