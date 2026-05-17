"""Integration test — SSE error envelope (T3.9, AC5/AC6/AC8, D4).

Verifica el contrato HTTP completo del workflows_router cuando un workflow
lanza distintos tipos de excepción. Usa TestClient + RequestIdMiddleware real.

**Mutation tests obligatorios** (regla cero-deuda):
- AC5: BusinessRuleError → SSE event con error_code="business.*" + message=str(exc).
- AC6: bug no clasificado → SSE event con error_code="internal" + NO str(exc) ni
  type(exc).__name__ en payload + log critical con exc_info=True.
- AC8: AuthProviderError → message="Authentication provider unavailable.", NO leak
  del tenant_id ni URLs internas.
- correlation_id del header `X-Request-Id` se propaga al envelope.
- Después del envelope `error` SIEMPRE viene `stream_end` (cliente cierra clean).
"""

from __future__ import annotations

import json
from collections.abc import AsyncGenerator
from typing import Any

import structlog
from fastapi import FastAPI
from starlette.testclient import TestClient

from framework.api.middleware.request_id import (
    REQUEST_ID_HEADER,
    RequestIdMiddleware,
)
from framework.api.routers import workflows_router as workflows_module
from framework.errors import (
    AuthProviderError,
    BusinessRuleError,
    InvalidCredentialsError,
    TransientError,
)

CID = "sse-cid-fixed-abc"


class PdfParseError(BusinessRuleError):
    """Stand-in for analisis-pdf-bcp-visa@PdfParseError."""


class DBHiccup(TransientError):
    pass


# ----------------------------------------------------------------------
# App setup
# ----------------------------------------------------------------------


def _build_app(factories: dict[str, Any]) -> FastAPI:
    """Mount minimal FastAPI app with RequestIdMiddleware + workflows router.

    Bypasses the real auth dependency (CurrentUserDep) for test isolation.
    """
    from framework.api.dependencies import resolve_current_user

    app = FastAPI()
    app.add_middleware(RequestIdMiddleware)
    app.state.workflows = factories
    app.include_router(workflows_module.router)

    async def _fake_user() -> dict[str, str]:
        return {"id": "test-user", "email": "[email protected]"}

    app.dependency_overrides[resolve_current_user] = _fake_user
    return app


def _parse_sse_events(body: str) -> list[dict[str, Any]]:
    """Parse `data: <json>\\n\\n` SSE frames."""
    out: list[dict[str, Any]] = []
    for chunk in body.split("\n\n"):
        chunk = chunk.strip()
        if not chunk:
            continue
        if chunk.startswith("data: "):
            out.append(json.loads(chunk[len("data: "):]))
    return out


# ----------------------------------------------------------------------
# AC5 — BusinessRuleError → business envelope with str(exc) message
# ----------------------------------------------------------------------


def test_business_rule_error_emits_business_envelope_with_user_message() -> None:
    async def biz_factory(**_kw: Any) -> AsyncGenerator[dict, None]:
        yield {"type": "progress", "content": {"step": "parsing"}}
        raise PdfParseError("invalid card_number at line 12")

    app = _build_app({"biz": biz_factory})
    client = TestClient(app)
    resp = client.post(
        "/workflows/biz",
        json={},
        headers={REQUEST_ID_HEADER: CID},
    )
    assert resp.status_code == 200
    events = _parse_sse_events(resp.text)
    assert len(events) == 3
    assert events[0] == {"type": "progress", "content": {"step": "parsing"}}
    assert events[1]["type"] == "error"
    content = events[1]["content"]
    assert content["error_code"].startswith("business.")
    assert content["message"] == "invalid card_number at line 12"
    assert content["retry"] is False
    assert content["correlation_id"] == CID
    assert "code" not in content  # legacy field removed
    assert events[2] == {"type": "stream_end", "content": {}}


# ----------------------------------------------------------------------
# AC6/AC8 — bug no clasificado emite envelope `internal` sin leak
# ----------------------------------------------------------------------


def test_unclassified_bug_emits_internal_envelope_and_critical_log() -> None:
    async def bug_factory(**_kw: Any) -> AsyncGenerator[dict, None]:
        yield {"type": "progress", "content": {}}
        raise ZeroDivisionError("integer division by zero in users_dao.calculate_rate")

    app = _build_app({"crash": bug_factory})
    client = TestClient(app)

    with structlog.testing.capture_logs() as captured:
        resp = client.post(
            "/workflows/crash",
            json={},
            headers={REQUEST_ID_HEADER: CID},
        )

    assert resp.status_code == 200
    events = _parse_sse_events(resp.text)
    assert events[1]["type"] == "error"
    content = events[1]["content"]
    assert content["error_code"] == "internal"
    # AC8 — NO str(exc), NO type(exc).__name__ en envelope público
    assert "division" not in content["message"]
    assert "ZeroDivisionError" not in content["message"]
    assert "users_dao" not in content["message"]
    assert CID in content["message"]
    assert content["retry"] is False
    assert content["correlation_id"] == CID
    assert events[2]["type"] == "stream_end"

    # AC8 — log critical con exc_info y error_type clase
    critical_logs = [
        ev for ev in captured
        if ev.get("event_code") == "workflow.stream_error_internal"
    ]
    assert len(critical_logs) == 1
    log = critical_logs[0]
    assert log["log_level"] == "critical"
    assert log["error_type"] == "ZeroDivisionError"
    assert log["workflow"] == "crash"
    assert log["correlation_id"] == CID
    # log NO debe contener `error=<str(exc)>` (anti-leak en internal logs también)
    assert "error" not in log or "division by zero" not in str(log.get("error", ""))


# ----------------------------------------------------------------------
# AC8 — AuthProviderError no filtra detalles del provider
# ----------------------------------------------------------------------


