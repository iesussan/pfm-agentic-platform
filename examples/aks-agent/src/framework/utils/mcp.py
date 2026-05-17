"""MCP (Model Context Protocol) utilities — discovery, health check, and tool factory.

Provides:
- ``MCPRegistry``: name → MCPStreamableHTTPTool lookup.
- ``build_mcp_registry``: constructs an MCPRegistry from Settings.mcp_servers_list.
- ``build_mcp_tools``: (legacy) constructs tools from individual settings fields.
- ``verify_mcp_connectivity``: fail-fast health check via JSON-RPC initialize + tools/list.

Health check is best-effort: failures are logged but never raise — callers decide
whether to disable the tools or abort startup.
"""

from __future__ import annotations

import time
from typing import Any

import httpx
from agent_framework import MCPStreamableHTTPTool

from framework.config import Settings
from framework.utils.logging import get_logger

logger = get_logger()


def _build_httpx_client(
    bearer_token: str = "",
    timeout_seconds: int = 10,
) -> httpx.AsyncClient:
    """Create an httpx.AsyncClient with proper timeout and optional auth."""
    headers: dict[str, str] = {}
    if bearer_token:
        headers["Authorization"] = f"Bearer {bearer_token}"
    return httpx.AsyncClient(
        headers=headers,
        timeout=httpx.Timeout(
            connect=5.0,
            read=float(timeout_seconds),
            write=float(timeout_seconds),
            pool=5.0,
        ),
    )


# ---------------------------------------------------------------------------
# MCPRegistry — simple name→tool lookup
# ---------------------------------------------------------------------------

class MCPRegistry:
    """Dict-like registry that maps server names to MCPStreamableHTTPTool instances."""

    def __init__(self, tools: dict[str, MCPStreamableHTTPTool] | None = None) -> None:
        self._tools: dict[str, MCPStreamableHTTPTool] = dict(tools) if tools else {}

    def get(self, name: str) -> MCPStreamableHTTPTool | None:
        """Return the tool for *name*, or ``None`` if not registered."""
        return self._tools.get(name)

    def __getitem__(self, name: str) -> MCPStreamableHTTPTool:
        return self._tools[name]

    def __contains__(self, name: str) -> bool:
        return name in self._tools

    def names(self) -> list[str]:
        return list(self._tools.keys())

    def all(self) -> list[MCPStreamableHTTPTool]:
        """Return all registered tools as a flat list."""
        return list(self._tools.values())

    def __len__(self) -> int:
        return len(self._tools)

    def __repr__(self) -> str:
        return f"MCPRegistry({self.names()})"


# ---------------------------------------------------------------------------
# Builder functions
# ---------------------------------------------------------------------------

def build_mcp_registry(settings: Settings) -> MCPRegistry:
    """Build an MCPRegistry from ``settings.mcp_servers_list``."""
    timeout = settings.mcp_timeout_seconds
    tools: dict[str, MCPStreamableHTTPTool] = {}
    for srv in settings.mcp_servers_list:
        kwargs: dict[str, Any] = {
            "name": srv.name,
            "url": srv.url,
            "load_prompts": False,
            "request_timeout": timeout,
            "http_client": _build_httpx_client(
                bearer_token=srv.bearer_token,
                timeout_seconds=timeout,
            ),
        }
        tools[srv.name] = MCPStreamableHTTPTool(**kwargs)
        logger.info(
            "mcp_registry: registered server",
            name=srv.name,
            url=srv.url,
            request_timeout=timeout,
        )
    return MCPRegistry(tools)


def build_mcp_tools(settings: Settings) -> list[MCPStreamableHTTPTool]:
    """Build MCP tools from settings. Returns [] if no URL configured."""
    if not settings.mcp_azure_docs_url:
        return []
    timeout = settings.mcp_timeout_seconds
    kwargs: dict[str, Any] = {
        "name": "azure-docs MCP server",
        "url": settings.mcp_azure_docs_url,
        "load_prompts": False,
        "request_timeout": timeout,
        "http_client": _build_httpx_client(
            bearer_token=settings.mcp_azure_docs_bearer_token,
            timeout_seconds=timeout,
        ),
    }
    return [MCPStreamableHTTPTool(**kwargs)]


def build_noctua_mcp_tools(settings: Settings) -> list[MCPStreamableHTTPTool]:
    """Build MCP tools for the noctua-mcp-server (AKS diagnostics). Returns [] if no URL configured."""
    if not settings.mcp_noctua_url:
        return []
    timeout = settings.mcp_timeout_seconds
    kwargs: dict[str, Any] = {
        "name": "noctua-mcp-server",
        "url": settings.mcp_noctua_url,
        "load_prompts": False,
        "request_timeout": timeout,
        "http_client": _build_httpx_client(
            bearer_token=settings.mcp_noctua_bearer_token,
            timeout_seconds=timeout,
        ),
    }
    return [MCPStreamableHTTPTool(**kwargs)]


async def verify_mcp_connectivity(
    tools: list[MCPStreamableHTTPTool],
    settings: Settings | None = None,
) -> dict[str, bool]:
    """Verify each MCP server is reachable using a disposable probe connection.

    Creates a temporary ``MCPStreamableHTTPTool`` for each server to avoid
    disturbing the lifecycle state (session, locks, owner task) of the
    *real* tool instances that will later be used by the agent.

    When ``settings.mcp_skip_health_check`` is True the check is skipped entirely
    and every tool URL is marked reachable.
    """
    if settings is not None and settings.mcp_skip_health_check:
        logger.info("mcp_health_skipped", reason="mcp_skip_health_check=True")
        return {tool.url: True for tool in tools}

    timeout = settings.mcp_timeout_seconds if settings else 10
    results: dict[str, bool] = {}
    for tool in tools:
        # Build a throwaway probe — same URL/auth but independent lifecycle.
        probe_kwargs: dict[str, Any] = {
            "name": f"{tool.name}-probe",
            "url": tool.url,
            "load_prompts": False,
            "request_timeout": timeout,
        }
        if tool._httpx_client:
            probe_kwargs["http_client"] = httpx.AsyncClient(
                headers=dict(tool._httpx_client.headers),
                timeout=httpx.Timeout(connect=5.0, read=float(timeout), write=float(timeout), pool=5.0),
            )
        probe = MCPStreamableHTTPTool(**probe_kwargs)
        t0 = time.monotonic()
        try:
            async with probe:
                elapsed = time.monotonic() - t0
                tool_names = [f.name for f in probe.functions]
                logger.info(
                    "mcp_tools_available",
                    url=tool.url,
                    tools=tool_names,
                    elapsed_ms=round(elapsed * 1000),
                )
            results[tool.url] = True
        except Exception as exc:  # noqa: BLE001
            elapsed = time.monotonic() - t0
            results[tool.url] = False
            logger.warning(
                "mcp_health_fail",
                url=tool.url,
                error=type(exc).__name__,
                detail=str(exc),
                elapsed_ms=round(elapsed * 1000),
            )
    return results
