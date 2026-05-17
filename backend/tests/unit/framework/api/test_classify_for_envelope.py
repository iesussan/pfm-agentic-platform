"""Unit tests — `_classify_for_envelope` puro (T3.1, AC5/AC6/AC8/D4, spec §5.6).

Verifica el clasificador puro que mapea excepciones a envelope SSE canónico:
``{type: "error", content: {error_code, message, retry, correlation_id}}``

**Mutation tests obligatorios** (regla cero-deuda):
- BusinessRuleError debe llevar str(exc) como message (mensaje user-facing controlado).
- AuthProviderError / InvalidCredentialsError NO deben llevar str(exc)
  (anti-leak: el provider message podría contener token, tenant_id, etc.).
- Bug no clasificado debe llevar error_code="internal" + message con correlation_id,
  NO str(exc), NO type(exc).__name__ (anti-leak vs AC6/AC8).
- retry=True solo para TransientError + AuthProviderError; el resto False.
"""

from __future__ import annotations

import pytest

from framework.api.routers.workflows_router import _classify_for_envelope
from framework.errors import (
    AuthProviderError,
    BusinessRuleError,
    DataCorruptionError,
    InvalidCredentialsError,
    ProgrammerError,
    TransientError,
)

CID = "test-correlation-abc-123"


# ----------------------------------------------------------------------
# AC5 — BusinessRuleError
# ----------------------------------------------------------------------


class PdfParseError(BusinessRuleError):
    """Stand-in for analisis-pdf-bcp-visa@PdfParseError."""


def test_business_rule_error_emits_business_envelope_with_str_exc_message() -> None:
    exc = PdfParseError("missing card_number field in line 12")
    env = _classify_for_envelope(exc, CID)
    assert env["type"] == "error"
    content = env["content"]
    assert content["error_code"].startswith("business.")
    assert content["message"] == "missing card_number field in line 12"
    assert content["retry"] is False
    assert content["correlation_id"] == CID
    # AC5 mutation: si alguien añade `code` legacy, este test debería fallar.
    assert "code" not in content


def test_business_rule_uses_stored_error_code_when_present() -> None:
    exc = PdfParseError("bad payload")
    exc.error_code = "business.pdf_corrupt_card"
    env = _classify_for_envelope(exc, CID)
    assert env["content"]["error_code"] == "business.pdf_corrupt_card"


# ----------------------------------------------------------------------
# AC5 cont. — TransientError (DB hiccup, network) — retry=True
# ----------------------------------------------------------------------


class DBHiccup(TransientError):
    pass


def test_transient_error_envelope_retry_true_with_str_exc() -> None:
    exc = DBHiccup("postgres connection reset")
    env = _classify_for_envelope(exc, CID)
    content = env["content"]
    assert content["error_code"].startswith("transient.")
    assert content["message"] == "postgres connection reset"
    assert content["retry"] is True
    assert content["correlation_id"] == CID


# ----------------------------------------------------------------------
# Anti-leak — AuthProviderError (subclass of TransientError) NO str(exc)
# ----------------------------------------------------------------------


def test_auth_provider_error_message_does_not_leak_exception_message() -> None:
    exc = AuthProviderError("https://login.microsoftonline.com/secret-tenant-id/jwks")
    env = _classify_for_envelope(exc, CID)
    content = env["content"]
    assert content["error_code"].startswith("auth.")
    # message MUST be the canonical user-facing string, NOT str(exc)
    assert content["message"] == "Authentication provider unavailable."
    assert "secret-tenant-id" not in content["message"]
    assert "login.microsoftonline.com" not in content["message"]
    assert content["retry"] is True
    assert content["correlation_id"] == CID


# ----------------------------------------------------------------------
# Anti-leak — InvalidCredentialsError NO str(exc)
# ----------------------------------------------------------------------


def test_invalid_credentials_error_message_is_canonical_not_str_exc() -> None:
    exc = InvalidCredentialsError("user [email protected] token=eyJraWQ... expired")
    env = _classify_for_envelope(exc, CID)
    content = env["content"]
    assert content["error_code"].startswith("auth.")
    assert content["message"] == "Invalid credentials."
    assert "[email protected]" not in content["message"]
    assert "eyJraWQ" not in content["message"]
    assert content["retry"] is False
    assert content["correlation_id"] == CID


# ----------------------------------------------------------------------
# AC6/AC8 — unclassified bug emits "internal" envelope WITHOUT leak
# ----------------------------------------------------------------------


def test_unclassified_bug_emits_internal_envelope_without_str_exc() -> None:
    exc = ZeroDivisionError("integer division by zero in users_dao.calculate_rate")
    env = _classify_for_envelope(exc, CID)
    content = env["content"]
    assert content["error_code"] == "internal"
    # AC8: ningún detalle del exc en message
    assert "division by zero" not in content["message"]
    assert "users_dao" not in content["message"]
    assert "ZeroDivisionError" not in content["message"]
    # solo reference al correlation_id
    assert CID in content["message"]
    assert content["retry"] is False
    assert content["correlation_id"] == CID


def test_programmer_error_routed_as_internal_not_app_error_branch() -> None:
    """ProgrammerError es subclase de AppError pero conceptualmente es un bug.

    Debe caer en el branch `internal` (no exponer error_code propio de la clase),
    porque del lado del cliente es indistinguible de un crash.
    """
    exc = ProgrammerError("config schema invalid: missing api_key")
    env = _classify_for_envelope(exc, CID)
    content = env["content"]
    assert content["error_code"] == "internal"
    assert "config schema" not in content["message"]
    assert "api_key" not in content["message"]
    assert content["retry"] is False


def test_data_corruption_error_routed_as_internal() -> None:
    """DataCorruptionError = state corruption, no user-actionable → internal."""
    exc = DataCorruptionError("checkpoint table row mismatch on id=42")
    env = _classify_for_envelope(exc, CID)
    content = env["content"]
    assert content["error_code"] == "internal"
    assert "42" not in content["message"]
    assert "checkpoint" not in content["message"]


# ----------------------------------------------------------------------
# Generic Exception (true bug, no AppError subclass at all)
# ----------------------------------------------------------------------


def test_runtime_error_unrelated_is_internal() -> None:
    exc = RuntimeError("unexpected runtime state in /tmp/secret/path")
    env = _classify_for_envelope(exc, CID)
    content = env["content"]
    assert content["error_code"] == "internal"
    assert "secret" not in content["message"]
    assert "/tmp" not in content["message"]
    assert "RuntimeError" not in content["message"]


# ----------------------------------------------------------------------
# Shape invariants (mutation tests for envelope structure)
# ----------------------------------------------------------------------


@pytest.mark.parametrize(
    "exc",
    [
        PdfParseError("biz"),
        DBHiccup("transient"),
        AuthProviderError("auth"),
        InvalidCredentialsError("creds"),
        ZeroDivisionError("bug"),
        ProgrammerError("prog"),
        RuntimeError("runtime"),
    ],
)
def test_envelope_shape_invariant(exc: Exception) -> None:
    env = _classify_for_envelope(exc, CID)
    assert env["type"] == "error"
    content = env["content"]
    assert set(content.keys()) == {"error_code", "message", "retry", "correlation_id"}
    assert isinstance(content["error_code"], str)
    assert isinstance(content["message"], str)
    assert isinstance(content["retry"], bool)
    assert content["correlation_id"] == CID
    # Mutation guard: legacy field `code` MUST NOT appear.
    assert "code" not in content
