"""Integration test AC14 — `log_salt` enforcement en startup (T2.14).

Cubre:
- prod + log_salt="" → ConfigError raised + log critical `pii.log_salt_missing_prod`
- prod + log_salt="xyz" → no raise, no warning
- dev / local + log_salt="" → no raise, warning `pii.salt_missing` una vez por
  proceso (delegado a `warn_if_salt_missing`)

La función bajo prueba es `framework.core.bootstrap.lifespan.enforce_log_salt_or_raise`
(función pura, sin tocar FastAPI app — el cableado en el lifespan se valida
implícitamente porque la importación + invocación viven en el mismo módulo).
"""

from __future__ import annotations

import pytest
import pytest_asyncio  # noqa: F401  (registra plugin para `async def test_*`)
import structlog
from fastapi import FastAPI

from framework.core.bootstrap import lifespan as lifespan_module
from framework.core.bootstrap.lifespan import enforce_log_salt_or_raise
from framework.errors import ConfigError, ProgrammerError
from framework.utils import pii


@pytest.fixture(autouse=True)
def _reset_salt_warning_sentinel() -> None:
    pii._SALT_WARNING_EMITTED.clear()
    yield
    pii._SALT_WARNING_EMITTED.clear()


def test_prod_with_empty_salt_raises_config_error() -> None:
    with structlog.testing.capture_logs() as captured:
        with pytest.raises(ConfigError) as excinfo:
            enforce_log_salt_or_raise(environment="prod", log_salt="")

    assert "log_salt" in str(excinfo.value).lower()
    assert isinstance(excinfo.value, ProgrammerError)  # MRO check
    criticals = [
        e for e in captured
        if e.get("log_level") == "critical"
        and e.get("event_code") == "pii.log_salt_missing_prod"
    ]
    assert len(criticals) == 1, (
        f"Esperaba 1 log critical pii.log_salt_missing_prod, "
        f"obtuve {len(criticals)}. Captured: {captured}"
    )


def test_prod_with_salt_does_not_raise() -> None:
    with structlog.testing.capture_logs() as captured:
        enforce_log_salt_or_raise(environment="prod", log_salt="some-32-byte-pepper")

    assert all(
        e.get("event_code") != "pii.log_salt_missing_prod" for e in captured
    ), f"No debe emitir critical en prod con salt presente. Captured: {captured}"


def test_local_with_empty_salt_does_not_raise_and_warns_once() -> None:
    with structlog.testing.capture_logs() as captured:
        # 3 invocaciones, debe emitir warning solo 1 vez
        enforce_log_salt_or_raise(environment="local", log_salt="")
        enforce_log_salt_or_raise(environment="local", log_salt="")
        enforce_log_salt_or_raise(environment="local", log_salt="")

    warnings = [
        e for e in captured
        if e.get("log_level") == "warning" and e.get("event_code") == "pii.salt_missing"
    ]
    assert len(warnings) == 1, (
        f"Esperaba 1 warning pii.salt_missing, obtuve {len(warnings)}. Captured: {captured}"
    )


def test_dev_with_empty_salt_does_not_raise_and_warns_once() -> None:
    with structlog.testing.capture_logs() as captured:
        enforce_log_salt_or_raise(environment="dev", log_salt="")

    warnings = [
        e for e in captured
        if e.get("log_level") == "warning" and e.get("event_code") == "pii.salt_missing"
    ]
    assert len(warnings) == 1


def test_local_with_salt_does_not_raise_and_no_warning() -> None:
    with structlog.testing.capture_logs() as captured:
        enforce_log_salt_or_raise(environment="local", log_salt="dev-pepper")

    warnings = [
        e for e in captured
        if e.get("event_code") in {"pii.salt_missing", "pii.log_salt_missing_prod"}
    ]
    assert warnings == []


