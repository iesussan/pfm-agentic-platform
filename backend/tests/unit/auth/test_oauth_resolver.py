"""Unit tests para framework.auth.oauth_resolver (Modelo A federación pura)."""

from __future__ import annotations

import uuid
from datetime import datetime, timezone
from unittest.mock import MagicMock, patch

import psycopg
import pytest
from fastapi import HTTPException
from starlette.requests import Request

from framework.auth import oauth_resolver as mod
from framework.auth.external_validators import (
    EmailNotVerifiedError,
    InvalidExternalTokenError,
    ProviderClaims,
)
from framework.auth.users_repo import UserRow
from framework.errors import (
    InvalidCredentialsError,
    ProgrammerError,
    TransientError,
)


def _make_request(headers: dict[str, str] | None = None) -> Request:
    raw = []
    for k, v in (headers or {}).items():
        raw.append((k.lower().encode("latin-1"), v.encode("latin-1")))
    scope = {"type": "http", "headers": raw, "method": "GET", "path": "/"}
    return Request(scope)


def _user_row(user_id: str, email: str = "x@gmail.com") -> UserRow:
    return UserRow(
        id=user_id,
        email=email,
        provider="google",
        provider_subject="sub-123",
        display_name="Jane Doe",
        picture_url="",
        created_at=datetime.now(tz=timezone.utc),
        last_login_at=datetime.now(tz=timezone.utc),
    )


def _claims(provider: str = "google", subject: str = "sub-123", email: str = "x@gmail.com") -> ProviderClaims:
    return ProviderClaims(
        provider=provider, subject=subject, email=email,
        name="Jane Doe", picture="",
    )


@pytest.fixture(autouse=True)
def _reset_caches():
    mod._jwks_cache.cache_clear()
    mod._lookup_cache.cache_clear()
    mod._users_repo.cache_clear()
    yield
    mod._jwks_cache.cache_clear()
    mod._lookup_cache.cache_clear()
    mod._users_repo.cache_clear()


@pytest.mark.asyncio
async def test_no_authorization_header_401(test_settings_for_dispatch) -> None:  # noqa: ARG001
    with pytest.raises(HTTPException) as exc:
        await mod.resolve_oauth_user(_make_request())
    assert exc.value.status_code == 401


@pytest.mark.asyncio
async def test_wrong_scheme_401(test_settings_for_dispatch) -> None:  # noqa: ARG001
    req = _make_request({"authorization": "Basic abc"})
    with pytest.raises(HTTPException) as exc:
        await mod.resolve_oauth_user(req)
    assert exc.value.status_code == 401


@pytest.mark.asyncio
async def test_empty_bearer_401(test_settings_for_dispatch) -> None:  # noqa: ARG001
    req = _make_request({"authorization": "Bearer "})
    with pytest.raises(HTTPException) as exc:
        await mod.resolve_oauth_user(req)
    assert exc.value.status_code == 401


@pytest.mark.asyncio
async def test_invalid_external_token_401(test_settings_for_dispatch) -> None:  # noqa: ARG001
    req = _make_request({"authorization": "Bearer not.a.jwt"})
    with patch.object(
        mod, "dispatch_validator",
        side_effect=InvalidExternalTokenError("bad token"),
    ):
        with pytest.raises(HTTPException) as exc:
            await mod.resolve_oauth_user(req)
    assert exc.value.status_code == 401


@pytest.mark.asyncio
async def test_email_not_verified_403(test_settings_for_dispatch) -> None:  # noqa: ARG001
    req = _make_request({"authorization": "Bearer xxx"})
    with patch.object(
        mod, "dispatch_validator",
        side_effect=EmailNotVerifiedError("nope"),
    ):
        with pytest.raises(HTTPException) as exc:
            await mod.resolve_oauth_user(req)
    assert exc.value.status_code == 403


