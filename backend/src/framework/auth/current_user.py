"""CurrentUser dataclass — usuario autenticado de la request.

Vivía originalmente en `framework.api.auth` junto con el placeholder dev. Con
la llegada de `auth-oauth@v0.1.0` lo subimos a `framework.auth` para que sea
accesible sin importar el resolver real desde código de negocio.

`framework.api.auth` mantiene un re-export por back-compat.
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class CurrentUser:
    """Datos del usuario autenticado para esta request."""

    user_id: str
    email: str
    name: str = ""
    last_name: str = ""
    auth_scheme: str = "dev"  # "dev" | "google" | "microsoft" | "internal"

    def default_context(self) -> str:
        return (
            f"Considera que el usuario autenticado es: "
            f"{self.name} {self.last_name} (email: {self.email})"
        )