def test_auth_provider_error_envelope_does_not_leak_provider_message() -> None:
    async def auth_factory(**_kw: Any) -> AsyncGenerator[dict, None]:
        yield {"type": "start", "content": {}}
        raise AuthProviderError(
            "https://login.microsoftonline.com/secret-tenant-uuid/oauth2/v2.0/token"
        )

    app = _build_app({"auth": auth_factory})
    client = TestClient(app)
    resp = client.post("/workflows/auth", json={}, headers={REQUEST_ID_HEADER: CID})

    assert resp.status_code == 200
    events = _parse_sse_events(resp.text)
    error_event = events[1]
    content = error_event["content"]
    assert content["error_code"].startswith("auth.")
    assert content["message"] == "Authentication provider unavailable."
    assert "secret-tenant-uuid" not in content["message"]
    assert "login.microsoftonline.com" not in content["message"]
    assert content["retry"] is True
    assert content["correlation_id"] == CID


# ----------------------------------------------------------------------
# AC5 cont. — InvalidCredentialsError message canonical, NO str(exc)
# ----------------------------------------------------------------------


def test_invalid_credentials_envelope_is_canonical_message() -> None:
    async def creds_factory(**_kw: Any) -> AsyncGenerator[dict, None]:
        yield {"type": "start", "content": {}}
        raise InvalidCredentialsError("token=eyJhbGciOi... expired for user [email protected]")

    app = _build_app({"creds": creds_factory})
    client = TestClient(app)
    resp = client.post("/workflows/creds", json={}, headers={REQUEST_ID_HEADER: CID})

    events = _parse_sse_events(resp.text)
    error_event = events[1]
    content = error_event["content"]
    assert content["error_code"].startswith("auth.")
    assert content["message"] == "Invalid credentials."
    assert "eyJhbGciOi" not in content["message"]
    assert "[email protected]" not in content["message"]
    assert content["retry"] is False


# ----------------------------------------------------------------------
# AC5 cont. — TransientError (non-Auth) lleva str(exc) + retry=True
# ----------------------------------------------------------------------


def test_transient_error_envelope_includes_message_and_retry_true() -> None:
    async def tr_factory(**_kw: Any) -> AsyncGenerator[dict, None]:
        yield {"type": "start", "content": {}}
        raise DBHiccup("postgres connection reset by peer")

    app = _build_app({"tr": tr_factory})
    client = TestClient(app)

    with structlog.testing.capture_logs() as captured:
        resp = client.post("/workflows/tr", json={}, headers={REQUEST_ID_HEADER: CID})

    events = _parse_sse_events(resp.text)
    content = events[1]["content"]
    assert content["error_code"].startswith("transient.")
    assert content["message"] == "postgres connection reset by peer"
    assert content["retry"] is True

    classified = [
        ev for ev in captured
        if ev.get("event_code") == "workflow.stream_error_classified"
    ]
    assert len(classified) == 1
    assert classified[0]["log_level"] == "warning"
    assert classified[0]["error_type"] == "DBHiccup"
    internals = [
        ev for ev in captured
        if ev.get("event_code") == "workflow.stream_error_internal"
    ]
    assert len(internals) == 0


# ----------------------------------------------------------------------
# correlation_id missing header → uuid generado se propaga al envelope
# ----------------------------------------------------------------------


def test_correlation_id_is_generated_when_header_absent() -> None:
    async def bug_factory(**_kw: Any) -> AsyncGenerator[dict, None]:
        yield {"type": "start", "content": {}}
        raise RuntimeError("anything")

    app = _build_app({"x": bug_factory})
    client = TestClient(app)
    resp = client.post("/workflows/x", json={})

    cid_header = resp.headers[REQUEST_ID_HEADER]
    events = _parse_sse_events(resp.text)
    content = events[1]["content"]
    assert content["correlation_id"] == cid_header
    assert cid_header in content["message"]  # internal reference


# ----------------------------------------------------------------------
# Coverage gates (H-2.11) — list + 404 + non-iterable factory
# ----------------------------------------------------------------------


def test_list_workflows_returns_registered_names() -> None:
    async def f1(**_kw: Any) -> AsyncGenerator[dict, None]:
        yield {"type": "x", "content": {}}

    async def f2(**_kw: Any) -> AsyncGenerator[dict, None]:
        yield {"type": "y", "content": {}}

    app = _build_app({"alpha": f1, "beta": f2})
    client = TestClient(app)
    resp = client.get("/workflows")
    assert resp.status_code == 200
    body = resp.json()
    assert set(body["workflows"]) == {"alpha", "beta"}


def test_unknown_workflow_returns_404() -> None:
    app = _build_app({})
    client = TestClient(app)
    resp = client.post("/workflows/does-not-exist", json={})
    assert resp.status_code == 404
    assert "not registered" in resp.json()["detail"]


def test_non_async_iterable_factory_produces_internal_envelope() -> None:
    """`_to_async_iter` raises TypeError if factory output has no __aiter__.

    Verifica que el TypeError es capturado por el except boundary del stream
    y rutea a envelope `internal` (igual que cualquier bug).
    """
    def sync_factory(**_kw: Any) -> str:  # NOT an async generator
        return "i am a plain string"

    app = _build_app({"bad": sync_factory})
    client = TestClient(app)
    resp = client.post("/workflows/bad", json={}, headers={REQUEST_ID_HEADER: CID})

    events = _parse_sse_events(resp.text)
    assert events[0]["type"] == "error"
    content = events[0]["content"]
    assert content["error_code"] == "internal"
    assert content["correlation_id"] == CID
    assert "TypeError" not in content["message"]
    assert "plain string" not in content["message"]
    assert events[1] == {"type": "stream_end", "content": {}}