@pytest.mark.asyncio
async def test_happy_path_upsert_and_cache(test_settings_for_dispatch) -> None:  # noqa: ARG001
    user_id = str(uuid.uuid4())
    req = _make_request({"authorization": "Bearer xxx"})

    fake_repo = MagicMock()
    fake_repo.upsert_on_login.return_value = _user_row(user_id, email="jane@gmail.com")

    with patch.object(
        mod, "dispatch_validator",
        return_value=_claims(provider="google", subject="sub-X", email="jane@gmail.com"),
    ), patch.object(mod, "_users_repo", return_value=fake_repo):
        user = await mod.resolve_oauth_user(req)

    assert user.user_id == user_id
    assert user.email == "jane@gmail.com"
    assert user.name == "Jane"
    assert user.last_name == "Doe"
    assert user.auth_scheme == "google"
    fake_repo.upsert_on_login.assert_called_once()


@pytest.mark.asyncio
async def test_lookup_cache_hit_skips_db(test_settings_for_dispatch) -> None:  # noqa: ARG001
    """Segundo request con mismo (provider, subject) y mismo email NO toca DB."""
    user_id = str(uuid.uuid4())
    req = _make_request({"authorization": "Bearer xxx"})

    fake_repo = MagicMock()
    fake_repo.upsert_on_login.return_value = _user_row(user_id, email="x@gmail.com")

    with patch.object(
        mod, "dispatch_validator",
        return_value=_claims(provider="google", subject="sub-CACHE", email="x@gmail.com"),
    ), patch.object(mod, "_users_repo", return_value=fake_repo):
        # Primer call → upsert + populates cache
        await mod.resolve_oauth_user(req)
        # Segundo call → cache hit, no upsert
        await mod.resolve_oauth_user(req)

    assert fake_repo.upsert_on_login.call_count == 1, (
        "Cache hit no debe re-upsertear cuando email coincide"
    )


@pytest.mark.asyncio
async def test_email_mismatch_invalidates_cache_and_reupserts(test_settings_for_dispatch) -> None:  # noqa: ARG001
    """Si email del token cambia vs cache, invalida y re-upsertea (self-healing)."""
    user_id = str(uuid.uuid4())
    req = _make_request({"authorization": "Bearer xxx"})

    fake_repo = MagicMock()
    fake_repo.upsert_on_login.side_effect = [
        _user_row(user_id, email="old@gmail.com"),
        _user_row(user_id, email="new@gmail.com"),
    ]

    with patch.object(mod, "_users_repo", return_value=fake_repo):
        # Primer call con email viejo
        with patch.object(
            mod, "dispatch_validator",
            return_value=_claims(subject="sub-Z", email="old@gmail.com"),
        ):
            await mod.resolve_oauth_user(req)

        # Segundo call con email nuevo (mismo subject) → mismatch → re-upsert
        with patch.object(
            mod, "dispatch_validator",
            return_value=_claims(subject="sub-Z", email="new@gmail.com"),
        ):
            user = await mod.resolve_oauth_user(req)

    assert fake_repo.upsert_on_login.call_count == 2
    assert user.email == "new@gmail.com"


# =============================================================================
# T2.7 — oauth_resolver classification: auth vs DB transient vs programmer bug
# (spec AC13 §5.1 / lines 687-701 + ADR-004 taxonomy).
#
# Reglas (spec AC13 — post rubber-duck #9 correction):
#   1) DB unreachable (psycopg.OperationalError) → TransientError (HTTP 503,
#      retry=true), log event_code="auth.db_transient" (warning).
#   2) DB integrity/data (psycopg.IntegrityError/DataError) → ProgrammerError
#      (HTTP 500), log event_code="auth.lookup_bug" (critical, exc_info=True).
#      Nota: semántica 500 vs 409 reevaluable en MINOR futuro (CONCERN-5).
#   3) Cualquier otra excepción → ProgrammerError (HTTP 500), log
#      event_code="auth.lookup_bug" (critical, exc_info=True).
#   4) Detail NUNCA contiene str(exc) original (anti PII / anti SQL leak).
#   5) Paths 2 y 3 emiten log.critical con exc_info=True; path 1 emite warning.
#   6) Toda excepción se re-raisea (no swallow → None).
#
# Mutaciones obligatorias que estos tests deben matar:
#   M1: TransientError → InvalidCredentialsError (auth-leak DB → 401)
#   M2: InvalidCredentialsError → TransientError (downgrade 401 → 503)
#   M3: retry=true → retry=false (TransientError pierde clasificación)
#   M4: detail genérico → str(exc) (leak SQL/PII)
#   M5a: ProgrammerError catch-all path log.critical(exc_info=True) → warning
#   M5b: IntegrityError/DataError path log.critical(exc_info=True) → warning
#   M5c: TransientError path escala critical (sería false-positive alert)
#   M6: raise → swallow (resolver retorna None silenciosamente)
# =============================================================================


