"""Bootstrap script: create the PostgreSQL database if it does not exist.

Usage:
    cd aks-agent
    uv run python scripts/bootstrap_db.py

Reads STORAGE_POSTGRES_DSN from environment (or .env via dotenv).
"""

from __future__ import annotations

import os
import re
import sys
from pathlib import Path

from dotenv import load_dotenv

# Load .env from src/ (same resolution the app uses)
_env_path = Path(__file__).resolve().parent.parent / "src" / ".env"
load_dotenv(_env_path)


def _parse_db_name(dsn: str) -> tuple[str, str]:
    """Extract database name and build a DSN pointing to the ``postgres`` db.

    Returns:
        (db_name, maintenance_dsn) where *maintenance_dsn* connects to the
        default ``postgres`` database on the same server.

    Raises:
        ValueError: If the DSN is empty or the database name cannot be parsed.
    """
    if not dsn or not dsn.strip():
        raise ValueError(
            "STORAGE_POSTGRES_DSN is empty. "
            "Set it in .env or as an environment variable before running bootstrap."
        )

    match = re.match(r"^(postgresql://[^/]+)/([^?]+)(.*)?$", dsn)
    if not match:
        raise ValueError(f"Cannot parse database name from DSN: {dsn!r}")

    base, db_name, params = match.group(1), match.group(2), match.group(3) or ""
    maintenance_dsn = f"{base}/postgres{params}"
    return db_name, maintenance_dsn


def ensure_database_exists(dsn: str) -> None:
    """Create the target database if it does not already exist.

    Connects to the ``postgres`` maintenance database on the same server,
    checks for the target database, and issues ``CREATE DATABASE`` when needed.
    """
    import psycopg

    db_name, maintenance_dsn = _parse_db_name(dsn)

    with psycopg.connect(maintenance_dsn, autocommit=True) as conn:
        with conn.cursor() as cur:
            cur.execute(
                "SELECT 1 FROM pg_database WHERE datname = %s",
                (db_name,),
            )
            if cur.fetchone():
                print(f'database "{db_name}" already exists, skipping')
                return

            cur.execute(f'CREATE DATABASE "{db_name}"')  # noqa: S608
            print(f'database "{db_name}" created')


def main() -> None:
    dsn = os.environ.get("STORAGE_POSTGRES_DSN", "")
    try:
        ensure_database_exists(dsn)
    except ValueError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        sys.exit(1)
    except Exception as exc:
        print(f"ERROR: Failed to connect to PostgreSQL: {exc}", file=sys.stderr)
        sys.exit(1)


if __name__ == "__main__":
    main()
