"""Centralised configuration for the Credicorp Workshop Agent.

All environment-variable reads happen here via ``pydantic-settings``.
Variables are loaded from the environment and optionally from a ``.env`` file.
The rest of the application imports ``get_settings()`` and works with an
immutable ``Settings`` instance.

If required variables are missing or invalid the process exits immediately
with an actionable diagnostic message (fail-fast).
"""

from __future__ import annotations

import json
import sys
from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import ValidationError, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class MCPServerConfig:
    """Simple value object for an MCP server entry."""

    __slots__ = ("name", "url", "bearer_token")

    def __init__(self, name: str, url: str, bearer_token: str = "") -> None:
        self.name = name
        self.url = url
        self.bearer_token = bearer_token

    def __repr__(self) -> str:
        return f"MCPServerConfig(name={self.name!r}, url={self.url!r})"


class Settings(BaseSettings):
    """Application settings — auto-loaded from environment / .env file."""

    model_config = SettingsConfigDict(
        env_file=Path(__file__).resolve().parent.parent / ".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
        frozen=True,
    )

    # -----------------------------------------------------------------------
    # Application identity
    # -----------------------------------------------------------------------
    app_title: str = "Credicorp Workshop API"
    app_version: str = "0.1.0"
    app_environment: Literal["dev", "stg", "prd"] = "dev"

    # -----------------------------------------------------------------------
    # Azure AD / OpenID Connect (for authenticating users to the API)
    # -----------------------------------------------------------------------
    app_client_id: str = ""
    tenant_id: str = ""

    # -----------------------------------------------------------------------
    # Microsoft Graph / Entra ID (identity verification assistant)
    # -----------------------------------------------------------------------
    graph_tenant_id: str = ""
    graph_client_id: str = ""
    graph_client_secret: str = ""
    entra_group_name: str = ""
    tfc_group_prefix: str = ""
    tfc_organization: str = ""
    # -----------------------------------------------------------------------
    # Azure AI / Foundry
    # -----------------------------------------------------------------------
    azure_ai_project_endpoint: str = ""
    azure_ai_model_deployment_name: str = "gpt-4o"

    # -----------------------------------------------------------------------
    # API Server
    # -----------------------------------------------------------------------
    api_host: str = "0.0.0.0"  # noqa: S104
    api_port: int = 8000
    cors_allowed_origins: str = "*"

    # -----------------------------------------------------------------------
    # Storage backend for history providers
    # -----------------------------------------------------------------------
    storage_backend: str = "file"  # "file" | "postgres" | "cosmos"
    storage_file_dir: str = "data"
    storage_postgres_dsn: str = ""
    postgres_database_auto_migrate: bool = False
    enabled_providers: str = "session,conversation,context"

    # -----------------------------------------------------------------------
    # MCP — Azure Documentation (optional)
    # -----------------------------------------------------------------------
    mcp_azure_docs_url: str = ""
    mcp_azure_docs_bearer_token: str = ""
    mcp_skip_health_check: bool = False

    # -----------------------------------------------------------------------
    # MCP — Noctua AKS Diagnostic Server (optional)
    # -----------------------------------------------------------------------
    mcp_noctua_url: str = ""
    mcp_noctua_bearer_token: str = ""

    # -----------------------------------------------------------------------
    # MCP — Declarative server list (JSON array)
    # Example: MCP_SERVERS='[{"name":"my-server","url":"https://...","bearer_token":"..."}]'  # noqa: ERA001
    # -----------------------------------------------------------------------
    mcp_servers: str = "[]"

    # -----------------------------------------------------------------------
    # MCP — Timeout (seconds) for tool invocations
    # -----------------------------------------------------------------------
    mcp_timeout_seconds: int = 10

    # -----------------------------------------------------------------------
    # Logging
    # -----------------------------------------------------------------------
    log_level: str = "INFO"

    # -----------------------------------------------------------------------
    # Redis (only needed when STORAGE_BACKEND=redis)
    # -----------------------------------------------------------------------
    redis_url: str = ""

    # -----------------------------------------------------------------------
    # Azure Cosmos DB (only needed when STORAGE_BACKEND=cosmos)
    # -----------------------------------------------------------------------
    cosmos_endpoint: str = ""
    cosmos_database: str = "cloudopsai"

    # -----------------------------------------------------------------------
    # Dynamic loading — agent factory & auth resolver
    # Format: "module.path:function_name"  # noqa: ERA001
    # -----------------------------------------------------------------------
    agent_factory: str = "assistants.aks_manager.agent:create_aks_manager"
    auth_resolver: str = "framework.api.auth:get_current_user"

    # -----------------------------------------------------------------------
    # Result widget mapping (JSON file path, relative to CWD)
    # -----------------------------------------------------------------------
    result_widgets_path: str = "result_widgets.json"

    # -----------------------------------------------------------------------
    # Compaction — sliding-window message compaction for long conversations
    # -----------------------------------------------------------------------
    compaction_enabled: bool = False
    compaction_keep_last_groups: int = 4


    # -----------------------------------------------------------------------
    # Validators
    # -----------------------------------------------------------------------
    @field_validator("app_title", "app_version")
    @classmethod
    def must_not_be_empty(cls, v: str, info) -> str:  # noqa: N805
        if not v.strip():
            msg = f"{info.field_name} must not be an empty string"
            raise ValueError(msg)
        return v

    # -----------------------------------------------------------------------
    # Derived properties
    # -----------------------------------------------------------------------
    @property
    def is_dev(self) -> bool:
        return self.app_environment == "dev"

    @property
    def cors_origins_list(self) -> list[str]:
        return [o.strip() for o in self.cors_allowed_origins.split(",") if o.strip()]

    @property
    def enabled_providers_list(self) -> list[str]:
        return [p.strip() for p in self.enabled_providers.split(",") if p.strip()]

    @property
    def mcp_servers_list(self) -> list[MCPServerConfig]:
        """Parse ``mcp_servers`` JSON string into a list of MCPServerConfig."""
        raw = json.loads(self.mcp_servers)
        return [
            MCPServerConfig(
                name=entry["name"],
                url=entry["url"],
                bearer_token=entry.get("bearer_token", ""),
            )
            for entry in raw
        ]

    @property
    def foundry_project_endpoint(self) -> str:
        return self.azure_ai_project_endpoint


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Return a cached ``Settings`` instance (loaded once per process).

    On validation failure the process exits with an actionable diagnostic
    message — fail-fast so the developer knows exactly what to fix.
    """
    try:
        return Settings()
    except ValidationError as exc:
        missing: list[str] = []
        invalid: list[str] = []
        for err in exc.errors():
            loc = ".".join(str(l) for l in err["loc"])  # noqa: E741
            if err["type"] == "missing":
                missing.append(loc)
            else:
                invalid.append(f"{loc}: {err['msg']}")

        print("\nConfiguration error — cannot start the application.\n", file=sys.stderr)  # noqa: T201
        if missing:
            print("Missing env vars (add to .env or environment):", file=sys.stderr)  # noqa: T201
            for name in missing:
                print(f"  • {name}", file=sys.stderr)  # noqa: T201
        if invalid:
            if missing:
                print(file=sys.stderr)  # noqa: T201
            print("Invalid values:", file=sys.stderr)  # noqa: T201
            for detail in invalid:
                print(f"  • {detail}", file=sys.stderr)  # noqa: T201
        print(file=sys.stderr)  # noqa: T201
        sys.exit(1)
    return Settings()
