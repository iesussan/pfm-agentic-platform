"""Integration test AC10 — Auto-migrate failure marca health degraded (T2.13).

Cubre 3 escenarios para `lifespan.py` + 2 para `/health/readiness`:

1. auto_migrate=True + run_migrations OK
   → app.state.health["migration"] = {"ok": True, "detail": "applied"}
   → log info `event_code="bootstrap.migration_applied"`
2. auto_migrate=True + run_migrations raise
   → app.state.health["migration"] = {"ok": False, "detail": <sanitized>}
   → log critical `event_code="bootstrap.migration_failed"` con `exc_info=True`
   → readiness retorna 503 con "migration" en missing_critical (AC10)
3. auto_migrate=False
   → app.state.health["migration"] = {"ok": True, "detail": "skipped"}
   → log info `event_code="bootstrap.migration_skipped"`

Estrategia: monkeypatch `ensure_database_exists` y `run_migrations` para que no
necesitemos Postgres real. `_registry.startup` se reemplaza por `_fake_startup`
que inicializa `app.state.health = {}` (como el real) sin montar providers.

Referencias: spec.md §AC10, plan.md §9 H-2, H-2.4.
"""

from __future__ import annotations

from typing import Any

import pytest
import pytest_asyncio  # noqa: F401  (registra plugin para `async def test_*`)
import structlog
from fastapi import FastAPI
from fastapi.testclient import TestClient

from framework.core.bootstrap import lifespan as lifespan_module


@pytest.fixture
def _stub_settings_local_postgres(monkeypatch: pytest.MonkeyPatch) -> None:
    """Defaults: env=local (no fail-fast log_salt), storage=postgres habilitado
    para forzar el camino auto-migrate. Cada test ajusta `postgres_auto_migrate`
    o `backend` para los escenarios específicos."""
    from framework.config import get_settings

    settings = get_settings()
    monkeypatch.setattr(settings.app, "environment", "local")
    monkeypatch.setattr(settings.app, "log_salt", "test-pepper")
    monkeypatch.setattr(settings.storage, "backend", "postgres")
    monkeypatch.setattr(
        settings.storage,
        "postgres_dsn",
        "postgresql://miluca:milucalocal@localhost:5432/miluca",
    )


# ---------------------------------------------------------------------------
# T2.5 — lifespan migration health (matriz completa backend × auto_migrate)
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_migration_health_applied_when_run_migrations_succeeds(
    monkeypatch: pytest.MonkeyPatch,
    stub_lifespan_dependencies: None,
    _stub_settings_local_postgres: None,
) -> None:
    """Caso A: auto_migrate=True + run_migrations OK
    → health["migration"]={"ok": True, "detail": "applied"}
    → log `bootstrap.migration_applied`."""
    from framework.config import get_settings
    from framework.database import auto_migrate as am

    settings = get_settings()
    monkeypatch.setattr(settings.storage, "postgres_auto_migrate", True)

    calls: list[str] = []

    def _ok_ensure(_dsn: str) -> None:
        calls.append("ensure")

    def _ok_run(_dsn: str) -> None:
        calls.append("run")

    monkeypatch.setattr(am, "ensure_database_exists", _ok_ensure)
    monkeypatch.setattr(am, "run_migrations", _ok_run)

    fake_app = FastAPI()
    with structlog.testing.capture_logs() as captured:
        async with lifespan_module.lifespan(fake_app):
            health: dict[str, Any] = fake_app.state.health
            assert "migration" in health, (
                "AC10: lifespan debe registrar componente 'migration' "
                f"en app.state.health. Encontrado: {list(health)}"
            )
            assert health["migration"] == {"ok": True, "detail": "applied"}

    assert calls == ["ensure", "run"], (
        "auto-migrate debe invocar ensure_database_exists y run_migrations"
    )

    applied = [
        e for e in captured
        if e.get("event_code") == "bootstrap.migration_applied"
    ]
    assert len(applied) == 1, (
        f"Esperaba 1 log con event_code=bootstrap.migration_applied, "
        f"obtuve {len(applied)}. Captured: {captured}"
    )
    assert applied[0].get("log_level") in {"info", "warning"}


