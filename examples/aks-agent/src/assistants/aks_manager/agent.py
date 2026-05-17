from __future__ import annotations

from pathlib import Path
from typing import Any

from agent_framework import Agent, MCPStreamableHTTPTool
from fastapi import Request

from framework.agent_factory import build_agent, create_client
from framework.history_provider.registry import ProviderRegistry

_SYSTEM_PROMPT = Path(__file__).parent / "SYSTEM_PROMPT.md"


def _build_mcp_tools(mcp_tools: list[MCPStreamableHTTPTool]) -> list[MCPStreamableHTTPTool]:
    """Filter or pass-through MCP tools for the AKS manager agent."""
    return list(mcp_tools)

def _extract_bearer_token(request: Request) -> str | None:
    """Extract the Bearer token from the Authorization header."""
    auth = request.headers.get("authorization", "")
    if auth.lower().startswith("bearer "):
        return auth[7:]
    return None

def create_aks_manager(
    request: Request,
    current_user: Any = None,
    context_providers: list[Any] | None = None,
    providers: ProviderRegistry | None = None,
) -> Agent:
    """Create the AKS Manager agent backed by noctua-mcp-server tools.

    Parameters
    ----------
    mcp_tools:
        Pre-built MCPStreamableHTTPTool instances pointing at the
        noctua-mcp-server. These are passed in from the lifespan so the
        agent doesn't own connectivity concerns.
    """
    client = create_client()

    instructions = _SYSTEM_PROMPT.read_text(encoding="utf-8")
    bearer_token = _extract_bearer_token(request)

    tools: list = []
    registry = request.app.state.mcp_registry
    noctua = registry.get("noctua-mcp-server")  # MCPStreamableHTTPTool | None
    if noctua is not None:
        tools.append(noctua)

    return build_agent(
        client=client,
        name="AksManagerAgent",
        description="Agente de Gestión y Diagnóstico AKS",
        instructions=instructions,
        tools=tools,
        context_providers=context_providers or [],
    )
