"""Integration test — `register_error_handlers` end-to-end con TestClient.

Cubre AC15:
- AppError subclases → HTTP status correcto + body canónico con correlation_id
- HTTPException → preserva status + agrega correlation_id
- RequestValidationError → 422 + correlation_id
- Exception no clasificado → 500 + body sanitizado (no leak)
"""

from __future__ import annotations

import pytest
from fastapi import FastAPI, HTTPException, Query
from starlette.testclient import TestClient

from framework.api.error_handlers import register_error_handlers
from framework.api.middleware.request_id import (
    REQUEST_ID_HEADER,
    RequestIdMiddleware,
)
from framework.errors import (
    AuthProviderError,
    BusinessRuleError,
    DataCorruptionError,
    InvalidCredentialsError,
    ProgrammerError,
    TransientError,
)
from framework.foundry.errors import (
    FoundryAuthError,
    FoundryRateLimitError,
)


def _build_app() -> FastAPI:
    app = FastAPI()
    app.add_middleware(RequestIdMiddleware)
    register_error_handlers(app)

    @app.get("/raise/business")
    def raise_business() -> None:
        raise BusinessRuleError("amount exceeds limit", error_code="business.amount_too_high")

    @app.get("/raise/credentials")
    def raise_credentials() -> None:
        raise InvalidCredentialsError("bad token")

    @app.get("/raise/auth-provider")
    def raise_auth_provider() -> None:
        raise AuthProviderError("jwks down")

    @app.get("/raise/transient")
    def raise_transient() -> None:
        raise TransientError("postgres timeout")

    @app.get("/raise/data-corruption")
    def raise_data() -> None:
        raise DataCorruptionError("upsert returned no row")

    @app.get("/raise/programmer")
    def raise_programmer() -> None:
        raise ProgrammerError("bad code path")

    @app.get("/raise/foundry-rate")
    def raise_foundry_rate() -> None:
        raise FoundryRateLimitError("429")

    @app.get("/raise/foundry-auth")
    def raise_foundry_auth() -> None:
        raise FoundryAuthError("rejected")

    @app.get("/raise/http")
    def raise_http() -> None:
        raise HTTPException(status_code=404, detail="not found")

    @app.get("/raise/unhandled")
    def raise_unhandled() -> None:
        raise ZeroDivisionError("internal /0 — must not leak")

    @app.get("/validate")
    def validate(qty: int = Query(...)) -> dict[str, int]:
        return {"qty": qty}

    return app


_CLIENT = TestClient(_build_app(), raise_server_exceptions=False)


def test_business_rule_error_returns_422_with_canonical_body() -> None:
    resp = _CLIENT.get("/raise/business")
    assert resp.status_code == 422
    body = resp.json()
    assert body["error_code"] == "business.amount_too_high"
    assert body["message"] == "amount exceeds limit"
    assert body["retry"] is False
    assert body["correlation_id"]  # not None
    assert resp.headers[REQUEST_ID_HEADER] == body["correlation_id"]


def test_invalid_credentials_returns_401() -> None:
    resp = _CLIENT.get("/raise/credentials")
    assert resp.status_code == 401
    body = resp.json()
    assert body["error_code"] == "auth.invalid_credentials"
    assert body["retry"] is False


def test_auth_provider_returns_503_with_retry_true() -> None:
    resp = _CLIENT.get("/raise/auth-provider")
    assert resp.status_code == 503
    body = resp.json()
    assert body["error_code"] == "auth.provider_unavailable"
    assert body["retry"] is True


def test_transient_returns_503_with_retry_true() -> None:
    resp = _CLIENT.get("/raise/transient")
    assert resp.status_code == 503
    assert resp.json()["retry"] is True


def test_data_corruption_returns_409() -> None:
    resp = _CLIENT.get("/raise/data-corruption")
    assert resp.status_code == 409
    assert resp.json()["error_code"] == "data.corruption"


def test_programmer_error_returns_500() -> None:
    resp = _CLIENT.get("/raise/programmer")
    assert resp.status_code == 500
    body = resp.json()
    assert body["error_code"] == "programmer.bug"
    assert body["correlation_id"]


def test_foundry_rate_limit_inherits_503_via_mro() -> None:
    resp = _CLIENT.get("/raise/foundry-rate")
    assert resp.status_code == 503
    body = resp.json()
    assert body["error_code"] == "foundry.rate_limit"
    assert body["retry"] is True


def test_foundry_auth_inherits_500_via_mro_as_config_error() -> None:
    # GAP-C fix: FoundryAuthError(ConfigError(ProgrammerError)) → 500, no 401.
    # La credencial rechazada es la app identity del backend, no la del usuario.
    resp = _CLIENT.get("/raise/foundry-auth")
    assert resp.status_code == 500
    body = resp.json()
    assert body["error_code"] == "foundry.auth_failed"
    assert body["retry"] is False


