"""external_validators — validación de id_tokens externos (Google + Microsoft).

Modelo A federación pura: el backend valida el `id_token` emitido por el
proveedor en cada request. NO emite tokens propios.

Public API:
    - `dispatch_validator(token, settings, jwks_cache) -> ProviderClaims`
    - `validate_google_id_token(token, jwks_cache, client_id) -> ProviderClaims`
    - `validate_microsoft_id_token(token, jwks_cache, tenant_id, client_id) -> ProviderClaims`

Errores:
    - `InvalidExternalTokenError` para CUALQUIER fallo de validación. Se traduce
      a HTTP 401 al cliente (sin filtrar el motivo concreto, mejor postura de
      seguridad).
    - `EmailNotVerifiedError` para Google `email_verified=false` → traducido a 403.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Literal

import jwt as pyjwt
from jwt.algorithms import RSAAlgorithm

from framework.auth.external_jwks import ExternalJWKSCache, JWKSFetchError
from framework.config import Settings
from framework.errors import InvalidCredentialsError

_GOOGLE_JWKS_URI = "https://www.googleapis.com/oauth2/v3/certs"
_GOOGLE_VALID_ISSUERS = {"accounts.google.com", "https://accounts.google.com"}
_MICROSOFT_ISSUER_TEMPLATE = "https://login.microsoftonline.com/{tenant_id}/v2.0"


def _microsoft_jwks_uri(tenant_id: str) -> str:
    return f"https://login.microsoftonline.com/{tenant_id}/discovery/v2.0/keys"


class InvalidExternalTokenError(InvalidCredentialsError):
    """id_token externo inválido (firma, iss, aud, exp, claim missing, etc.).

    D6 (spec §13 / ADR-004 §1): hereda ``InvalidCredentialsError`` para que el
    handler global mapee a HTTP 401 vía MRO. Nombre se preserva por backward
    compat con consumidores existentes (``oauth_resolver.py`` line 146).
    """

    error_code = "auth.token_rejected"


class EmailNotVerifiedError(InvalidCredentialsError):
    """Google id_token con ``email_verified=false`` — bloqueamos login.

    D6: hereda ``InvalidCredentialsError`` (MRO → HTTP 401 default).
    ``oauth_resolver.py`` line 144 mantiene catch específico para sobreescribir
    a 403 — semánticamente "email no verificado" ≠ "credencial inválida".
    """

    error_code = "auth.email_not_verified"


@dataclass(frozen=True)
class ProviderClaims:
    """Claims relevantes derivados del id_token externo, normalizados."""

    provider: Literal["google", "microsoft"]
    subject: str       # provider_subject — Google sub, Microsoft oid
    email: str
    name: str          # display_name (puede estar vacío)
    picture: str       # picture_url (puede estar vacío)


# ---------------------------------------------------------------------------
# Helpers de decodificación + verificación
# ---------------------------------------------------------------------------
def _decode_unverified(token: str) -> dict[str, Any]:
    """Decodifica el payload del JWT sin verificar firma. Para inspección de iss."""
    try:
        return pyjwt.decode(token, options={"verify_signature": False})
    except pyjwt.DecodeError as exc:
        raise InvalidExternalTokenError("token malformed") from exc


def _decode_unverified_header(token: str) -> dict[str, Any]:
    try:
        return pyjwt.get_unverified_header(token)
    except pyjwt.DecodeError as exc:
        raise InvalidExternalTokenError("token header malformed") from exc


async def _verify_with_jwks(
    *,
    token: str,
    jwks_cache: ExternalJWKSCache,
    jwks_uri: str,
    issuer: str | list[str],
    audience: str,
) -> dict[str, Any]:
    """Valida firma RS256 + iss + aud + exp contra JWKS cacheado."""
    header = _decode_unverified_header(token)
    kid = header.get("kid")
    alg = header.get("alg")
    if alg != "RS256":
        raise InvalidExternalTokenError(f"unexpected alg: {alg!r}")
    if not kid:
        raise InvalidExternalTokenError("token has no kid in header")

    try:
        keys = await jwks_cache.get_keys(jwks_uri)
    except JWKSFetchError as exc:
        raise InvalidExternalTokenError("jwks unavailable") from exc

    matching = next((k for k in keys if k.get("kid") == kid), None)
    if matching is None:
        raise InvalidExternalTokenError(f"no jwk found for kid={kid!r}")

    public_key = RSAAlgorithm.from_jwk(matching)

    try:
        return pyjwt.decode(
            token,
            key=public_key,
            algorithms=["RS256"],
            issuer=issuer,
            audience=audience,
            options={
                "require": ["iss", "aud", "exp", "iat", "sub"],
                "verify_signature": True,
                "verify_exp": True,
                "verify_iat": True,
                "verify_iss": True,
                "verify_aud": True,
            },
        )
    except pyjwt.ExpiredSignatureError as exc:
        raise InvalidExternalTokenError("token expired") from exc
    except pyjwt.InvalidIssuerError as exc:
        raise InvalidExternalTokenError("issuer mismatch") from exc
    except pyjwt.InvalidAudienceError as exc:
        raise InvalidExternalTokenError("audience mismatch") from exc
    except pyjwt.MissingRequiredClaimError as exc:
        raise InvalidExternalTokenError(f"missing claim: {exc}") from exc
    except pyjwt.InvalidTokenError as exc:
        raise InvalidExternalTokenError(str(exc) or "invalid token") from exc


# ---------------------------------------------------------------------------
# Per-provider validators
# ---------------------------------------------------------------------------
async def validate_google_id_token(
    token: str,
    jwks_cache: ExternalJWKSCache,
    client_id: str,
) -> ProviderClaims:
    """Valida un id_token de Google. Raises InvalidExternalTokenError o EmailNotVerifiedError."""
    if not client_id:
        raise InvalidExternalTokenError("google client_id not configured")

    payload = await _verify_with_jwks(
        token=token,
        jwks_cache=jwks_cache,
        jwks_uri=_GOOGLE_JWKS_URI,
        issuer=list(_GOOGLE_VALID_ISSUERS),
        audience=client_id,
    )

    email_verified = payload.get("email_verified")
    if email_verified is not True:
        raise EmailNotVerifiedError("google account email is not verified")

    email = payload.get("email", "")
    if not email:
        raise InvalidExternalTokenError("google token has no email claim")

    return ProviderClaims(
        provider="google",
        subject=str(payload["sub"]),
        email=str(email),
        name=str(payload.get("name", "")),
        picture=str(payload.get("picture", "")),
    )


async def validate_microsoft_id_token(
    token: str,
    jwks_cache: ExternalJWKSCache,
    tenant_id: str,
    client_id: str,
) -> ProviderClaims:
    """Valida un id_token Microsoft single-tenant. Raises InvalidExternalTokenError."""
    if not tenant_id:
        raise InvalidExternalTokenError("microsoft tenant_id not configured")
    if not client_id:
        raise InvalidExternalTokenError("microsoft app_client_id not configured")

    expected_issuer = _MICROSOFT_ISSUER_TEMPLATE.format(tenant_id=tenant_id)
    jwks_uri = _microsoft_jwks_uri(tenant_id)

    payload = await _verify_with_jwks(
        token=token,
        jwks_cache=jwks_cache,
        jwks_uri=jwks_uri,
        issuer=expected_issuer,
        audience=client_id,
    )

    # provider_subject = oid (estable bajo single-tenant)
    oid = payload.get("oid") or payload.get("sub")
    if not oid:
        raise InvalidExternalTokenError("microsoft token has no oid/sub claim")

    # Email fallback: email → preferred_username → upn
    email = (
        payload.get("email")
        or payload.get("preferred_username")
        or payload.get("upn")
        or ""
    )
    if not email:
        raise InvalidExternalTokenError(
            "microsoft token has no email/preferred_username/upn claim"
        )

    return ProviderClaims(
        provider="microsoft",
        subject=str(oid),
        email=str(email),
        name=str(payload.get("name", "")),
        picture="",  # Microsoft single-tenant Modo A no provee photo en id_token
    )


# ---------------------------------------------------------------------------
# Dispatcher: decide qué validator usar según `iss`
# ---------------------------------------------------------------------------
async def dispatch_validator(
    token: str,
    settings: Settings,
    jwks_cache: ExternalJWKSCache,
) -> ProviderClaims:
    """Decodifica iss del token (sin verificar firma) y enruta al validator apropiado."""
    payload = _decode_unverified(token)
    iss = payload.get("iss")
    if not isinstance(iss, str):
        raise InvalidExternalTokenError("token has no iss claim")

    if iss in _GOOGLE_VALID_ISSUERS:
        return await validate_google_id_token(
            token,
            jwks_cache=jwks_cache,
            client_id=settings.auth.google.client_id,
        )

    expected_ms_issuer = _MICROSOFT_ISSUER_TEMPLATE.format(
        tenant_id=settings.auth.microsoft.tenant_id
    )
    if iss == expected_ms_issuer:
        return await validate_microsoft_id_token(
            token,
            jwks_cache=jwks_cache,
            tenant_id=settings.auth.microsoft.tenant_id,
            client_id=settings.auth.microsoft.app_client_id,
        )

    raise InvalidExternalTokenError(f"unknown issuer: {iss!r}")