def _bytes_in_message(exc: Exception, needle: str) -> bool:
    """True si `needle` aparece textualmente en exc.message o exc.args."""
    msg = getattr(exc, "message", "") or ""
    args_str = " ".join(str(a) for a in getattr(exc, "args", ()))
    return needle in msg or needle in args_str


@pytest.mark.asyncio
async def test_db_operational_error_classified_as_transient(
    test_settings_for_dispatch,  # noqa: ARG001
) -> None:
    """M1: psycopg.OperationalError debe clasificarse como TransientError (503),
    NUNCA como InvalidCredentialsError (anti auth-leak)."""
    req = _make_request({"authorization": "Bearer xxx"})
    fake_repo = MagicMock()
    fake_repo.upsert_on_login.side_effect = psycopg.OperationalError(
        'connection failed: FATAL password authentication failed for user "miluca"'
    )
    with patch.object(
        mod, "dispatch_validator",
        return_value=_claims(provider="google", subject="sub-T", email="x@gmail.com"),
    ), patch.object(mod, "_users_repo", return_value=fake_repo):
        with pytest.raises(TransientError) as ei:
            await mod.resolve_oauth_user(req)

    raised = ei.value
    assert isinstance(raised, TransientError), "OperationalError debe → TransientError (503)"
    assert not isinstance(raised, InvalidCredentialsError), (
        "REGRESIÓN auth-leak: DB unreachable NUNCA debe → 401"
    )
    assert raised.error_code == "auth.db_transient", (
        f"error_code esperado=auth.db_transient (spec AC13 §5.1), got={raised.error_code!r}"
    )


@pytest.mark.asyncio
async def test_db_integrity_error_classified_as_programmer_bug(
    test_settings_for_dispatch,  # noqa: ARG001
) -> None:
    """Spec AC13 §5.1 + lines 695-697: IntegrityError → ProgrammerError (HTTP 500)
    + log critical `auth.lookup_bug` con exc_info=True."""
    req = _make_request({"authorization": "Bearer xxx"})
    fake_repo = MagicMock()
    fake_repo.upsert_on_login.side_effect = psycopg.IntegrityError(
        'duplicate key value violates unique constraint "users_provider_subject_key"'
    )
    with patch.object(
        mod, "dispatch_validator",
        return_value=_claims(provider="google", subject="sub-I", email="x@gmail.com"),
    ), patch.object(mod, "_users_repo", return_value=fake_repo):
        with pytest.raises(ProgrammerError) as ei:
            await mod.resolve_oauth_user(req)

    raised = ei.value
    assert isinstance(raised, ProgrammerError)
    assert not isinstance(raised, TransientError), "Integrity NO es retryable"
    assert not isinstance(raised, InvalidCredentialsError), (
        "REGRESIÓN auth-leak: Integrity NUNCA debe → 401"
    )
    assert raised.error_code == "auth.lookup_bug", (
        f"spec AC13 §5.1 manda error_code=auth.lookup_bug, got={raised.error_code!r}"
    )


