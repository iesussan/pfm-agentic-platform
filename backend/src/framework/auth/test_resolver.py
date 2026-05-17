"""test_resolver — ruta de autenticación test-only para Playwright.

Implementación de `qa-e2e@v0.1.0` (ADR-003). Ver `FEATURES/qa-e2e/spec.md §3.2`.

Esta es una **ruta de autenticación paralela** al `oauth_resolver` real,
exclusivamente para tests E2E. NO desactiva ni modifica la auth productiva.

Activación: `[auth].resolver = "framework.auth.test_resolver:resolve_test_user"`
en `config/playwright.toml`. Cualquier otra config TOML apunta al resolver
productivo y este módulo NUNCA se carga.

Contrato:
    Bearer <jwt-alg-none>
        ↓
    decode payload (sin validar firma)
        ↓
    cache lookup por sub → user_id
        ├─ HIT  → usar user_id cacheado
        └─ MISS → INSERT ON CONFLICT con provider='test' (SQL raw)
                  + cache set
        ↓
    CurrentUser(auth_scheme="test")

Defense-in-depth (6 capas — ADR-003):
- L1: archivo separado de oauth_resolver.py / users_repo.py.
- L2: solo se carga si TOML lo apunta explícitamente.
- L3: guard import-time `ConfigError` si environment == "prod".
- L4: banner ASCII log al primer request.
- L5: CI gate (deuda v0.2.0).
- L6: Docker multi-stage excluye este archivo (deuda v0.2.0).

D4: usa SQL raw en lugar de `users_repo.upsert_on_login` porque ese método
valida `provider in {"google","microsoft"}` — esa validación es correcta
en código productivo y no debe relajarse.

D13 (auth-oauth@0.1.2): el CHECK constraint `users_provider_chk` se extendió
a `{google, microsoft, test}` vía migration 008 para permitir las filas
emitidas por este resolver.
"""

from __future__ import annotations

import base64
import json
import logging
import threading
from datetime import datetime, timezone
from typing import Any

import psycopg
from fastapi import HTTPException, Request, status

from framework.auth.current_user import CurrentUser
from framework.config import get_settings
from framework.errors import ConfigError, DataCorruptionError

_logger = logging.getLogger(__name__)
_BEARER_PREFIX = "Bearer "
_PROVIDER_LITERAL = "test"

# Cache process-local (sub → user_id). D12.
_test_user_cache: dict[str, str] = {}
_cache_lock = threading.Lock()

# Banner log idempotente (solo se loguea una vez por proceso).
_banner_shown = False
_banner_lock = threading.Lock()


# ---------------------------------------------------------------------------
# T1.3 — Guard runtime anti-prod
# ---------------------------------------------------------------------------
def _check_environment() -> None:
    """Aborta el import del módulo si environment == prod.

    Invocado en import-time (al final del módulo). Mockeable en tests
    monkey-patcheando `get_settings` antes de un reload.
    """
    settings = get_settings()
    if settings.app.environment == "prod":
        raise ConfigError(
            "test_resolver loaded in prod — refusing. "
            "Check config/[auth].resolver and [app].environment.",
            error_code="config.test_resolver_in_prod",
        )


# ---------------------------------------------------------------------------
# L4 — Loud logging
# ---------------------------------------------------------------------------
def _emit_banner() -> None:
    """Imprime banner ASCII una sola vez por proceso."""
    global _banner_shown
    with _banner_lock:
        if _banner_shown:
            return
        _banner_shown = True
    banner = (
        "\n"
        "============================================================\n"
        "⚠️  TEST AUTH RESOLVER ACTIVE — DO NOT EXPOSE PUBLICLY  ⚠️\n"
        "Bypass authentication is active for E2E tests only.\n"
        "Environment: %s | Provider literal: %s\n"
        "============================================================"
    )
    _logger.warning(banner, get_settings().app.environment, _PROVIDER_LITERAL)