@pytest.mark.asyncio
async def test_migration_health_failed_when_run_migrations_raises(
    monkeypatch: pytest.MonkeyPatch,
    stub_lifespan_dependencies: None,
    _stub_settings_local_postgres: None,
) -> None:
    """Caso B: auto_migrate=True + run_migrations raise
    → health["migration"]={"ok": False, "detail": <sanitized>}
    → log critical `bootstrap.migration_failed` con exc_info=True."""
    from framework.config import get_settings
    from framework.database import auto_migrate as am

    settings = get_settings()
    monkeypatch.setattr(settings.storage, "postgres_auto_migrate", True)

    def _ok_ensure(_dsn: str) -> None:
        return None

    def _failing_run(_dsn: str) -> None:
        raise RuntimeError("alembic upgrade failed: schema drift detected")

    monkeypatch.setattr(am, "ensure_database_exists", _ok_ensure)
    monkeypatch.setattr(am, "run_migrations", _failing_run)

    fake_app = FastAPI()
    with structlog.testing.capture_logs() as captured:
        async with lifespan_module.lifespan(fake_app):
            health: dict[str, Any] = fake_app.state.health
            assert "migration" in health
            assert health["migration"]["ok"] is False, (
                "AC10: auto-migrate failure debe marcar migration.ok=False"
            )
            detail = health["migration"]["detail"]
            # GAP-P: detail expuesto via /health/readiness debe ser SOLO clase
            # del error, sin str(exc) que puede leak DSN/credenciales/PII.
            assert detail == "RuntimeError", (
                f"GAP-P: detail debe ser SOLO type(exc).__name__ para evitar leak. "
                f"Encontrado: {detail!r}"
            )
            assert "drift" not in detail.lower(), (
                f"GAP-P: mensaje original NO debe filtrarse a detail. "
                f"Encontrado: {detail!r}"
            )

    failed = [
        e for e in captured
        if e.get("event_code") == "bootstrap.migration_failed"
    ]
    assert len(failed) == 1, (
        f"Esperaba 1 log critical bootstrap.migration_failed, "
        f"obtuve {len(failed)}. Captured: {captured}"
    )
    record = failed[0]
    assert record.get("log_level") == "critical", (
        f"BUG-2: bootstrap.migration_failed debe ser CRITICAL "
        f"(es {record.get('log_level')!r})"
    )
    # GAP-R: dashboards/alerts consumen `error_type` — verificar que se emite.
    assert record.get("error_type") == "RuntimeError", (
        f"GAP-R: log bootstrap.migration_failed debe incluir field "
        f"error_type=type(exc).__name__. Encontrado: {record!r}"
    )
    # GAP-Q' (análogo GAP-M de PR 1): BUG-2 exige exc_info=True para que
    # el handler emita stacktrace. `capture_logs` captura el flag literal,
    # por lo que debemos asertar estrictamente `is True` (no `is not None`,
    # porque `False is not None == True`).
    assert record.get("exc_info") is True, (
        f"GAP-Q' (BUG-2): log critical bootstrap.migration_failed DEBE incluir "
        f"`exc_info=True` para emitir stacktrace. Encontrado: "
        f"exc_info={record.get('exc_info')!r}"
    )


@pytest.mark.asyncio
async def test_migration_health_failed_when_ensure_database_exists_raises(
    monkeypatch: pytest.MonkeyPatch,
    stub_lifespan_dependencies: None,
    _stub_settings_local_postgres: None,
) -> None:
    """GAP-V: cubre el OTRO punto de falla del bloque try (`ensure_database_exists`).

    Si `psycopg.OperationalError` o connection refused ocurren en
    `ensure_database_exists`, debe ir al mismo boundary `except` y producir
    `bootstrap.migration_failed`. Sin este test, alguien podría sin querer
    mover `ensure_database_exists` fuera del try o cambiar su scope sin que
    el suite avise."""
    from framework.config import get_settings
    from framework.database import auto_migrate as am

    settings = get_settings()
    monkeypatch.setattr(settings.storage, "postgres_auto_migrate", True)

    run_called: list[bool] = []

    def _failing_ensure(_dsn: str) -> None:
        raise ConnectionRefusedError("postgres unreachable at 127.0.0.1:5432")

    def _spy_run(_dsn: str) -> None:
        run_called.append(True)

    monkeypatch.setattr(am, "ensure_database_exists", _failing_ensure)
    monkeypatch.setattr(am, "run_migrations", _spy_run)

    fake_app = FastAPI()
    with structlog.testing.capture_logs() as captured:
        async with lifespan_module.lifespan(fake_app):
            health: dict[str, Any] = fake_app.state.health
            assert health["migration"]["ok"] is False
            assert health["migration"]["detail"] == "ConnectionRefusedError", (
                "GAP-P + GAP-V: detail debe ser SOLO clase del error "
                "(ensure_database_exists path)"
            )

    assert run_called == [], (
        "GAP-V: si ensure_database_exists raise, run_migrations NO debe invocarse"
    )

    failed = [
        e for e in captured
        if e.get("event_code") == "bootstrap.migration_failed"
    ]
    assert len(failed) == 1
    assert failed[0].get("error_type") == "ConnectionRefusedError"
    assert failed[0].get("exc_info") is True


