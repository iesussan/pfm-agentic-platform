"""Tests TDD para el mapping clase → HTTP status / error_code en error_handlers.

Verifica `_STATUS_MAP` y `_status_for_exception` (lookup por MRO).
"""

from __future__ import annotations

import pytest

from framework.api.error_handlers import (
    _STATUS_MAP,
    _build_error_body,
    _status_for_exception,
)
from framework.errors import (
    AppError,
    AuthProviderError,
    BusinessRuleError,
    ConfigError,
    DataCorruptionError,
    InvalidCredentialsError,
    ProgrammerError,
    TransientError,
)
from framework.foundry.errors import (
    FoundryAuthError,
    FoundryRateLimitError,
    FoundryUnavailableError,
)


@pytest.mark.parametrize(
    "exc_cls,expected_status",
    [
        (BusinessRuleError, 422),
        (InvalidCredentialsError, 401),
        (AuthProviderError, 503),
        (TransientError, 503),
        (DataCorruptionError, 409),
        (ProgrammerError, 500),
        (ConfigError, 500),  # subclase de ProgrammerError
        (AppError, 500),  # default
    ],
)
def test_status_map_canonical(exc_cls: type[AppError], expected_status: int) -> None:
    exc = exc_cls("test")
    assert _status_for_exception(exc) == expected_status


@pytest.mark.parametrize(
    "exc_cls,expected_status",
    [
        (FoundryRateLimitError, 503),  # subclase de TransientError
        (FoundryUnavailableError, 503),  # BUG-1 fix: subclase directa de TransientError (no AuthProviderError)
        (FoundryAuthError, 500),  # GAP-C fix: subclase de ConfigError(ProgrammerError) → 500
    ],
)
def test_foundry_subclasses_inherit_status_via_mro(
    exc_cls: type[AppError], expected_status: int
) -> None:
    exc = exc_cls("foundry test")
    assert _status_for_exception(exc) == expected_status


def test_status_map_has_no_unmapped_root_classes() -> None:
    # Los 6 tipos top-level deben tener mapping explícito.
    expected_keys = {
        BusinessRuleError,
        InvalidCredentialsError,
        TransientError,  # AuthProviderError hereda vía MRO
        DataCorruptionError,
        ProgrammerError,
        AppError,
    }
    assert expected_keys.issubset(set(_STATUS_MAP.keys()))


def test_build_error_body_canonical_shape() -> None:
    exc = BusinessRuleError("amount exceeds limit", error_code="business.amount_too_high")
    body = _build_error_body(exc, correlation_id="cid-abc")
    assert body == {
        "error_code": "business.amount_too_high",
        "message": "amount exceeds limit",
        "correlation_id": "cid-abc",
        "retry": False,
    }


def test_build_error_body_transient_has_retry_true() -> None:
    exc = TransientError("postgres timeout")
    body = _build_error_body(exc, correlation_id="cid-xyz")
    assert body["retry"] is True
    assert body["error_code"] == "transient.unavailable"


def test_build_error_body_auth_provider_has_retry_true() -> None:
    body = _build_error_body(AuthProviderError("jwks down"), correlation_id="cid-1")
    assert body["retry"] is True


def test_build_error_body_invalid_credentials_has_retry_false() -> None:
    body = _build_error_body(InvalidCredentialsError("bad token"), correlation_id="cid-1")
    assert body["retry"] is False


def test_build_error_body_business_has_retry_false() -> None:
    body = _build_error_body(BusinessRuleError("nope"), correlation_id="cid-1")
    assert body["retry"] is False


def test_build_error_body_foundry_rate_limit_has_retry_true() -> None:
    body = _build_error_body(FoundryRateLimitError("429"), correlation_id="cid-1")
    assert body["retry"] is True
    assert body["error_code"] == "foundry.rate_limit"


# ---------------------------------------------------------------------------
# GAP-VV — fallback `return 500` para excepciones sin mapping explícito
# ---------------------------------------------------------------------------


def test_status_for_exception_falls_back_to_500_when_class_not_in_mro() -> None:
    """Una excepción cuyo MRO no contiene ningún AppError → 500 default.

    Mutation: revertir `return 500` (línea 68) a `return 503` o `raise` → test FAIL.
    """
    assert _status_for_exception(ZeroDivisionError("anything")) == 500
    assert _status_for_exception(ValueError("noise")) == 500
    assert _status_for_exception(RuntimeError("kaboom")) == 500


def test_status_for_exception_arbitrary_exception_subclass_falls_back_to_500() -> None:
    """Una subclase custom de Exception (no AppError) → 500."""

    class _CustomDomainError(Exception):
        pass

    assert _status_for_exception(_CustomDomainError("x")) == 500
