"""Test BUG-2 fix — verifica que `_app_error_handler` emite el log level
correcto por tipo, no por status code.

Background: la versión inicial usaba `if isinstance(exc, ProgrammerError) or
status >= 500: critical`, lo que hacía que TransientError (503) emitiera
critical+exc_info para cada timeout esperado.
"""

from __future__ import annotations

import logging
from collections.abc import Generator

import pytest
import structlog
from fastapi import FastAPI
from starlette.testclient import TestClient

from framework.api.error_handlers import register_error_handlers
from framework.api.middleware.request_id import RequestIdMiddleware
from framework.errors import (
    AppError,
    AuthProviderError,
    BusinessRuleError,
    DataCorruptionError,
    InvalidCredentialsError,
    ProgrammerError,
    TransientError,
)


@pytest.fixture(autouse=True)
def _configure_stdlib_logging() -> Generator[None, None, None]:
    # Caplog requiere que structlog escriba via stdlib logging. Re-configuramos
    # para asegurar que `event_code` aparece en records capturables.
    # Teardown: restaura la config canónica (`configure_logging` con ConsoleRenderer
    # + cache_logger_on_first_use=True) para no contaminar otros tests que
    # dependan de `structlog.testing.capture_logs` (e.g. test_pii).
    from framework.utils.logging import configure_logging

    structlog.configure(
        processors=[
            structlog.contextvars.merge_contextvars,
            structlog.processors.add_log_level,
            structlog.stdlib.render_to_log_kwargs,
        ],
        wrapper_class=structlog.stdlib.BoundLogger,
        logger_factory=structlog.stdlib.LoggerFactory(),
        cache_logger_on_first_use=False,
    )
    yield
    # Restaurar config canónica del proyecto post-test.
    structlog.reset_defaults()
    configure_logging(log_level="INFO", environment="local")


def _build_app() -> FastAPI:
    app = FastAPI()
    app.add_middleware(RequestIdMiddleware)
    register_error_handlers(app)

    @app.get("/raise/{kind}")
    def raise_kind(kind: str) -> None:
        mapping: dict[str, type[AppError]] = {
            "transient": TransientError,
            "auth-provider": AuthProviderError,
            "credentials": InvalidCredentialsError,
            "business": BusinessRuleError,
            "data": DataCorruptionError,
            "programmer": ProgrammerError,
        }
        raise mapping[kind]("test error")

    return app


_CLIENT = TestClient(_build_app(), raise_server_exceptions=False)


def _records_for(caplog: pytest.LogCaptureFixture, logger_substring: str) -> list[logging.LogRecord]:
    return [r for r in caplog.records if logger_substring in r.name]


def test_transient_error_logged_as_warning_not_critical(caplog: pytest.LogCaptureFixture) -> None:
    with caplog.at_level(logging.DEBUG, logger="framework.api.error_handlers"):
        resp = _CLIENT.get("/raise/transient")
    assert resp.status_code == 503

    recs = _records_for(caplog, "error_handlers")
    levels = {r.levelname for r in recs}
    assert "WARNING" in levels
    assert "CRITICAL" not in levels


def test_auth_provider_error_logged_as_warning(caplog: pytest.LogCaptureFixture) -> None:
    with caplog.at_level(logging.DEBUG, logger="framework.api.error_handlers"):
        resp = _CLIENT.get("/raise/auth-provider")
    assert resp.status_code == 503

    recs = _records_for(caplog, "error_handlers")
    levels = {r.levelname for r in recs}
    assert "WARNING" in levels
    assert "CRITICAL" not in levels


def test_invalid_credentials_logged_as_info(caplog: pytest.LogCaptureFixture) -> None:
    with caplog.at_level(logging.DEBUG, logger="framework.api.error_handlers"):
        resp = _CLIENT.get("/raise/credentials")
    assert resp.status_code == 401

    recs = _records_for(caplog, "error_handlers")
    levels = {r.levelname for r in recs}
    assert "INFO" in levels
    assert "CRITICAL" not in levels


def test_business_rule_logged_as_info(caplog: pytest.LogCaptureFixture) -> None:
    with caplog.at_level(logging.DEBUG, logger="framework.api.error_handlers"):
        resp = _CLIENT.get("/raise/business")
    assert resp.status_code == 422

    recs = _records_for(caplog, "error_handlers")
    levels = {r.levelname for r in recs}
    assert "INFO" in levels
    assert "CRITICAL" not in levels
    assert "WARNING" not in levels


def test_data_corruption_logged_as_critical(caplog: pytest.LogCaptureFixture) -> None:
    with caplog.at_level(logging.DEBUG, logger="framework.api.error_handlers"):
        resp = _CLIENT.get("/raise/data")
    assert resp.status_code == 409

    recs = _records_for(caplog, "error_handlers")
    levels = {r.levelname for r in recs}
    assert "CRITICAL" in levels
    # GAP-M: exc_info debe estar presente para que el stacktrace llegue a App Insights.
    critical_recs = [r for r in recs if r.levelname == "CRITICAL"]
    assert any(r.exc_info is not None for r in critical_recs), (
        "BUG-2 regresión: DataCorruptionError debe loguearse con exc_info=True "
        "para preservar stacktrace en App Insights."
    )


def test_programmer_error_logged_as_critical(caplog: pytest.LogCaptureFixture) -> None:
    with caplog.at_level(logging.DEBUG, logger="framework.api.error_handlers"):
        resp = _CLIENT.get("/raise/programmer")
    assert resp.status_code == 500

    recs = _records_for(caplog, "error_handlers")
    levels = {r.levelname for r in recs}
    assert "CRITICAL" in levels
    # GAP-M: exc_info debe estar presente.
    critical_recs = [r for r in recs if r.levelname == "CRITICAL"]
    assert any(r.exc_info is not None for r in critical_recs), (
        "BUG-2 regresión: ProgrammerError debe loguearse con exc_info=True "
        "para preservar stacktrace en App Insights."
    )


def test_transient_error_does_not_include_exc_info(caplog: pytest.LogCaptureFixture) -> None:
    """GAP-M (negativo): TransientError NO debe incluir exc_info — son fallos
    esperados (timeouts, JWKS down) y el stacktrace es ruido en App Insights.
    """
    with caplog.at_level(logging.DEBUG, logger="framework.api.error_handlers"):
        resp = _CLIENT.get("/raise/transient")
    assert resp.status_code == 503

    warning_recs = [
        r for r in _records_for(caplog, "error_handlers") if r.levelname == "WARNING"
    ]
    assert warning_recs, "Esperaba al menos 1 record WARNING para TransientError"
    assert all(r.exc_info is None for r in warning_recs), (
        "BUG-2 regresión inversa: TransientError no debe incluir exc_info "
        "(es ruido en App Insights para fallos esperados)."
    )