@pytest.mark.asyncio
async def test_migration_health_skipped_when_auto_migrate_off(
    monkeypatch: pytest.MonkeyPatch,
    stub_lifespan_dependencies: None,
    _stub_settings_local_postgres: None,
) -> None:
    """Caso C: auto_migrate=False
    → health["migration"]={"ok": True, "detail": "skipped"}
    → log info `bootstrap.migration_skipped`."""
    from framework.config import get_settings
    from framework.database import auto_migrate as am

    settings = get_settings()
    monkeypatch.setattr(settings.storage, "postgres_auto_migrate", False)

    called: list[bool] = []

    def _should_not_be_called(_dsn: str) -> None:
        called.append(True)

    monkeypatch.setattr(am, "ensure_database_exists", _should_not_be_called)
    monkeypatch.setattr(am, "run_migrations", _should_not_be_called)

    fake_app = FastAPI()
    with structlog.testing.capture_logs() as captured:
        async with lifespan_module.lifespan(fake_app):
            health: dict[str, Any] = fake_app.state.health
            assert "migration" in health
            assert health["migration"] == {"ok": True, "detail": "skipped"}

    assert called == [], (
        "auto_migrate=False NO debe invocar ensure_database_exists/run_migrations"
    )

    skipped = [
        e for e in captured
        if e.get("event_code") == "bootstrap.migration_skipped"
    ]
    assert len(skipped) == 1, (
        f"Esperaba 1 log con event_code=bootstrap.migration_skipped, "
        f"obtuve {len(skipped)}. Captured: {captured}"
    )
    # GAP-R análogo para skipped: fields contextuales necesarios para dashboards.
    record = skipped[0]
    assert record.get("storage_backend") == "postgres", (
        f"Log bootstrap.migration_skipped debe incluir storage_backend. "
        f"Encontrado: {record!r}"
    )
    assert record.get("auto_migrate") is False, (
        f"Log bootstrap.migration_skipped debe incluir auto_migrate=False. "
        f"Encontrado: {record!r}"
    )


@pytest.mark.asyncio
async def test_migration_health_skipped_when_backend_is_file_even_with_auto_migrate_true(
    monkeypatch: pytest.MonkeyPatch,
    stub_lifespan_dependencies: None,
    _stub_settings_local_postgres: None,
) -> None:
    """GAP-O: combinación defensiva — si `backend != "postgres"` el branch
    auto-migrate NO debe ejecutarse, aunque `postgres_auto_migrate=True`.

    Regresión que esto detecta: si alguien refactoriza el condicional como
    `if postgres_auto_migrate:` (perdiendo el guard `backend == "postgres"`),
    `ensure_database_exists` correría contra un DSN nulo/vacío y crashearía.
    """
    from framework.config import get_settings
    from framework.database import auto_migrate as am

    settings = get_settings()
    monkeypatch.setattr(settings.storage, "backend", "file")
    monkeypatch.setattr(settings.storage, "postgres_auto_migrate", True)

    called: list[bool] = []

    def _should_not_be_called(_dsn: str) -> None:
        called.append(True)

    monkeypatch.setattr(am, "ensure_database_exists", _should_not_be_called)
    monkeypatch.setattr(am, "run_migrations", _should_not_be_called)

    fake_app = FastAPI()
    async with lifespan_module.lifespan(fake_app):
        health: dict[str, Any] = fake_app.state.health
        assert health["migration"] == {"ok": True, "detail": "skipped"}

    assert called == [], (
        "GAP-O: backend=file NO debe invocar auto-migrate aunque "
        "postgres_auto_migrate=True"
    )


