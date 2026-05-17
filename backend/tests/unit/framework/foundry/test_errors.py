"""Tests TDD para `framework/foundry/errors.py::classify_foundry_exception`.

Política: tests con golden values primero (escritos antes del refactor de
providers/workflows que consumirán el classifier).
"""

from __future__ import annotations

from unittest.mock import Mock

import pytest
from azure.core.exceptions import (  # type: ignore[import-untyped]
    ClientAuthenticationError,
    HttpResponseError,
    ServiceRequestError,
    ServiceResponseError,
)
from azure.identity import (  # type: ignore[import-untyped]
    CredentialUnavailableError,
)

from framework.errors import (
    AuthProviderError,
    ConfigError,
    InvalidCredentialsError,
    ProgrammerError,
    TransientError,
)
from framework.foundry.errors import (
    FoundryAuthError,
    FoundryRateLimitError,
    FoundryUnavailableError,
    classify_foundry_exception,
)


def _http_error_with_status(status_code: int) -> HttpResponseError:
    """Construye un HttpResponseError con status_code dado.

    azure-core HttpResponseError espera kwargs o un response object real.
    Para tests usamos un Mock que tenga el status_code esperado.
    """
    response = Mock()
    response.status_code = status_code
    response.headers = {}
    response.reason = f"reason {status_code}"
    response.content_type = "application/json"
    response.text = lambda encoding=None: f'{{"error":"status {status_code}"}}'
    err = HttpResponseError(message=f"HTTP {status_code}", response=response)
    err.status_code = status_code  # asegurar atributo expuesto
    return err


def test_rate_limit_429_classified() -> None:
    result = classify_foundry_exception(_http_error_with_status(429))
    assert isinstance(result, FoundryRateLimitError)
    assert isinstance(result, TransientError)
    assert result.error_code == "foundry.rate_limit"


@pytest.mark.parametrize("status", [401, 403])
def test_auth_status_codes_classified(status: int) -> None:
    result = classify_foundry_exception(_http_error_with_status(status))
    assert isinstance(result, FoundryAuthError)
    # GAP-C fix: FoundryAuthError hereda de ConfigError(ProgrammerError),
    # NO de InvalidCredentialsError. La credencial rechazada es la app
    # identity del backend, no la del usuario → bug de despliegue (500).
    assert isinstance(result, ConfigError)
    assert isinstance(result, ProgrammerError)
    assert not isinstance(result, InvalidCredentialsError)
    assert result.error_code == "foundry.auth_failed"
    assert str(status) in result.message


@pytest.mark.parametrize("status", [500, 502, 503, 504])
def test_5xx_classified_as_unavailable(status: int) -> None:
    result = classify_foundry_exception(_http_error_with_status(status))
    assert isinstance(result, FoundryUnavailableError)
    assert isinstance(result, TransientError)
    # BUG-1 fix: FoundryUnavailableError NO debe ser AuthProviderError.
    assert not isinstance(result, AuthProviderError)
    assert result.error_code == "foundry.unavailable"


def test_4xx_not_auth_returns_none() -> None:
    # HTTP 400, 404, 422 etc. no son clasificables como Foundry-specific:
    # son errores semánticos de request, el caller decide cómo manejarlos.
    assert classify_foundry_exception(_http_error_with_status(400)) is None
    assert classify_foundry_exception(_http_error_with_status(404)) is None


def test_client_authentication_error_classified() -> None:
    result = classify_foundry_exception(ClientAuthenticationError("token rejected"))
    assert isinstance(result, FoundryAuthError)
    # GAP-C: ClientAuthenticationError de Foundry también es config bug.
    assert isinstance(result, ConfigError)
    assert not isinstance(result, InvalidCredentialsError)
    assert result.error_code == "foundry.auth_failed"


def test_credential_unavailable_classified_as_unavailable() -> None:
    result = classify_foundry_exception(CredentialUnavailableError("no IMDS endpoint"))
    assert isinstance(result, FoundryUnavailableError)
    assert result.error_code == "foundry.unavailable"


def test_service_request_error_classified() -> None:
    result = classify_foundry_exception(ServiceRequestError("dns lookup failed"))
    assert isinstance(result, FoundryUnavailableError)
    assert "network error" in result.message


def test_service_response_error_classified() -> None:
    result = classify_foundry_exception(ServiceResponseError("invalid response"))
    assert isinstance(result, FoundryUnavailableError)


def test_unknown_exception_returns_none() -> None:
    assert classify_foundry_exception(ValueError("bad input")) is None
    assert classify_foundry_exception(ZeroDivisionError("/0")) is None


def test_classifier_is_pure_does_not_modify_input() -> None:
    exc = _http_error_with_status(429)
    original_status = exc.status_code
    result = classify_foundry_exception(exc)
    assert exc.status_code == original_status
    # Y el resultado es una excepción nueva, no la misma instancia
    assert result is not exc
