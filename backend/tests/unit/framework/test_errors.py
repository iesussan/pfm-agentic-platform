"""Tests de la taxonomía canónica de errores — `framework/errors.py`.

Verifica jerarquía MRO, error_code default y herencia esperada.
"""

from __future__ import annotations

import pytest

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


def test_app_error_is_exception() -> None:
    err = AppError("boom")
    assert isinstance(err, Exception)
    assert err.message == "boom"
    assert err.error_code == "miluca.unknown"


@pytest.mark.parametrize(
    "cls,default_code",
    [
        (BusinessRuleError, "business.rule_violation"),
        (TransientError, "transient.unavailable"),
        (AuthProviderError, "auth.provider_unavailable"),
        (InvalidCredentialsError, "auth.invalid_credentials"),
        (DataCorruptionError, "data.corruption"),
        (ProgrammerError, "programmer.bug"),
        (ConfigError, "config.invalid"),
    ],
)
def test_default_error_codes(cls: type[AppError], default_code: str) -> None:
    err = cls("test")
    assert err.error_code == default_code
    assert err.message == "test"
    assert isinstance(err, AppError)


def test_custom_error_code_overrides_default() -> None:
    err = BusinessRuleError("nope", error_code="business.amount_exceeds_limit")
    assert err.error_code == "business.amount_exceeds_limit"
    assert err.message == "nope"


def test_auth_provider_error_is_transient() -> None:
    err = AuthProviderError("jwks down")
    assert isinstance(err, TransientError)
    assert isinstance(err, AppError)


def test_invalid_credentials_is_not_transient() -> None:
    err = InvalidCredentialsError("bad token")
    assert not isinstance(err, TransientError)
    assert isinstance(err, AppError)


def test_config_error_is_programmer_error() -> None:
    err = ConfigError("log_salt missing in prod")
    assert isinstance(err, ProgrammerError)
    assert isinstance(err, AppError)


def test_all_classes_str_returns_message() -> None:
    err = BusinessRuleError("invoice exceeds limit")
    assert str(err) == "invoice exceeds limit"
