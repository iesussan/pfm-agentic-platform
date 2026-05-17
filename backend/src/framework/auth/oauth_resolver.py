"""oauth_resolver — Modelo A federación pura.

Implementa el `AuthResolver` para `auth-oauth@v0.1.0`:

    Bearer <id_token>
        ↓
    dispatch_validator (decodifica iss → enruta a Google/Microsoft validator)
        ↓
    validador (verifica firma RS256 vía JWKS cacheado, claims iss/aud/exp/email)
        ↓
    UserLookupCache: ¿(provider, subject) → user_id existe y email matchea?
        ├─ HIT  → usar user_id cacheado (sin DB hit)
        └─ MISS → users_repo.upsert_on_login (DB hit) + cache set
        ↓
    set_rls_guc(user_id) — `SET LOCAL app.current_user_id` (no-op funcional
                            en v0.1.0 por owner-bypass; forward-compat para v0.2.0)
        ↓
    CurrentUser

Cualquier excepción → HTTP 401 con detail genérico (no filtramos info).
Excepción: Google `email_verified=false` → HTTP 403.

Activación: `[auth].resolver = "framework.auth.oauth_resolver:resolve_oauth_user"` en TOML.
"""

from __future__ import annotations

import asyncio
from functools import lru_cache

import psycopg
from fastapi import HTTPException, Request, status

from framework.auth.current_user import CurrentUser
from framework.auth.external_jwks import ExternalJWKSCache
from framework.auth.external_validators import (
    EmailNotVerifiedError,
    InvalidExternalTokenError,
    ProviderClaims,
    dispatch_validator,
)
from framework.auth.lookup_cache import UserLookupCache
from framework.auth.users_repo import UsersRepo
from framework.config import get_settings
from framework.errors import (
    AppError,
    ConfigError,
    ProgrammerError,
    TransientError,
)
from framework.utils.logging import get_logger

_BEARER_PREFIX = "Bearer "
_logger = get_logger(component="auth.oauth_resolver")


# ---------------------------------------------------------------------------
# Singletons (un proceso → una cache)
# ---------------------------------------------------------------------------
@lru_cache(maxsize=1)
def _jwks_cache() -> ExternalJWKSCache:
    return ExternalJWKSCache()


@lru_cache(maxsize=1)
def _lookup_cache() -> UserLookupCache:
    return UserLookupCache()


@lru_cache(maxsize=1)
def _users_repo() -> UsersRepo:
    settings = get_settings()
    if not settings.storage.postgres_dsn:
        # T2.15 (RD11-3): bootstrap-time config error, fail-fast con clasificación
        # taxonómica. Antes era RuntimeError genérico — ahora ConfigError(ProgrammerError)
        # → HTTP 500, error_code estable para diagnóstico.
        raise ConfigError(
            "framework.auth.oauth_resolver requires [storage].postgres_dsn configured",
            error_code="config.oauth_resolver_missing_dsn",
        )
    return UsersRepo(settings.storage.postgres_dsn)


# ---------------------------------------------------------------------------
# HTTP error helpers
# ---------------------------------------------------------------------------
def _unauthorized(detail: str = "invalid or missing credentials") -> HTTPException:
    return HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail=detail,
        headers={"WWW-Authenticate": "Bearer"},
    )


def _forbidden(detail: str) -> HTTPException:
    return HTTPException(
        status_code=status.HTTP_403_FORBIDDEN,
        detail=detail,
    )


def _extract_bearer(request: Request) -> str:
    auth = request.headers.get("authorization") or request.headers.get("Authorization")
    if not auth or not auth.startswith(_BEARER_PREFIX):
        raise _unauthorized()
    token = auth[len(_BEARER_PREFIX):].strip()
    if not token:
        raise _unauthorized()
    return token


# ---------------------------------------------------------------------------
# Lookup helper (cache + upsert)
# ---------------------------------------------------------------------------
def _resolve_user_id_sync(claims: ProviderClaims) -> tuple[str, str, str]:
    """Sync helper que retorna (user_id, email, display_name) usando cache + upsert.

    Se separa en sync porque psycopg v3 sync se envuelve en `asyncio.to_thread`
    desde el caller async.
    """
    cache = _lookup_cache()
    cached = cache.get(claims.provider, claims.subject)
    if cached is not None and cached.email == claims.email:
        # Cache hit con email consistente → skip DB
        return cached.user_id, cached.email, claims.name

    # Cache miss o email mismatch → upsert en DB
    user_row = _users_repo().upsert_on_login(
        provider=claims.provider,
        provider_subject=claims.subject,
        email=claims.email,
        display_name=claims.name,
        picture_url=claims.picture,
    )
    # Refresh cache con datos frescos
    cache.set(claims.provider, claims.subject, user_row.id, user_row.email)
    return user_row.id, user_row.email, user_row.display_name or claims.name