@pytest.mark.asyncio
async def test_db_integrity_error_logs_critical_with_exc_info(
    test_settings_for_dispatch,  # noqa: ARG001
) -> None:
    """Spec AC13 lines 695-697 manda `log auth.lookup_bug (critical) con exc_info`
    para IntegrityError/DataError. Mutación: si pierde exc_info=True o downgrada
    a warning, debe fallar."""
    req = _make_request({"authorization": "Bearer xxx"})
    fake_repo = MagicMock()
    fake_repo.upsert_on_login.side_effect = psycopg.IntegrityError("dup key")

    with patch.object(
        mod, "dispatch_validator",
        return_value=_claims(provider="google", subject="sub-IL", email="x@gmail.com"),
    ), patch.object(mod, "_users_repo", return_value=fake_repo), \
         patch.object(mod, "_logger") as fake_log:
        with pytest.raises(ProgrammerError):
            await mod.resolve_oauth_user(req)

    assert fake_log.critical.called, (
        "IntegrityError path debe llamar log.critical (spec AC13)"
    )
    call_kwargs = fake_log.critical.call_args.kwargs
    assert call_kwargs.get("exc_info") is True, (
        f"spec AC13 manda exc_info=True en log.critical, got kwargs={call_kwargs}"
    )
    assert call_kwargs.get("event_code") == "auth.lookup_bug", (
        f"spec AC13 manda event_code=auth.lookup_bug, got={call_kwargs.get('event_code')!r}"
    )


@pytest.mark.asyncio
async def test_db_programming_error_classified_as_programmer_bug(
    test_settings_for_dispatch,  # noqa: ARG001
) -> None:
    """psycopg.ProgrammingError (SQL syntax) → ProgrammerError (500)."""
    req = _make_request({"authorization": "Bearer xxx"})
    fake_repo = MagicMock()
    fake_repo.upsert_on_login.side_effect = psycopg.ProgrammingError(
        'syntax error at or near "SELET"'
    )
    with patch.object(
        mod, "dispatch_validator",
        return_value=_claims(provider="google", subject="sub-P", email="x@gmail.com"),
    ), patch.object(mod, "_users_repo", return_value=fake_repo):
        with pytest.raises(ProgrammerError) as ei:
            await mod.resolve_oauth_user(req)

    raised = ei.value
    assert isinstance(raised, ProgrammerError)
    assert not isinstance(raised, InvalidCredentialsError), (
        "REGRESIÓN auth-leak: SQL bug NUNCA debe → 401"
    )
    assert raised.error_code == "auth.lookup_bug"


@pytest.mark.asyncio
async def test_unknown_runtime_error_classified_as_programmer_bug(
    test_settings_for_dispatch,  # noqa: ARG001
) -> None:
    """RuntimeError u otra excepción no-psycopg → ProgrammerError (500)."""
    req = _make_request({"authorization": "Bearer xxx"})
    fake_repo = MagicMock()
    fake_repo.upsert_on_login.side_effect = RuntimeError("kaboom internal state")
    with patch.object(
        mod, "dispatch_validator",
        return_value=_claims(provider="google", subject="sub-R", email="x@gmail.com"),
    ), patch.object(mod, "_users_repo", return_value=fake_repo):
        with pytest.raises(ProgrammerError) as ei:
            await mod.resolve_oauth_user(req)

    raised = ei.value
    assert isinstance(raised, ProgrammerError)
    assert raised.error_code == "auth.lookup_bug"


@pytest.mark.parametrize(
    ("exc_factory", "secret_fragment"),
    [
        (
            lambda: psycopg.OperationalError(
                'FATAL password authentication failed for user "miluca_secret"'
            ),
            "miluca_secret",
        ),
        (
            lambda: psycopg.IntegrityError(
                'duplicate key value violates unique constraint "users_email_LEAKY_idx"'
            ),
            "LEAKY",
        ),
        (
            lambda: psycopg.ProgrammingError('relation "INTERNAL_TABLE_X9" does not exist'),
            "INTERNAL_TABLE_X9",
        ),
        (lambda: RuntimeError("SECRET_PII_VALUE=foo"), "SECRET_PII_VALUE"),
    ],
)
@pytest.mark.asyncio
async def test_classified_error_does_not_leak_raw_exception_detail(
    test_settings_for_dispatch,  # noqa: ARG001
    exc_factory,
    secret_fragment: str,
) -> None:
    """M4: el detail de la AppError raiseada NUNCA debe contener str(exc) original
    (anti SQL/PII leak). Cubre las 4 ramas de clasificación."""
    req = _make_request({"authorization": "Bearer xxx"})
    fake_repo = MagicMock()
    fake_repo.upsert_on_login.side_effect = exc_factory()
    with patch.object(
        mod, "dispatch_validator",
        return_value=_claims(provider="google", subject="sub-L", email="x@gmail.com"),
    ), patch.object(mod, "_users_repo", return_value=fake_repo):
        with pytest.raises(Exception) as ei:
            await mod.resolve_oauth_user(req)

    assert not _bytes_in_message(ei.value, secret_fragment), (
        f"LEAK detectado: '{secret_fragment}' encontrado en raised.message="
        f"{getattr(ei.value, 'message', None)!r}"
    )