def test_prod_critical_log_does_not_leak_salt_value() -> None:
    """Defensivo: aunque salt está vacío, futuras refactorizaciones no deben
    incluir el valor del salt en el log de critical (sería inútil pero
    contaminante si alguien lo cambia)."""
    with structlog.testing.capture_logs() as captured:
        with pytest.raises(ConfigError):
            enforce_log_salt_or_raise(environment="prod", log_salt="")

    for entry in captured:
        for k, v in entry.items():
            if isinstance(v, str) and k != "event_code":
                assert "log_salt=" not in v


# ---------------------------------------------------------------------------
# GAP-N: wiring integration — validar que `lifespan` invoca
# `enforce_log_salt_or_raise` ANTES de cualquier provider startup.
# Si alguien borra esa línea del lifespan, los tests de la función pura
# siguen verdes pero el comportamiento se rompe en producción.
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_lifespan_aborts_before_providers_when_prod_and_empty_salt(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Wiring real: si `enforce_log_salt_or_raise` no se invoca ANTES de
    `_registry.startup`, este test detecta la regresión.

    Estrategia: monkeypatch `_registry.startup` para que registre un side-effect.
    Si la validación de log_salt no aborta antes, `_registry.startup` se invoca
    y `provider_started` queda en True → test falla.
    """
    from framework.config import get_settings

    settings = get_settings()
    monkeypatch.setattr(settings.app, "environment", "prod")
    monkeypatch.setattr(settings.app, "log_salt", "")

    provider_started: list[bool] = []

    async def _fake_startup(_app: FastAPI) -> None:
        provider_started.append(True)

    monkeypatch.setattr(lifespan_module._registry, "startup", _fake_startup)

    fake_app = FastAPI()
    with pytest.raises(ConfigError) as excinfo:
        async with lifespan_module.lifespan(fake_app):
            pass

    assert "log_salt" in str(excinfo.value).lower()
    assert provider_started == [], (
        "Regresión de wiring AC14: `_registry.startup` fue invocado antes "
        "de que `enforce_log_salt_or_raise` abortara el startup. "
        "Revisa `lifespan.py` — la llamada a `enforce_log_salt_or_raise` "
        "debe ocurrir ANTES de `await _registry.startup(_app)`."
    )


@pytest.mark.asyncio
async def test_lifespan_proceeds_to_providers_when_prod_and_salt_present(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Caso positivo del wiring: con salt presente en prod, el startup
    procede hasta `_registry.startup`. Stubbeamos providers + shutdown
    para no necesitar Azure/Postgres real.
    """
    from framework.config import get_settings

    settings = get_settings()
    monkeypatch.setattr(settings.app, "environment", "prod")
    monkeypatch.setattr(settings.app, "log_salt", "valid-pepper-32-bytes")
    # Auto-migrate puede fallar si Postgres no está; lo desactivamos.
    monkeypatch.setattr(settings.storage, "postgres_auto_migrate", False)

    provider_started: list[bool] = []
    provider_stopped: list[bool] = []

    async def _fake_startup(_app: FastAPI) -> None:
        # Replica contrato real de BootRegistry.startup: inicializa state.health
        # (necesario porque lifespan ahora publica migration health post-startup).
        _app.state.health = {}
        _app.state.ready = False
        provider_started.append(True)

    async def _fake_shutdown(_app: FastAPI) -> None:
        provider_stopped.append(True)

    monkeypatch.setattr(lifespan_module._registry, "startup", _fake_startup)
    monkeypatch.setattr(lifespan_module._registry, "shutdown", _fake_shutdown)
    # `log_mounted_features` se importa dinámicamente; lo neutralizamos.
    import framework.api.server as server_module

    monkeypatch.setattr(server_module, "log_mounted_features", lambda _a: None)

    fake_app = FastAPI()
    async with lifespan_module.lifespan(fake_app):
        # Aquí estamos "dentro" del lifespan después del startup.
        assert provider_started == [True], (
            "Wiring AC14 (caso positivo): con salt válido en prod, "
            "`_registry.startup` debió invocarse."
        )

    assert provider_stopped == [True]
