"""T2.9 — test_resolver classification: eliminar RuntimeError, alinear con framework taxonomy.

Spec D6 (FEATURES/observability-and-error-handling/spec.md:900):
    "RuntimeError('test_resolver upsert returned no row') → DataCorruptionError."

Tasks.md T2.9 criterio:
    "grep verifica que no queda RuntimeError( en ese archivo."

Eso implica eliminar las TRES instancias de RuntimeError en framework/auth/test_resolver.py:

| Línea | Caso                                       | Clase target                  | HTTP via _STATUS_MAP |
|-------|--------------------------------------------|-------------------------------|----------------------|
| 81    | Import-time guard env=prod (L3 ADR-003)   | ConfigError (ProgrammerError) | 500 (rare path)      |
| 166   | Request-time: postgres_dsn vacío           | ConfigError (ProgrammerError) | 500                  |
| 193   | Upsert RETURNING None (estado inesperado) | DataCorruptionError           | 409                  |

D6 + DataCorruptionError docstring (framework/errors.py:80) son coherentes:
    "Ejemplo: upsert que debía retornar fila no retorna ninguna"
EXACTLY el caso de línea 193.

Mutation tests:
- M1: si línea 81 → BaseException genérica → bootstrap silencioso en prod (riesgo seguridad).
- M2: si línea 166 → silencioso → endpoint cae sin causa visible.
- M3: si línea 193 → ProgrammerError → HTTP 500 (no 409); MRO permite distinguir
       config bugs (500) de inconsistencia transient de datos (409 retry-once).
"""

from __future__ import annotations

import importlib
import sys
from unittest.mock import MagicMock, patch

import pytest

from framework.errors import (
    AppError,
    ConfigError,
    DataCorruptionError,
    ProgrammerError,
)


# ---------------------------------------------------------------------------
# T2.9.1 — Import-time prod guard usa ConfigError, no RuntimeError
# ---------------------------------------------------------------------------
class TestProdGuardClassification:
    def test_prod_guard_raises_config_error_not_runtime_error(self) -> None:
        """T2.9 M1: en prod, el guard debe levantar ConfigError (ProgrammerError MRO)."""
        sys.modules.pop("framework.auth.test_resolver", None)

        fake_settings = MagicMock()
        fake_settings.app.environment = "prod"

        with patch("framework.config.get_settings", return_value=fake_settings):
            with pytest.raises(ConfigError, match="test_resolver loaded in prod"):
                importlib.import_module("framework.auth.test_resolver")

        sys.modules.pop("framework.auth.test_resolver", None)

    def test_prod_guard_error_inherits_programmer_error(self) -> None:
        """ConfigError debe heredar ProgrammerError para mapeo HTTP 500 si llega al handler."""
        sys.modules.pop("framework.auth.test_resolver", None)

        fake_settings = MagicMock()
        fake_settings.app.environment = "prod"

        with patch("framework.config.get_settings", return_value=fake_settings):
            with pytest.raises(ProgrammerError):
                importlib.import_module("framework.auth.test_resolver")

        sys.modules.pop("framework.auth.test_resolver", None)


# ---------------------------------------------------------------------------
# T2.9.2 — _upsert_test_user requiere postgres_dsn (ConfigError)
# ---------------------------------------------------------------------------
class TestPostgresDsnFailFast:
    def test_upsert_raises_config_error_when_dsn_missing(self) -> None:
        """T2.9 M2: dsn vacío → ConfigError, no RuntimeError."""
        # Re-import después de que tests anteriores hayan podido eliminar el módulo
        # del sys.modules (TestProdGuardClassification). Garantiza que `tr` apunte
        # al módulo vigente sobre el que aplicamos `patch`.
        sys.modules.pop("framework.auth.test_resolver", None)
        import framework.auth.test_resolver as tr  # noqa: PLC0415

        fake_settings = MagicMock()
        fake_settings.storage.postgres_dsn = ""

        with patch.object(tr, "get_settings", return_value=fake_settings):
            with pytest.raises(ConfigError, match=r"\[storage\].postgres_dsn"):
                tr._upsert_test_user("sub-1", "test@example.com", "Test User")

    def test_upsert_dsn_error_inherits_programmer_error(self) -> None:
        sys.modules.pop("framework.auth.test_resolver", None)
        import framework.auth.test_resolver as tr  # noqa: PLC0415

        fake_settings = MagicMock()
        fake_settings.storage.postgres_dsn = ""

        with patch.object(tr, "get_settings", return_value=fake_settings):
            with pytest.raises(ProgrammerError):
                tr._upsert_test_user("sub-1", "test@example.com", "Test User")


# ---------------------------------------------------------------------------
# T2.9.3 — Upsert RETURNING None → DataCorruptionError (D6 literal)
# ---------------------------------------------------------------------------
class TestUpsertReturningNone:
    def test_upsert_raises_data_corruption_when_returning_none(self) -> None:
        """T2.9 M3 + D6 literal: row=None → DataCorruptionError (HTTP 409)."""
        sys.modules.pop("framework.auth.test_resolver", None)
        import framework.auth.test_resolver as tr  # noqa: PLC0415

        fake_settings = MagicMock()
        fake_settings.storage.postgres_dsn = "postgresql://fake/db"

        fake_cursor = MagicMock()
        fake_cursor.fetchone.return_value = None
        fake_cursor.__enter__ = MagicMock(return_value=fake_cursor)
        fake_cursor.__exit__ = MagicMock(return_value=False)

        fake_conn = MagicMock()
        fake_conn.cursor.return_value = fake_cursor
        fake_conn.__enter__ = MagicMock(return_value=fake_conn)
        fake_conn.__exit__ = MagicMock(return_value=False)

        with patch.object(tr, "get_settings", return_value=fake_settings), \
             patch.object(tr.psycopg, "connect", return_value=fake_conn):
            with pytest.raises(DataCorruptionError, match="upsert returned no row"):
                tr._upsert_test_user("sub-1", "test@example.com", "Test User")

    def test_upsert_data_corruption_inherits_app_error(self) -> None:
        """Smoke MRO: DataCorruptionError es AppError → handler global lo procesa."""
        exc = DataCorruptionError("test_resolver upsert returned no row")
        assert isinstance(exc, AppError)
        assert exc.error_code == "data.corruption"


# ---------------------------------------------------------------------------
# T2.9.4 — Grep guard: no quedan RuntimeError( en el módulo (criterio tasks.md)
# ---------------------------------------------------------------------------
def test_no_runtime_error_remaining_in_test_resolver_module() -> None:
    """tasks.md T2.9 criterio explícito: 'grep verifica que no queda RuntimeError(' en ese archivo."""
    import inspect

    sys.modules.pop("framework.auth.test_resolver", None)
    from framework.auth import test_resolver as tr  # noqa: PLC0415

    src = inspect.getsource(tr)
    forbidden_patterns = [
        "raise RuntimeError(",
        "raise RuntimeError ",
        "= RuntimeError(",
    ]
    for pat in forbidden_patterns:
        assert pat not in src, (
            f"T2.9: '{pat}' aún presente en framework/auth/test_resolver.py — "
            "debe usarse ConfigError/DataCorruptionError según D6."
        )