# ---------------------------------------------------------------------------
# Public resolver (registrado en [auth].resolver del TOML)
# ---------------------------------------------------------------------------
async def resolve_oauth_user(request: Request) -> CurrentUser:
    """Resolver Modelo A — valida id_token externo + lookup user + retorna CurrentUser."""
    token = _extract_bearer(request)

    settings = get_settings()
    try:
        claims = await dispatch_validator(token, settings, _jwks_cache())
    except EmailNotVerifiedError:
        raise _forbidden("email not verified by provider")
    except InvalidExternalTokenError as exc:
        raise _unauthorized(str(exc))

    try:
        user_id, email, display_name = await asyncio.to_thread(
            _resolve_user_id_sync, claims
        )
    except AppError:
        # T2.16 (RD11-4): preserva clasificación de cualquier AppError ya raiseada
        # por _resolve_user_id_sync o por código aguas abajo (ej. users_repo.upsert_on_login
        # raises DataCorruptionError post-T2.16). Sin este except, el catch-all
        # `except Exception` línea ~191 reclasificaría toda AppError como
        # ProgrammerError, perdiendo la taxonomía D6 (DataCorruptionError → 409 se
        # convertiría silenciosamente en 500). NO loggear aquí: el observability
        # ya lo emitió el código que raised la AppError originalmente — loggear
        # otra vez sería ruido + falso positivo de alerta (test
        # `test_preserved_app_error_does_not_emit_critical_log` enforza esto).
        raise
    except psycopg.OperationalError as exc:
        # DB unreachable / connection refused / auth-to-DB failed.
        # Spec AC13 §5.1: log `auth.db_transient` (warning) → HTTP 503 retry=true.
        # Anti auth-leak (T2.7 M1): NO usar str(exc) en detail (puede contener
        # credenciales de DB, hostnames, fragmentos SQL).
        _logger.warning(
            "auth: db unreachable during user lookup",
            event_code="auth.db_transient",
            provider=claims.provider,
            exc_type=type(exc).__name__,
        )
        raise TransientError(
            "user lookup unavailable",
            error_code="auth.db_transient",
        ) from exc
    except (psycopg.IntegrityError, psycopg.DataError) as exc:
        # Spec AC13 §5.1 + lines 695-697: IntegrityError/DataError →
        # log `auth.lookup_bug` critical (exc_info=True) → HTTP 500.
        # Semánticamente cuestionable (race condition en upsert podría ser 409),
        # pero spec aprobada manda 500 vía ProgrammerError. Documentado como
        # CONCERN-5 (revisión semántica futura).
        # Anti SQL-leak (T2.7 M4): detail genérico, sólo type(exc).__name__.
        _logger.critical(
            "auth: integrity violation during user lookup",
            exc_info=True,
            event_code="auth.lookup_bug",
            provider=claims.provider,
            exc_type=type(exc).__name__,
        )
        raise ProgrammerError(
            "user lookup bug",
            error_code="auth.lookup_bug",
        ) from exc
    except Exception as exc:  # noqa: BLE001 — boundary: catch-all clasificado como bug
        # Spec AC13 §5.1 line 65 + lines 699-701: "cualquier otro → re-raise
        # (no captura ciega) / handler global la convierte en 500 (vía ProgrammerError
        # o catch-all final)". Capturamos explícito para clasificar como ProgrammerError
        # con error_code estable y log critical+exc_info.
        # Anti leak: detail genérico, str(exc) jamás se propaga.
        _logger.critical(
            "auth: unclassified exception during user lookup",
            exc_info=True,
            event_code="auth.lookup_bug",
            provider=claims.provider,
            exc_type=type(exc).__name__,
        )
        raise ProgrammerError(
            "user lookup bug",
            error_code="auth.lookup_bug",
        ) from exc

    name_parts = display_name.split(" ", 1) if display_name else ["", ""]
    first = name_parts[0]
    last = name_parts[1] if len(name_parts) > 1 else ""

    return CurrentUser(
        user_id=user_id,
        email=email,
        name=first,
        last_name=last,
        auth_scheme=claims.provider,
    )
