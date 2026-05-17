"""Auto-migration: create database and apply Alembic migrations programmatically.

These functions run **synchronously** and are designed to execute during the
FastAPI lifespan, *before* the async event loop starts serving requests.

Usage from lifespan::

    from framework.database.auto_migrate import ensure_database_exists, run_migrations

    if settings.storage_backend == "postgres" and settings.postgres_database_auto_migrate:
        ensure_database_exists(settings.storage_postgres_dsn)
        run_migrations(settings.storage_postgres_dsn)
"""

from __future__ import annotations

import os
import re
from pathlib import Path

import structlog

logger = structlog.get_logger()

# Alembic config lives at aks-agent/alembic.ini
_ALEMBIC_INI = Path(__file__).resolve().parent.parent.parent.parent / "alembic.ini"


def _parse_db_name(dsn: str) -> tuple[str, str]:
    """Extract database name and build a maintenance DSN (pointing to ``postgres``).

    Returns:
        (db_name, maintenance_dsn)

    Raises:
        ValueError: If the DSN is empty or unparseable.
    """
    if not dsn or not dsn.strip():
        raise ValueError(
            "STORAGE_POSTGRES_DSN is empty — cannot auto-migrate. "
            "Set the variable or disable POSTGRES_DATABASE_AUTO_MIGRATE."
        )

    match = re.match(r"^(postgresql://[^/]+)/([^?]+)(.*)?$", dsn)
    if not match:
        raise ValueError(f"Cannot parse database name from DSN: {dsn!r}")

    base, db_name, params = match.group(1), match.group(2), match.group(3) or ""
    maintenance_dsn = f"{base}/postgres{params}"
    return db_name, maintenance_dsn


def ensure_database_exists(dsn: str) -> None:
    """Create the target PostgreSQL database if it does not exist.

    Connects to the ``postgres`` maintenance database to check and create.
    """
    import psycopg

    db_name, maintenance_dsn = _parse_db_name(dsn)

    logger.info("auto-migrate: creating database if needed", database=db_name)

    with psycopg.connect(maintenance_dsn, autocommit=True) as conn:
        with conn.cursor() as cur:
            cur.execute(
                "SELECT 1 FROM pg_database WHERE datname = %s",
                (db_name,),
            )
            if cur.fetchone():
                logger.info("auto-migrate: database already exists", database=db_name)
                return

            cur.execute(f'CREATE DATABASE "{db_name}"')  # noqa: S608
            logger.info("auto-migrate: database created", database=db_name)


def run_migrations(dsn: str) -> None:
    """Apply pending Alembic migrations (``upgrade head``).

    The Alembic ``env.py`` reads ``STORAGE_POSTGRES_DSN`` from the environment,
    so we ensure it is set before invoking.
    """
    from alembic import command
    from alembic.config import Config

    if not _ALEMBIC_INI.exists():
        raise FileNotFoundError(
            f"alembic.ini not found at {_ALEMBIC_INI}. "
            "Ensure the working directory is correct."
        )

    os.environ["STORAGE_POSTGRES_DSN"] = dsn

    logger.info("auto-migrate: running alembic upgrade head")
    alembic_cfg = Config(str(_ALEMBIC_INI))
    # Resolve script_location to absolute path so it works regardless of CWD
    alembic_cfg.set_main_option(
        "script_location",
        str(_ALEMBIC_INI.parent / "alembic"),
    )
    command.upgrade(alembic_cfg, "head")
    logger.info("auto-migrate: complete")