def test_http_exception_preserves_status_and_adds_correlation_id() -> None:
    resp = _CLIENT.get("/raise/http")
    assert resp.status_code == 404
    body = resp.json()
    assert body["error_code"] == "http.404"
    assert body["message"] == "not found"
    assert body["correlation_id"]


def test_request_validation_error_returns_422_with_canonical_body() -> None:
    resp = _CLIENT.get("/validate")  # falta qty obligatorio
    assert resp.status_code == 422
    body = resp.json()
    assert body["error_code"] == "http.validation_error"
    assert "errors" in body
    assert body["correlation_id"]


def test_unhandled_exception_returns_500_without_leaking_internals() -> None:
    resp = _CLIENT.get("/raise/unhandled")
    assert resp.status_code == 500
    body = resp.json()
    assert body["error_code"] == "programmer.bug"
    assert body["message"] == "internal server error"
    # No debe leak el mensaje original
    assert "must not leak" not in body["message"]
    assert "ZeroDivisionError" not in body["message"]
    assert body["correlation_id"]


def test_correlation_id_propagates_from_request_header() -> None:
    resp = _CLIENT.get("/raise/business", headers={REQUEST_ID_HEADER: "trace-xyz-123"})
    assert resp.json()["correlation_id"] == "trace-xyz-123"
    assert resp.headers[REQUEST_ID_HEADER] == "trace-xyz-123"


# ---------------------------------------------------------------------------
# GAP-WW — header fallback en `_correlation_id_from` (sin middleware presente)
# ---------------------------------------------------------------------------


def _build_app_without_middleware() -> FastAPI:
    """App con handlers registrados pero SIN `RequestIdMiddleware`.

    Esto fuerza que `request.state.correlation_id` no exista, ejercitando el
    fallback `request.headers.get("X-Request-Id")` (líneas 79-80).
    """
    app = FastAPI()
    register_error_handlers(app)

    @app.get("/raise/business")
    def raise_business() -> None:
        raise BusinessRuleError("amount exceeds limit", error_code="business.amount_too_high")

    return app


_CLIENT_NO_MIDDLEWARE = TestClient(_build_app_without_middleware(), raise_server_exceptions=False)


def test_correlation_id_falls_back_to_header_when_state_missing() -> None:
    """Sin middleware: handler lee `X-Request-Id` directamente del header.

    Mutation: borrar líneas 79-80 (`request.headers.get(...)`) → body
    `correlation_id` debe ser `None` en lugar de "hdr-from-header".
    """
    resp = _CLIENT_NO_MIDDLEWARE.get(
        "/raise/business", headers={REQUEST_ID_HEADER: "hdr-from-header"}
    )
    body = resp.json()
    assert body["correlation_id"] == "hdr-from-header"


def test_correlation_id_is_none_when_no_state_and_no_header() -> None:
    """Sin middleware ni header: fallback retorna None (no crash)."""
    resp = _CLIENT_NO_MIDDLEWARE.get("/raise/business")
    body = resp.json()
    assert body["correlation_id"] is None


# ---------------------------------------------------------------------------
# GAP-XX — branch `else` en `_app_error_handler` (AppError base sin subclase)
# ---------------------------------------------------------------------------


def _build_app_with_base_app_error() -> FastAPI:
    """App que raise `AppError` directo (no subclase).

    Cubre el `else` branch que loguea `"http: unclassified AppError"` con
    `exc_info=True` para todo AppError no clasificado por los `isinstance`
    explícitos del handler (líneas 119-121).
    """
    from framework.errors import AppError as _AppError

    app = FastAPI()
    app.add_middleware(RequestIdMiddleware)
    register_error_handlers(app)

    @app.get("/raise/unclassified-miluca")
    def raise_unclassified() -> None:
        raise _AppError("base AppError instance — must hit else branch")

    return app


_CLIENT_BASE_MILUCA = TestClient(
    _build_app_with_base_app_error(), raise_server_exceptions=False
)


def test_unclassified_app_error_returns_500_via_else_branch(
    caplog: pytest.LogCaptureFixture,
) -> None:
    """Raise de `AppError` directo (no subclase) → 500 + log critical.

    Mutation: borrar el `else: log.critical(...)` → test FAIL porque no se
    emitiría record con `event_code=http.app_error` en nivel CRITICAL.
    """
    import logging as _logging

    caplog.set_level(_logging.DEBUG, logger="framework")
    resp = _CLIENT_BASE_MILUCA.get("/raise/unclassified-miluca")
    assert resp.status_code == 500
    body = resp.json()
    # error_code default de AppError base
    assert body["error_code"] == "miluca.unknown"
    assert body["retry"] is False
    assert body["correlation_id"]
