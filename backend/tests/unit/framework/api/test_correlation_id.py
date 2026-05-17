"""Tests TDD para `framework/api/middleware/request_id.py::validate_correlation_id`.

Política: función pura → test golden antes de implementación.
"""

from __future__ import annotations

import re
import uuid

from framework.api.middleware.request_id import validate_correlation_id

_UUID_RE = re.compile(
    r"^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$"
)


def test_returns_same_id_when_valid_uuid4() -> None:
    valid = str(uuid.uuid4())
    assert validate_correlation_id(valid) == valid


def test_generates_new_id_when_none() -> None:
    out = validate_correlation_id(None)
    assert _UUID_RE.match(out)


def test_generates_new_id_when_empty_string() -> None:
    out = validate_correlation_id("")
    assert _UUID_RE.match(out)


def test_generates_new_id_when_whitespace() -> None:
    out = validate_correlation_id("   ")
    assert _UUID_RE.match(out)


def test_generates_new_id_when_too_long() -> None:
    # Limite de seguridad: no aceptamos strings de longitud arbitraria
    too_long = "a" * 200
    out = validate_correlation_id(too_long)
    assert out != too_long
    assert _UUID_RE.match(out)


def test_generates_new_id_when_invalid_chars() -> None:
    # Caracteres no permitidos (control, newline, null)
    assert _UUID_RE.match(validate_correlation_id("abc\ndef"))
    assert _UUID_RE.match(validate_correlation_id("abc\x00def"))


def test_accepts_simple_alphanumeric_id_within_limits() -> None:
    # Permitimos también IDs no-UUID si son razonables (tracing externo, etc.)
    # Política: alfanumérico + '-' + '_', longitud 1..128.
    safe = "trace-abc-123_XYZ"
    assert validate_correlation_id(safe) == safe


def test_rejects_id_with_disallowed_punctuation() -> None:
    assert _UUID_RE.match(validate_correlation_id("abc;drop"))
    assert _UUID_RE.match(validate_correlation_id("abc/../etc"))


def test_returns_new_uuid_string_format() -> None:
    out = validate_correlation_id(None)
    # uuid.UUID parsea sin error
    uuid.UUID(out)


def test_two_consecutive_calls_return_different_ids() -> None:
    assert validate_correlation_id(None) != validate_correlation_id(None)
