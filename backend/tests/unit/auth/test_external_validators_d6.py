"""T2.8 — D6 reconciliación external_validators con taxonomía framework.

Spec AC13 + D6 (FEATURES/observability-and-error-handling/spec.md:900):

| Clase legacy                  | Debe heredar de              | HTTP via _STATUS_MAP |
|-------------------------------|------------------------------|----------------------|
| InvalidExternalTokenError     | InvalidCredentialsError      | 401                  |
| EmailNotVerifiedError         | InvalidCredentialsError      | 401 (override 403 en oauth_resolver) |
| JWKSFetchError                | AuthProviderError            | 503 retry=true       |

Backward compat 100% (D6): nombres se preservan, error_code se preserva donde
existía, comportamiento HTTP user-facing no cambia porque oauth_resolver.py
mantiene catch específicos (líneas 144-147) que ya hacen el mapeo correcto.

Mutation tests (anti-regresión):
- M1: si InvalidExternalTokenError pierde herencia → handler retorna 500, no 401.
- M2: si JWKSFetchError pierde AuthProviderError → no retry=true.
- M3: si EmailNotVerifiedError pierde InvalidCredentialsError → handler retorna 500.
- M4: oauth_resolver EmailNotVerifiedError sigue retornando 403 (override
       explícito sobre MRO 401).
- M5: oauth_resolver InvalidExternalTokenError sigue retornando 401.
"""

from __future__ import annotations

import pytest

from framework.auth.external_jwks import JWKSFetchError
from framework.auth.external_validators import (
    EmailNotVerifiedError,
    InvalidExternalTokenError,
)
from framework.errors import (
    AppError,
    AuthProviderError,
    InvalidCredentialsError,
    TransientError,
)


# ---------------------------------------------------------------------------
# Herencia D6 — InvalidExternalTokenError(InvalidCredentialsError)
# ---------------------------------------------------------------------------
class TestInvalidExternalTokenErrorInheritance:
    def test_inherits_invalid_credentials_error(self) -> None:
        assert issubclass(InvalidExternalTokenError, InvalidCredentialsError)

    def test_inherits_app_error(self) -> None:
        assert issubclass(InvalidExternalTokenError, AppError)

    def test_instance_dispatches_as_invalid_credentials(self) -> None:
        exc = InvalidExternalTokenError("bad signature")
        assert isinstance(exc, InvalidCredentialsError)
        assert isinstance(exc, AppError)

    def test_default_error_code_is_auth_token_rejected(self) -> None:
        exc = InvalidExternalTokenError("anything")
        assert exc.error_code == "auth.token_rejected"

    def test_explicit_error_code_overrides_default(self) -> None:
        exc = InvalidExternalTokenError("x", error_code="auth.custom")
        assert exc.error_code == "auth.custom"

    def test_message_preserved(self) -> None:
        exc = InvalidExternalTokenError("audience mismatch")
        assert exc.message == "audience mismatch"
        assert str(exc) == "audience mismatch"


# ---------------------------------------------------------------------------
# Herencia D6 — EmailNotVerifiedError(InvalidCredentialsError)
# ---------------------------------------------------------------------------
class TestEmailNotVerifiedErrorInheritance:
    def test_inherits_invalid_credentials_error(self) -> None:
        assert issubclass(EmailNotVerifiedError, InvalidCredentialsError)

    def test_inherits_app_error(self) -> None:
        assert issubclass(EmailNotVerifiedError, AppError)

    def test_default_error_code_is_auth_email_not_verified(self) -> None:
        exc = EmailNotVerifiedError("nope")
        assert exc.error_code == "auth.email_not_verified"

    def test_instance_dispatches_as_invalid_credentials(self) -> None:
        exc = EmailNotVerifiedError("google email not verified")
        assert isinstance(exc, InvalidCredentialsError)


# ---------------------------------------------------------------------------
# Herencia D6 — JWKSFetchError(AuthProviderError) → transitively TransientError
# ---------------------------------------------------------------------------
class TestJWKSFetchErrorInheritance:
    def test_inherits_auth_provider_error(self) -> None:
        assert issubclass(JWKSFetchError, AuthProviderError)

    def test_inherits_transient_error_transitively(self) -> None:
        assert issubclass(JWKSFetchError, TransientError)

    def test_inherits_app_error_transitively(self) -> None:
        assert issubclass(JWKSFetchError, AppError)

    def test_default_error_code_is_auth_jwks_fetch_failed(self) -> None:
        exc = JWKSFetchError("could not fetch JWKS")
        assert exc.error_code == "auth.jwks_fetch_failed"

    def test_instance_dispatches_as_transient(self) -> None:
        exc = JWKSFetchError("network error")
        assert isinstance(exc, TransientError)
        assert isinstance(exc, AuthProviderError)