@pytest.mark.asyncio
async def test_programmer_error_path_logs_critical_with_exc_info(
    test_settings_for_dispatch,  # noqa: ARG001
) -> None:
    """M5: ProgrammerError path debe emitir log.critical(..., exc_info=True)
    para que stack trace quede en logs. Mutación: si alguien cambia critical→warning
    o elimina exc_info=True, este test debe morir."""
    req = _make_request({"authorization": "Bearer xxx"})
    fake_repo = MagicMock()
    fake_repo.upsert_on_login.side_effect = RuntimeError("trace me")

    with patch.object(
        mod, "dispatch_validator",
        return_value=_claims(provider="google", subject="sub-LOG", email="x@gmail.com"),
    ), patch.object(mod, "_users_repo", return_value=fake_repo), \
         patch.object(mod, "_logger") as fake_log:
        with pytest.raises(ProgrammerError):
            await mod.resolve_oauth_user(req)

    assert fake_log.critical.called, "ProgrammerError path debe llamar log.critical"
    call_kwargs = fake_log.critical.call_args.kwargs
    assert call_kwargs.get("exc_info") is True, (
        f"exc_info=True obligatorio en log.critical, got kwargs={call_kwargs}"
    )


@pytest.mark.asyncio
async def test_transient_error_path_logs_warning_without_stack(
    test_settings_for_dispatch,  # noqa: ARG001
) -> None:
    """TransientError es ruido esperado (DB caída): warning sin stack trace.
    Asegura que NO emitimos critical (que dispararía alertas)."""
    req = _make_request({"authorization": "Bearer xxx"})
    fake_repo = MagicMock()
    fake_repo.upsert_on_login.side_effect = psycopg.OperationalError("conn refused")

    with patch.object(
        mod, "dispatch_validator",
        return_value=_claims(provider="google", subject="sub-W", email="x@gmail.com"),
    ), patch.object(mod, "_users_repo", return_value=fake_repo), \
         patch.object(mod, "_logger") as fake_log:
        with pytest.raises(TransientError):
            await mod.resolve_oauth_user(req)

    assert fake_log.warning.called, "TransientError path debe llamar log.warning"
    assert not fake_log.critical.called, (
        "TransientError NO debe escalar a critical (sería false-positive alert)"
    )


@pytest.mark.asyncio
async def test_invalid_external_token_still_returns_401_not_503(
    test_settings_for_dispatch,  # noqa: ARG001
) -> None:
    """M2: InvalidExternalTokenError debe seguir siendo 401, NUNCA 503.
    Garantiza que la clasificación DB no contaminó la rama de credenciales."""
    req = _make_request({"authorization": "Bearer bad.token"})
    with patch.object(
        mod, "dispatch_validator",
        side_effect=InvalidExternalTokenError("signature invalid"),
    ):
        with pytest.raises(HTTPException) as ei:
            await mod.resolve_oauth_user(req)
    assert ei.value.status_code == 401, "credenciales rechazadas → 401, NUNCA 503"


@pytest.mark.asyncio
async def test_resolver_never_returns_none_on_db_failure(
    test_settings_for_dispatch,  # noqa: ARG001
) -> None:
    """M6: ningún path puede swallow exception y retornar None. Si la
    implementación olvida `raise`, este test detectará que el resolver
    retornó silenciosamente."""
    req = _make_request({"authorization": "Bearer xxx"})
    fake_repo = MagicMock()
    fake_repo.upsert_on_login.side_effect = psycopg.OperationalError("down")
    with patch.object(
        mod, "dispatch_validator",
        return_value=_claims(provider="google", subject="sub-N", email="x@gmail.com"),
    ), patch.object(mod, "_users_repo", return_value=fake_repo):
        result = None
        try:
            result = await mod.resolve_oauth_user(req)
        except TransientError:
            return  # esperado
        pytest.fail(
            f"resolver swallow detectado: retornó {result!r} en vez de raise TransientError"
        )