# ---------------------------------------------------------------------------
# HTTP error helpers
# ---------------------------------------------------------------------------
def _unauthorized(detail: str = "invalid or missing credentials") -> HTTPException:
    return HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail=detail,
        headers={"WWW-Authenticate": "Bearer"},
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
# JWT decode (sin validar firma) — D6
# ---------------------------------------------------------------------------
def _b64url_decode(segment: str) -> bytes:
    pad = "=" * (-len(segment) % 4)
    return base64.urlsafe_b64decode(segment + pad)


def decode_jwt_payload(token: str) -> dict[str, Any]:
    """Decodifica el payload de un JWT estructuralmente válido.

    NO valida firma. Retorna las claims como dict. Cualquier malformación
    (sin 3 partes, base64 inválido, JSON inválido) → 401.
    """
    parts = token.split(".")
    if len(parts) != 3:
        raise _unauthorized("test bearer must be a JWT with 3 segments")
    try:
        payload_bytes = _b64url_decode(parts[1])
        claims = json.loads(payload_bytes.decode("utf-8"))
    except (ValueError, UnicodeDecodeError) as exc:
        raise _unauthorized(f"test bearer payload decode failed: {exc}") from exc
    if not isinstance(claims, dict):
        raise _unauthorized("test bearer payload must be a JSON object")
    return claims


# ---------------------------------------------------------------------------
# D4 — SQL raw upsert con provider='test'
# ---------------------------------------------------------------------------
def _upsert_test_user(sub: str, email: str, display_name: str) -> str:
    """INSERT ON CONFLICT directo en users con provider='test'.

    Retorna el user_id (UUID str). Idempotente por (provider, provider_subject).
    """
    settings = get_settings()
    if not settings.storage.postgres_dsn:
        raise ConfigError(
            "test_resolver requires [storage].postgres_dsn",
            error_code="config.test_resolver_missing_dsn",
        )

    with psycopg.connect(settings.storage.postgres_dsn) as conn, conn.cursor() as cur:
        cur.execute(
            """
            INSERT INTO users (
                email, provider, provider_subject,
                display_name, picture_url, last_login_at
            )
            VALUES (%s, %s, %s, %s, %s, %s)
            ON CONFLICT (provider, provider_subject) DO UPDATE SET
                email         = EXCLUDED.email,
                display_name  = EXCLUDED.display_name,
                last_login_at = EXCLUDED.last_login_at
            RETURNING id
            """,
            (
                email,
                _PROVIDER_LITERAL,
                sub,
                display_name or None,
                None,
                datetime.now(tz=timezone.utc),
            ),
        )
        row = cur.fetchone()
        if row is None:
            raise DataCorruptionError(
                "test_resolver upsert returned no row",
                error_code="data.test_resolver_upsert_no_row",
            )
        conn.commit()
        return str(row[0])


def _resolve_user_id_cached(sub: str, email: str, display_name: str) -> str:
    """Cache hit/miss para evitar DB write por request (D12)."""
    with _cache_lock:
        cached = _test_user_cache.get(sub)
    if cached is not None:
        return cached

    user_id = _upsert_test_user(sub, email, display_name)
    with _cache_lock:
        _test_user_cache[sub] = user_id
    return user_id


# ---------------------------------------------------------------------------
# Public resolver (registrado en [auth].resolver de config/playwright.toml)
# ---------------------------------------------------------------------------
async def resolve_test_user(request: Request) -> CurrentUser:
    """Resolver test-only — decodifica JWT alg=none + lookup user + retorna CurrentUser."""
    _emit_banner()

    token = _extract_bearer(request)
    claims = decode_jwt_payload(token)

    sub = claims.get("sub")
    if not sub or not isinstance(sub, str):
        raise _unauthorized("test bearer missing 'sub' claim")

    email = claims.get("email") or f"test-{sub[:8]}@miluca.local"
    display_name = claims.get("name") or "Test User"

    user_id = _resolve_user_id_cached(sub, email, display_name)

    name_parts = display_name.split(" ", 1)
    first = name_parts[0]
    last = name_parts[1] if len(name_parts) > 1 else ""

    return CurrentUser(
        user_id=user_id,
        email=email,
        name=first,
        last_name=last,
        auth_scheme="test",
    )


# ---------------------------------------------------------------------------
# Import-time guard (T1.3 / L3 ADR-003)
# ---------------------------------------------------------------------------
_check_environment()
