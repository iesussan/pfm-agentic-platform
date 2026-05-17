"""Echo workflow factory — async generator que emite eventos SSE de prueba."""

from __future__ import annotations

import asyncio
import uuid
from collections.abc import AsyncIterator
from datetime import datetime, timezone
from typing import Any

from fastapi import Request


def create_echo(
    request: Request,
    current_user: Any = None,
    context_providers: list[Any] | None = None,
    providers: Any | None = None,
):
    """Factory que retorna un async iterator de eventos SSE.

    El framework `WorkflowProvider` valida la firma `(request, current_user, ...)`.
    Aquí ignoramos `context_providers` y `providers` porque echo no los necesita.

    El runtime invoca: `events = create_echo(request, user); async for ev in events: ...`
    """
    del context_providers, providers  # unused in echo
    return _echo_stream(request, current_user)


async def _echo_stream(request: Request, current_user: Any) -> AsyncIterator[dict]:
    run_id = str(uuid.uuid4())
    user_id = getattr(current_user, "user_id", "anonymous") if current_user else "anonymous"

    # Permite consumir body opcional (p.ej. {"message": "hola"})
    # NOTA: leemos el body como bytes y parseamos manualmente para evitar
    # quirks del request.json() en streaming endpoints.
    payload: dict = {}
    try:
        body_bytes = await request.body()
        if body_bytes:
            import json as _json

            payload = _json.loads(body_bytes)
    except Exception:
        payload = {}

    message = str(payload.get("message", "ping")) if isinstance(payload, dict) else "ping"

    # Evento 1: workflow_started
    yield {
        "type": "workflow_started",
        "content": {
            "workflow_run_id": run_id,
            "workflow_name": "echo",
            "user_id": user_id,
            "started_at": datetime.now(timezone.utc).isoformat(),
        },
    }

    # Evento 2-3: simulación de un nodo que arranca y termina
    yield {
        "type": "workflow_node_started",
        "content": {"node": "echo_node", "progress": 0},
    }

    await asyncio.sleep(0.1)  # latencia simulada

    yield {
        "type": "workflow_node_completed",
        "content": {
            "node": "echo_node",
            "tool_type": "echo",
            "result": {"echoed": message, "received_at": datetime.now(timezone.utc).isoformat()},
            "result_widget": None,  # echo no tiene widget asociado
        },
    }

    # Evento 4: workflow_completed
    yield {
        "type": "workflow_completed",
        "content": {
            "workflow_run_id": run_id,
            "completed_at": datetime.now(timezone.utc).isoformat(),
        },
    }

    # Evento 5: stream_end (terminator)
    yield {
        "type": "stream_end",
        "content": {"workflow_run_id": run_id},
    }
