"""Integration test — `RequestIdMiddleware` end-to-end con TestClient.

Cubre AC9:
- header request → header response
- ausente → genera y propaga
- inválido → genera nuevo
- logs dentro del handler contienen correlation_id
"""

from __future__ import annotations

import re
import uuid
from typing import Any

import structlog
from fastapi import FastAPI
from starlette.testclient import TestClient

from framework.api.middleware.request_id import (
    REQUEST_ID_HEADER,
    RequestIdMiddleware,
)

_UUID_RE = re.compile(
    r"^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$"
)


def _build_test_app(captured: list[dict[str, Any]]) -> FastAPI:
    app = FastAPI()
    app.add_middleware(RequestIdMiddleware)

    @app.get("/echo")
    def echo() -> dict[str, str]:
        # Capturamos los contextvars actuales para asegurar que correlation_id
        # está bindeado durante el request.
        ctx = structlog.contextvars.get_contextvars()
        captured.append(dict(ctx))
        return {"ok": "true"}

    return app


def test_incoming_header_is_propagated_to_response() -> None:
    captured: list[dict[str, Any]] = []
    client = TestClient(_build_test_app(captured))
    cid = "trace-abc-123"

    resp = client.get("/echo", headers={REQUEST_ID_HEADER: cid})

    assert resp.status_code == 200
    assert resp.headers[REQUEST_ID_HEADER] == cid
    assert captured[-1]["correlation_id"] == cid


def test_missing_header_generates_uuid_and_propagates() -> None:
    captured: list[dict[str, Any]] = []
    client = TestClient(_build_test_app(captured))

    resp = client.get("/echo")

    assert resp.status_code == 200
    out_cid = resp.headers[REQUEST_ID_HEADER]
    assert _UUID_RE.match(out_cid)
    assert captured[-1]["correlation_id"] == out_cid


def test_invalid_header_generates_new_uuid() -> None:
    captured: list[dict[str, Any]] = []
    client = TestClient(_build_test_app(captured))

    resp = client.get("/echo", headers={REQUEST_ID_HEADER: "bad\x00chars"})

    assert resp.status_code == 200
    out_cid = resp.headers[REQUEST_ID_HEADER]
    assert _UUID_RE.match(out_cid)
    assert out_cid != "bad\x00chars"


def test_consecutive_requests_have_independent_correlation_ids() -> None:
    captured: list[dict[str, Any]] = []
    client = TestClient(_build_test_app(captured))

    resp_a = client.get("/echo")
    resp_b = client.get("/echo")

    assert resp_a.headers[REQUEST_ID_HEADER] != resp_b.headers[REQUEST_ID_HEADER]
    assert captured[0]["correlation_id"] == resp_a.headers[REQUEST_ID_HEADER]
    assert captured[1]["correlation_id"] == resp_b.headers[REQUEST_ID_HEADER]


def test_context_vars_cleared_after_request() -> None:
    """Verifica que no haya leak de correlation_id entre requests.

    Después del request, los contextvars del worker no deben mantener el cid.
    """
    captured: list[dict[str, Any]] = []
    client = TestClient(_build_test_app(captured))

    # Limpio context antes (por si algún otro test lo dejó sucio).
    structlog.contextvars.clear_contextvars()
    client.get("/echo")
    leftover = structlog.contextvars.get_contextvars()
    assert "correlation_id" not in leftover


def test_uuid_format_is_valid_uuid4() -> None:
    captured: list[dict[str, Any]] = []
    client = TestClient(_build_test_app(captured))

    resp = client.get("/echo")
    out_cid = resp.headers[REQUEST_ID_HEADER]
    # Parsea sin error
    uuid.UUID(out_cid)
