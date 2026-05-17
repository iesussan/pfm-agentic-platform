"""Alembic environment configuration.

Reads the database URL from the ``STORAGE_POSTGRES_DSN`` environment variable
so that migrations stay decoupled from the application's ``framework.config``
module.
"""

from __future__ import annotations

import os
import re
from logging.config import fileConfig

from alembic import context
from dotenv import load_dotenv
from sqlalchemy import engine_from_config, pool

# Load .env from src/ so local dev works without exporting vars
_env_path = os.path.join(os.path.dirname(__file__), "..", "src", ".env")
load_dotenv(_env_path)

config = context.config

if config.config_file_name is not None:
    fileConfig(config.config_file_name)

target_metadata = None


def _get_url() -> str:
    """Return the SQLAlchemy-compatible database URL.

    psycopg v3 uses ``postgresql+psycopg://`` as the SQLAlchemy dialect.
    If the env var uses the plain ``postgresql://`` scheme we rewrite it.
    """
    dsn = os.environ.get("STORAGE_POSTGRES_DSN", "")
    if not dsn:
        raise RuntimeError(
            "STORAGE_POSTGRES_DSN is not set. "
            "Export it or add it to src/.env before running Alembic."
        )
    # Ensure SQLAlchemy uses psycopg v3 driver
    return re.sub(r"^postgresql://", "postgresql+psycopg://", dsn)


def run_migrations_offline() -> None:
    """Run migrations in 'offline' mode (emit SQL without connecting)."""
    url = _get_url()
    context.configure(
        url=url,
        target_metadata=target_metadata,
        literal_binds=True,
        dialect_opts={"paramstyle": "named"},
    )
    with context.begin_transaction():
        context.run_migrations()


def run_migrations_online() -> None:
    """Run migrations in 'online' mode (connect to the database)."""
    configuration = config.get_section(config.config_ini_section, {})
    configuration["sqlalchemy.url"] = _get_url()

    connectable = engine_from_config(
        configuration,
        prefix="sqlalchemy.",
        poolclass=pool.NullPool,
    )

    with connectable.connect() as connection:
        context.configure(connection=connection, target_metadata=target_metadata)
        with context.begin_transaction():
            context.run_migrations()


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