@pytest.mark.asyncio
async def test_migration_health_skipped_when_backend_is_file_and_auto_migrate_false(
    monkeypatch: pytest.MonkeyPatch,
    stub_lifespan_dependencies: None,
    _stub_settings_local_postgres: None,
) -> None:
    """GAP-S: 4ta celda de la matriz {backend, auto_migrate} = {file, False}.

    Combinación trivial pero la spec exige cobertura completa: si alguien
    refactoriza el `else` branch para emitir un evento distinto basado en
    backend, esta combinación quedaría sin verificar."""
    from framework.config import get_settings
    from framework.database import auto_migrate as am

    settings = get_settings()
    monkeypatch.setattr(settings.storage, "backend", "file")
    monkeypatch.setattr(settings.storage, "postgres_auto_migrate", False)

    called: list[bool] = []

    def _should_not_be_called(_dsn: str) -> None:
        called.append(True)

    monkeypatch.setattr(am, "ensure_database_exists", _should_not_be_called)
    monkeypatch.setattr(am, "run_migrations", _should_not_be_called)

    fake_app = FastAPI()
    with structlog.testing.capture_logs() as captured:
        async with lifespan_module.lifespan(fake_app):
            health: dict[str, Any] = fake_app.state.health
            assert health["migration"] == {"ok": True, "detail": "skipped"}

    assert called == []
    skipped = [
        e for e in captured
        if e.get("event_code") == "bootstrap.migration_skipped"
    ]
    assert len(skipped) == 1
    assert skipped[0].get("storage_backend") == "file"
    assert skipped[0].get("auto_migrate") is False


# ---------------------------------------------------------------------------
# T2.6 — readiness incluye migration como critical
# ---------------------------------------------------------------------------


def _make_app_with_health(health: dict[str, dict[str, Any]]) -> FastAPI:
    """Construye una FastAPI mínima con health preseteado, sin lifespan,
    para testear health_router.readiness en aislamiento."""
    from framework.api.routers.health_router import router as health_router

    app = FastAPI()
    app.include_router(health_router)
    app.state.health = health
    return app


def test_readiness_503_when_migration_ok_false() -> None:
    """T2.6 + AC10: readiness debe retornar 503 si migration no está OK."""
    health = {
        "providers": {"ok": True},
        "foundry": {"ok": True},
        "blob": {"ok": True},
        "migration": {"ok": False, "detail": "schema drift"},
    }
    client = TestClient(_make_app_with_health(health))
    resp = client.get("/health/readiness")
    assert resp.status_code == 503, (
        f"Esperaba 503 cuando migration.ok=False, obtuve {resp.status_code}"
    )
    body = resp.json()
    assert "migration" in body.get("missing_critical", []), (
        f"AC10: 'migration' debe aparecer en missing_critical. Body: {body}"
    )


def test_readiness_200_when_all_critical_ok_including_migration() -> None:
    """T2.6: caso positivo — migration OK + resto OK → 200."""
    health = {
        "providers": {"ok": True},
        "foundry": {"ok": True},
        "blob": {"ok": True},
        "migration": {"ok": True, "detail": "applied"},
    }
    client = TestClient(_make_app_with_health(health))
    resp = client.get("/health/readiness")
    assert resp.status_code == 200
    assert resp.json()["status"] == "ready"


def test_readiness_503_when_migration_missing_from_health() -> None:
    """Defensivo: si la key 'migration' no existe (lifespan no la registró),
    readiness debe tratar el componente como NO OK (default False)."""
    health = {
        "providers": {"ok": True},
        "foundry": {"ok": True},
        "blob": {"ok": True},
        # NO migration key
    }
    client = TestClient(_make_app_with_health(health))
    resp = client.get("/health/readiness")
    assert resp.status_code == 503
    assert "migration" in resp.json().get("missing_critical", [])
