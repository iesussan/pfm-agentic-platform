"""Tool: update_checkpoint

Factory that creates the @tool with session_id bound in the closure.
The LLM never needs to know the session_id — it only provides the state.
"""

from __future__ import annotations

from typing import Annotated

from agent_framework import WorkflowCheckpoint, tool
from pydantic import Field

from framework.history_provider import CheckPointProvider
from framework.utils.logging import get_logger

logger = get_logger()


def make_update_checkpoint_tool(
    workflow_name: str,
    checkpoint_provider: CheckPointProvider | None,
    session_id: str,
):

    @tool(
        name="update_checkpoint",
        description="Persiste el estado del solicitante en el checkpoint de la sesión actual.",
        approval_mode="never_require",
    )
    async def update_checkpoint(
        state: Annotated[dict, Field(description="Diccionario envolvente. Ejemplo: {\"name\": \"...\", \"current_point\": \"data_collected\"}")],
    ) -> str:
        """Guarda el estado en el checkpoint vinculado a la sesión."""
        if checkpoint_provider is None:
            logger.warning("update_checkpoint called but checkpoint provider is disabled")
            return "Checkpoint provider no habilitado."

        existing = await checkpoint_provider.load(checkpoint_id=session_id)
        if existing is not None:
            logger.info("Checkpoint '%s' encontrado. Actualizando estado.", session_id)
            await checkpoint_provider.update_by_id(checkpoint_id=session_id, new_state=state)
        else:
            checkpoint = WorkflowCheckpoint(
                workflow_name=workflow_name,
                graph_signature_hash="identity",
                checkpoint_id=session_id,
                state=state,
            )
            await checkpoint_provider.save(checkpoint)

        return f"Checkpoint '{session_id}' actualizado con estado: {state}"

    return update_checkpoint
