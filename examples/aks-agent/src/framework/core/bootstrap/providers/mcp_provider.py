"""MCPProvider — MCP tool discovery and health-check lifecycle."""

from __future__ import annotations

from framework.config import get_settings
from framework.core.bootstrap.base import BaseProvider, HealthResult
from framework.utils.logging import get_logger
from framework.utils.mcp import MCPRegistry

logger = get_logger()


class MCPProvider(BaseProvider):
    name = "mcp_tools"

    def __init__(self) -> None:
        self._tools: list = []
        self._registry: MCPRegistry = MCPRegistry()

    async def startup(self) -> HealthResult:
        from framework.utils.mcp import build_mcp_registry, build_mcp_tools, verify_mcp_connectivity

        settings = get_settings()

        # --- legacy tools from individual env vars -----------------------
        self._tools = build_mcp_tools(settings)

        # --- new config-driven registry ----------------------------------
        self._registry = build_mcp_registry(settings)

        all_tools = self._tools + self._registry.all()

        if not all_tools:
            return HealthResult(ok=True, detail="no MCP tools configured", extra={"count": 0})

        results = await verify_mcp_connectivity(all_tools, settings=settings)
        failed = [url for url, ok in results.items() if not ok]
        if failed:
            logger.warning("mcp: health check failed — tools disabled", failed=failed)
            self._tools = []
            self._registry = MCPRegistry()
            return HealthResult(ok=True, detail="tools disabled after health-check failure", extra={"count": 0, "failed": failed})

        return HealthResult(
            ok=True,
            detail="all tools healthy",
            extra={"count": len(all_tools), "registry_servers": self._registry.names()},
        )

    async def shutdown(self) -> None:
        # Close active MCP connections to release sessions and transports.
        for tool in self._tools + self._registry.all():
            try:
                if tool.is_connected:
                    await tool.close()
            except Exception as exc:
                logger.warning("mcp: error closing tool", name=tool.name, error=str(exc))
        self._tools = []
        self._registry = MCPRegistry()

    def mount(self, state) -> None:
        state.mcp_tools = self._tools
        state.mcp_registry = self._registry
