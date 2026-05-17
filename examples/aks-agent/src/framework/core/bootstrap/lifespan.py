"""Thin lifespan handler — delegates to BootRegistry.

Adding a new resource to the application requires only:
1. Create a provider in ``core/bootstrap/providers/``
2. Add it to the ``_registry`` list below

No health checks, routes, or dependency code need to change.
"""

from __future__ import annotations

import os
from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI

from framework.config import get_settings
from framework.core.bootstrap.providers.agent_provider import AgentProvider
from framework.core.bootstrap.providers.credential_provider import CredentialProvider
from framework.core.bootstrap.providers.mcp_provider import MCPProvider
from framework.core.bootstrap.providers.storage_provider import StorageProvider
from framework.core.bootstrap.registry import BootRegistry, ProviderStartupError
from framework.utils.logging import configure_logging, get_logger
from framework.widget_registry import WidgetRegistry

logger = get_logger()

_registry = BootRegistry(
    providers=[
        CredentialProvider(),
        StorageProvider(),
        MCPProvider(),
        AgentProvider(),
    ],
    fail_fast=True,
)


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncGenerator[None, None]:
    # Safe defaults — before any provider runs
    app.state.mcp_tools = []
    app.state.mcp_registry = None
    app.state.providers = None
    app.state.credential = None
    app.state.client = None
    app.state.agent_factory = None
    app.state.widget_registry = WidgetRegistry()

    settings = get_settings()
    configure_logging(settings.log_level, settings.app_environment)

    # Auto-migrate: create database + apply Alembic migrations when enabled
    if settings.storage_backend == "postgres" and settings.postgres_database_auto_migrate:
        from framework.database.auto_migrate import ensure_database_exists, run_migrations

        ensure_database_exists(settings.storage_postgres_dsn)
        run_migrations(settings.storage_postgres_dsn)

    # Load result-widget mapping from external JSON (resolve relative to src/)
    _src_dir = Path(__file__).resolve().parent.parent.parent.parent
    app.state.widget_registry = WidgetRegistry.from_file(_src_dir / settings.result_widgets_path)

    try:
        await _registry.startup(app)
    except ProviderStartupError as exc:
        logger.critical(
            "bootstrap: startup aborted",
            provider=exc.provider_name,
            detail=exc.detail,
        )
        os._exit(1)

    logger.info("bootstrap: startup complete")
    yield
    await _registry.shutdown(app)
    logger.info("bootstrap: shutdown complete")