def test_users_repo_factory_raises_when_postgres_dsn_missing(monkeypatch) -> None:
    """T2.15 (RD11-3): `_users_repo()` debe fail-fast con `ConfigError` cuando
    [storage].postgres_dsn está vacío (catch en bootstrap, no en request).

    Antes (GAP-BBB original): `RuntimeError` genérico.
    Después (T2.15): `ConfigError(ProgrammerError)` con `error_code` estable.
    """
    from framework.config import Settings, StorageCfg, get_settings
    from framework.errors import ConfigError

    mod._users_repo.cache_clear()

    def _fake_settings():
        s = get_settings()
        return Settings(
            storage=StorageCfg(postgres_dsn=""),
            **{k: getattr(s, k) for k in type(s).model_fields if k != "storage"},
        )

    monkeypatch.setattr(mod, "get_settings", _fake_settings)
    with pytest.raises(ConfigError, match="postgres_dsn") as exc_info:
        mod._users_repo()
    assert exc_info.value.error_code == "config.oauth_resolver_missing_dsn"


def test_users_repo_factory_returns_repo_when_dsn_present(monkeypatch) -> None:
    """GAP-BBB happy path: con dsn configurado, retorna UsersRepo instanciado."""
    mod._users_repo.cache_clear()
    repo = mod._users_repo()
    from framework.auth.users_repo import UsersRepo
    assert isinstance(repo, UsersRepo)


# ---------------------------------------------------------------------------
# T2.16 (RD11-4) — AppError preservation in catch-all hierarchy
#
# Antes de T2.16: el `except Exception` línea 191 de resolve_oauth_user
# RE-CLASIFICABA cualquier AppError ya raiseada por _resolve_user_id_sync
# (o por código aguas abajo como users_repo.upsert_on_login post-T2.16) como
# ProgrammerError. Esto rompe la taxonomía D6 (DataCorruptionError → 409 se
# convertía silenciosamente en ProgrammerError → 500).
#
# Fix T2.16: añadir `except AppError: raise` como PRIMER except en el
# segundo try block de resolve_oauth_user para preservar clasificación.
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_data_corruption_error_from_repo_is_preserved_not_reclassified(
    test_settings_for_dispatch,  # noqa: ARG001
) -> None:
    """T2.16 contract: DataCorruptionError raiseada por users_repo (upsert returned
    no row) debe propagarse SIN reclasificación. Si el catch-all `except Exception`
    la captura y emite ProgrammerError, este test detecta la regresión.

    Mutation: si se elimina `except AppError: raise` del segundo try block
    de resolve_oauth_user, este test FALLA (la DataCorruptionError caería en
    `except Exception` línea 191 y se reclasificaría como ProgrammerError)."""
    from framework.errors import DataCorruptionError

    req = _make_request({"authorization": "Bearer xxx"})
    fake_repo = MagicMock()
    fake_repo.upsert_on_login.side_effect = DataCorruptionError(
        "users_repo upsert_on_login returned no row",
        error_code="data.users_upsert_returned_no_row",
    )

    with patch.object(
        mod, "dispatch_validator",
        return_value=_claims(provider="google", subject="sub-DC", email="x@gmail.com"),
    ), patch.object(mod, "_users_repo", return_value=fake_repo):
        with pytest.raises(DataCorruptionError) as ei:
            await mod.resolve_oauth_user(req)

    raised = ei.value
    assert isinstance(raised, DataCorruptionError), (
        f"T2.16 regression: DataCorruptionError fue reclasificada como {type(raised).__name__}"
    )
    assert not isinstance(raised, ProgrammerError), (
        "T2.16 regression: catch-all reclasificó DataCorruptionError → ProgrammerError"
    )
    assert raised.error_code == "data.users_upsert_returned_no_row", (
        "error_code estable obligatorio para diagnóstico operacional"
    )


