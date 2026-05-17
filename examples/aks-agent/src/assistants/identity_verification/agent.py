from __future__ import annotations

from pathlib import Path
from typing import Any

from agent_framework import Agent

from framework.agent_factory import build_agent, create_client
from framework.history_provider.registry import ProviderRegistry

# Relative import — funciona dentro del paquete aunque el directorio tenga guión.
from .tools.orchestration_identity_verification import verify_identity

_SYSTEM_PROMPT = Path(__file__).parent / "SYSTEM_PROMPT.md"


def create_identity_agent(
    client: Any | None = None,
    context_providers: list[Any] | None = None,
    providers: ProviderRegistry | None = None,
    session_id: str = "",
) -> Agent:
    if client is None:
        client = create_client()
    if providers is None:
        raise ValueError(
            "ProviderRegistry is required to create the identity agent"
        )

    instructions = _SYSTEM_PROMPT.read_text(encoding="utf-8")

    return build_agent(
        client=client,
        name="IdentityAgent",
        description="Agente de Verificación de Identidad",
        instructions=instructions,
        tools=[verify_identity],
        context_providers=context_providers or [],
    )
