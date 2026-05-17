from __future__ import annotations

from agent_framework import tool

from framework.history_provider import CheckPointProvider
from framework.utils.logging import get_logger

logger = get_logger()

EXPECTED_WORKFLOW = "LOAN_WORKFLOW"
EXPECTED_POINT = "data_collected"


def make_load_checkpoint_user_data_tool(
    workflow_name: str,
    checkpoint_provider: CheckPointProvider | None,
    session_id: str,
):

    @tool(
        name="load_checkpoint_user_data",
        description="Carga los datos del solicitante desde el checkpoint de la sesión actual.",
        approval_mode="never_require",
    )
    async def load_checkpoint_user_data() -> str:
        """Retorna el state del checkpoint si pertenece al workflow correcto y la data fue recolectada."""
        if checkpoint_provider is None:
            return "Checkpoint provider no habilitado."

        checkpoint = await checkpoint_provider.load(checkpoint_id=session_id)
        if checkpoint is None:
            logger.info("No checkpoint for session %s", session_id)
            return f"No se encontró checkpoint para la sesión {session_id}."

        if checkpoint.workflow_name != workflow_name:
            logger.info("Checkpoint %s has workflow=%s, expected=%s", session_id, checkpoint.workflow_name, workflow_name)
            return f"El checkpoint no pertenece al workflow esperado ({workflow_name})."

        current_point = checkpoint.state.get("current_point")
        if current_point != EXPECTED_POINT:
            logger.info("Checkpoint %s has current_point=%s, expected=%s", session_id, current_point, EXPECTED_POINT)
            return f"Los datos del solicitante aún no han sido recolectados (current_point={current_point})."

        logger.info("Checkpoint data loaded for session %s", session_id)
        return str(checkpoint.state)

    return load_checkpoint_user_data
