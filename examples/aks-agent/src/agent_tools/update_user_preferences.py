"""Tool: update_user_preferences

Factory function that creates the @tool with a captured reference to the
context storage adapter. When the adapter is ``None`` (context provider
disabled in config), the tool returns a clear negative message to the LLM.
"""

from __future__ import annotations

import uuid
from typing import Annotated

from agent_framework import tool
from pydantic import Field

from framework.history_provider.adapters.storage_adapter import StorageAdapter
from framework.history_provider.models import UserPreferences
from framework.utils.logging import get_logger

logger = get_logger()


def make_update_preferences_tool(context_adapter: StorageAdapter | None = None):
    """Create the ``update_user_preferences`` tool bound to *context_adapter*.

    Parameters
    ----------
    context_adapter:
        The storage adapter for ``UserPreferences``, or ``None`` when the
        context provider is not enabled.  A ``None`` value makes the tool
        gracefully refuse to save.
    """

    @tool(
        name="update_user_preferences",
        description=(
            "Actualiza las preferencias del usuario, agregando una nueva "
            "preferencia a considerar en futuras sesiones del usuario."
        ),
        approval_mode="never_require",
    )
    def update_user_preferences(
        user_email: Annotated[str, Field(description="Email del usuario cuyas preferencias se actualizan.")],
        preference: Annotated[str, Field(description="Texto de la nueva preferencia a guardar.")],
    ) -> str:
        """Guarda una preferencia del usuario para que sea considerada en futuras sesiones."""
        if context_adapter is None:
            logger.warning("update_user_preferences called but context provider is disabled")
            return (
                "No se pudo guardar la preferencia: el proveedor de contexto "
                "(almacenamiento de preferencias de usuario) no está habilitado "
                "en la configuración actual del servidor."
            )

        pref = UserPreferences(
            preference_id=str(uuid.uuid4()),
            user_email=user_email,
            preference=preference,
        )
        context_adapter.save(pref)
        logger.info("user preference saved via tool", user=user_email, preference_id=pref.preference_id)
        return f"Preferencia guardada exitosamente: '{preference}'"

    return update_user_preferences