# ---------------------------------------------------------------------------
# Integration con handler global (anti-leak + retry semantics)
# ---------------------------------------------------------------------------
class TestHandlerIntegration:
    """Verifica que el handler global mapea correctamente via MRO + _STATUS_MAP."""

    def test_invalid_external_token_maps_to_401(self) -> None:
        from framework.api.error_handlers import _status_for_exception

        exc = InvalidExternalTokenError("expired")
        assert _status_for_exception(exc) == 401

    def test_email_not_verified_maps_to_401_via_mro(self) -> None:
        """MRO default es 401; oauth_resolver puede override a 403 (ver M4)."""
        from framework.api.error_handlers import _status_for_exception

        exc = EmailNotVerifiedError("nope")
        assert _status_for_exception(exc) == 401

    def test_jwks_fetch_error_maps_to_503(self) -> None:
        from framework.api.error_handlers import _status_for_exception

        exc = JWKSFetchError("network timeout")
        assert _status_for_exception(exc) == 503

    def test_jwks_fetch_error_is_retryable(self) -> None:
        """M2: retry=true porque hereda TransientError. Si pierde herencia → False."""
        from framework.api.error_handlers import _is_retryable

        exc = JWKSFetchError("upstream 5xx")
        assert _is_retryable(exc) is True

    def test_invalid_external_token_is_not_retryable(self) -> None:
        """Auth-leak guard: token inválido NO debe pedir retry."""
        from framework.api.error_handlers import _is_retryable

        exc = InvalidExternalTokenError("bad signature")
        assert _is_retryable(exc) is False

    def test_email_not_verified_is_not_retryable(self) -> None:
        from framework.api.error_handlers import _is_retryable

        exc = EmailNotVerifiedError("nope")
        assert _is_retryable(exc) is False


# ---------------------------------------------------------------------------
# Backward compat — oauth_resolver mantiene catches explícitos D6
# ---------------------------------------------------------------------------
class TestOAuthResolverPathPreserved:
    """oauth_resolver.py:144-147 mantiene catches específicos por backward compat:

    - EmailNotVerifiedError → 403 (override sobre MRO 401 — semántica "email
       no verificado" ≠ "credencial inválida" desde POV del producto).
    - InvalidExternalTokenError → 401 (idéntico a MRO).

    Estos tests garantizan que los except blocks NO desaparecen con T2.8.
    """

    def test_oauth_resolver_imports_email_not_verified_error(self) -> None:
        import framework.auth.oauth_resolver as resolver

        assert hasattr(resolver, "EmailNotVerifiedError")

    def test_oauth_resolver_imports_invalid_external_token_error(self) -> None:
        import framework.auth.oauth_resolver as resolver

        assert hasattr(resolver, "InvalidExternalTokenError")

    def test_oauth_resolver_source_catches_email_not_verified_specifically(self) -> None:
        """M4 mutation: si alguien elimina el except EmailNotVerifiedError, falla."""
        import inspect

        import framework.auth.oauth_resolver as resolver

        src = inspect.getsource(resolver)
        assert "except EmailNotVerifiedError" in src, (
            "oauth_resolver.py debe catch EmailNotVerifiedError explícitamente "
            "(retorna 403 override sobre MRO 401)"
        )

    def test_oauth_resolver_source_catches_invalid_external_token_specifically(self) -> None:
        """M5 mutation: si alguien elimina el except InvalidExternalTokenError, falla."""
        import inspect

        import framework.auth.oauth_resolver as resolver

        src = inspect.getsource(resolver)
        assert "except InvalidExternalTokenError" in src, (
            "oauth_resolver.py debe catch InvalidExternalTokenError explícitamente "
            "(retorna 401 con detail formateado)"
        )


# ---------------------------------------------------------------------------
# Smoke: instanciación sin args opcionales sigue funcionando (backward compat)
# ---------------------------------------------------------------------------
@pytest.mark.parametrize(
    "exc_cls",
    [InvalidExternalTokenError, EmailNotVerifiedError, JWKSFetchError],
)
def test_legacy_single_arg_construction_still_works(exc_cls) -> None:
    """Suite legacy construye estos con un solo arg posicional. No debe romper."""
    exc = exc_cls("legacy message")
    assert exc.message == "legacy message"
    assert isinstance(exc, AppError)
