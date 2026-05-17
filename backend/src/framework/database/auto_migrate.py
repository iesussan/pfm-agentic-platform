"""Auto-migration: crea database + aplica alembic migrations programáticamente.

Estas funciones corren **síncronas** y se ejecutan durante el FastAPI lifespan,
*antes* de que el event loop empiece a servir requests.
"""

from __future__ import annotations

import os
import re
from pathlib import Path

from framework.utils.logging import get_logger

logger = get_logger()

# Alembic config vive en backend/alembic.ini (parent of src/)
_ALEMBIC_INI = Path(__file__).resolve().parent.parent.parent.parent / "alembic.ini"


def _parse_db_name(dsn: str) -> tuple[str, str]:
    """Extrae nombre de DB y construye DSN de mantenimiento (apuntando a `postgres`)."""
    if not dsn or not dsn.strip():
        raise ValueError(
            "storage.postgres_dsn está vacío — no se puede auto-migrate. "
            "Set storage.postgres_dsn en config TOML o desactiva storage.postgres_auto_migrate."
        )

    match = re.match(r"^(postgresql://[^/]+)/([^?]+)(.*)?$", dsn)
    if not match:
        raise ValueError(f"No se puede parsear nombre de DB del DSN: {dsn!r}")

    base, db_name, params = match.group(1), match.group(2), match.group(3) or ""
    maintenance_dsn = f"{base}/postgres{params}"
    return db_name, maintenance_dsn


def ensure_database_exists(dsn: str) -> None:
    """Crea la base de datos PostgreSQL si no existe."""
    import psycopg

    db_name, maintenance_dsn = _parse_db_name(dsn)

    logger.info("auto-migrate: ensuring database exists", database=db_name)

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
    """Aplica migraciones Alembic pendientes (`upgrade head`)."""
    if not _ALEMBIC_INI.exists():
        logger.warning(
            "auto-migrate: alembic.ini no encontrado — skip migrations",
            path=str(_ALEMBIC_INI),
        )
        return

    from alembic import command
    from alembic.config import Config

    os.environ["MILUCA_STORAGE__POSTGRES_DSN"] = dsn

    logger.info("auto-migrate: running alembic upgrade head")
    alembic_cfg = Config(str(_ALEMBIC_INI))
    alembic_cfg.set_main_option(
        "script_location",
        str(_ALEMBIC_INI.parent / "alembic"),
    )
    command.upgrade(alembic_cfg, "head")
    logger.info("auto-migrate: complete")
