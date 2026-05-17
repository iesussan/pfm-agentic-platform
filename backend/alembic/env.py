"""Alembic environment — lee DSN desde Settings (TOML / env) en lugar de alembic.ini."""

from __future__ import annotations

import os
import sys
from logging.config import fileConfig
from pathlib import Path

from alembic import context
from sqlalchemy import engine_from_config, pool

# Add backend/src to sys.path so we can import framework.config
_BACKEND_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(_BACKEND_ROOT / "src"))

config = context.config

if config.config_file_name is not None:
    fileConfig(config.config_file_name)

# Resolve DSN: env override > settings TOML
_DSN = os.getenv("MILUCA_STORAGE__POSTGRES_DSN")
if not _DSN:
    try:
        from framework.config import get_settings  # type: ignore

        _DSN = get_settings().storage.postgres_dsn
    except Exception as exc:  # noqa: BLE001
        raise RuntimeError(
            f"No se puede obtener postgres_dsn: {exc}. "
            "Set MILUCA_STORAGE__POSTGRES_DSN o asegura que config/local.toml exista."
        ) from exc

config.set_main_option("sqlalchemy.url", _DSN)

# target_metadata se llena cuando agreguemos modelos SQLAlchemy declarativos.
# En miluca usamos psycopg directo + alembic migrations escritas a mano (no autogenerate).
target_metadata = None


def run_migrations_offline() -> None:
    url = config.get_main_option("sqlalchemy.url")
    context.configure(
        url=url,
        target_metadata=target_metadata,
        literal_binds=True,
        dialect_opts={"paramstyle": "named"},
    )

    with context.begin_transaction():
        context.run_migrations()


def run_migrations_online() -> None:
    connectable = engine_from_config(
        config.get_section(config.config_ini_section) or {},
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