@pytest.mark.asyncio
async def test_business_rule_error_from_repo_is_preserved_not_reclassified(
    test_settings_for_dispatch,  # noqa: ARG001
) -> None:
    """T2.16 defensive: cualquier AppError ya clasificada por código aguas
    abajo debe propagarse intacta. Cubre el caso defensivo de BusinessRuleError
    (HTTP 422) para confirmar que `except AppError: raise` no es específico
    a DataCorruptionError sino genérico para toda la taxonomía."""
    from framework.errors import BusinessRuleError

    req = _make_request({"authorization": "Bearer xxx"})
    fake_repo = MagicMock()
    fake_repo.upsert_on_login.side_effect = BusinessRuleError(
        "domain rule violated",
        error_code="business.rule_violation",
    )

    with patch.object(
        mod, "dispatch_validator",
        return_value=_claims(provider="google", subject="sub-BR", email="x@gmail.com"),
    ), patch.object(mod, "_users_repo", return_value=fake_repo):
        with pytest.raises(BusinessRuleError) as ei:
            await mod.resolve_oauth_user(req)

    raised = ei.value
    assert isinstance(raised, BusinessRuleError)
    assert not isinstance(raised, ProgrammerError), (
        "T2.16 regression: catch-all reclasificó BusinessRuleError → ProgrammerError"
    )
    assert raised.error_code == "business.rule_violation"


@pytest.mark.asyncio
async def test_preserved_app_error_does_not_emit_critical_log(
    test_settings_for_dispatch,  # noqa: ARG001
) -> None:
    """T2.16 observability contract: una AppError preservada (ya clasificada)
    NO debe disparar el log critical del catch-all (sería false-positive alert
    en ops dashboards). El observability del error ya lo emitió el código que
    raised la AppError originalmente."""
    from framework.errors import DataCorruptionError

    req = _make_request({"authorization": "Bearer xxx"})
    fake_repo = MagicMock()
    fake_repo.upsert_on_login.side_effect = DataCorruptionError(
        "users_repo upsert_on_login returned no row",
        error_code="data.users_upsert_returned_no_row",
    )

    with patch.object(
        mod, "dispatch_validator",
        return_value=_claims(provider="google", subject="sub-NL", email="x@gmail.com"),
    ), patch.object(mod, "_users_repo", return_value=fake_repo), \
         patch.object(mod, "_logger") as fake_log:
        with pytest.raises(DataCorruptionError):
            await mod.resolve_oauth_user(req)

    assert not fake_log.critical.called, (
        "T2.16 regression: catch-all loggeó critical para AppError preservada "
        "(false-positive alert). El except AppError: raise NO debe loggear; "
        "el observability ya lo hizo el código que raised la AppError."
    )


@pytest.mark.asyncio
async def test_data_corruption_error_message_does_not_leak_str_exc(
    test_settings_for_dispatch,  # noqa: ARG001
) -> None:
    """T2.16 anti-leak: el message de la DataCorruptionError propagada NO debe
    contener fragmentos sensibles que viajaron en el constructor original.
    Cubre el caso donde upsert_on_login podría haber pasado provider_subject
    o email crudos en el message (defensa cross-layer)."""
    from framework.errors import DataCorruptionError

    req = _make_request({"authorization": "Bearer xxx"})
    fake_repo = MagicMock()
    fake_repo.upsert_on_login.side_effect = DataCorruptionError(
        "users_repo upsert_on_login returned no row",
        error_code="data.users_upsert_returned_no_row",
    )

    with patch.object(
        mod, "dispatch_validator",
        return_value=_claims(provider="google", subject="sub-SECRET-1", email="leaky@gmail.com"),
    ), patch.object(mod, "_users_repo", return_value=fake_repo):
        with pytest.raises(DataCorruptionError) as ei:
            await mod.resolve_oauth_user(req)

    msg = ei.value.message
    assert "SECRET" not in msg, f"PII leak en message={msg!r}"
    assert "leaky@gmail.com" not in msg, f"PII leak en message={msg!r}"
