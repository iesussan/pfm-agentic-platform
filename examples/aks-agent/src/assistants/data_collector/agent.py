from __future__ import annotations

from pathlib import Path
from typing import Any

from agent_framework import Agent

from agent_tools.update_checkpoint import make_update_checkpoint_tool
from framework.agent_factory import build_agent, create_client
from framework.history_provider.registry import ProviderRegistry

_SYSTEM_PROMPT = Path(__file__).parent / "SYSTEM_PROMPT.md"

def create_data_collector(
    client: Any | None = None,
    context_providers: list[Any] | None = None,
    providers: ProviderRegistry | None = None,
    session_id: str = "",
) -> Agent:
    if client is None:
        client = create_client()
    if providers is None:
        raise ValueError("ProviderRegistry is required to create the data collector agent")

    checkpoint_tool = make_update_checkpoint_tool("LOAN_WORKFLOW", providers.checkpoint, session_id)
    instructions = _SYSTEM_PROMPT.read_text(encoding="utf-8")
    return build_agent(
        client=client,
        name="CollectorAgent",
        description="Agente de Recolección",
        instructions=instructions,
        tools=[checkpoint_tool],
        context_providers=[],
    )
