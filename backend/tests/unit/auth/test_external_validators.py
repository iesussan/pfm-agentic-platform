"""Unit tests para framework.auth.external_validators.

Estrategia: generamos JWTs reales firmados con una RSA private key controlada
por el test. La JWKS cacheada incluye la public key correspondiente. Esto
permite probar el flujo completo de validación sin tocar Google/Microsoft real.
"""

from __future__ import annotations

import time
from typing import Any

import jwt as pyjwt
import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from jwt.algorithms import RSAAlgorithm

from framework.auth.external_jwks import ExternalJWKSCache, _CacheEntry
from framework.auth.external_validators import (
    EmailNotVerifiedError,
    InvalidExternalTokenError,
    dispatch_validator,
    validate_google_id_token,
    validate_microsoft_id_token,
)


# ---------------------------------------------------------------------------
# Test fixture: RSA keypair + JWK público
# ---------------------------------------------------------------------------
@pytest.fixture(scope="module")
def rsa_keypair() -> tuple[Any, str]:
    """Genera RSA keypair y retorna (private_key_obj, kid)."""
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    return key, "test-kid"


@pytest.fixture(scope="module")
def jwk_public(rsa_keypair) -> dict:
    """Convierte la public key en JWK serialized (formato JWKS) preservando kid."""
    private_key, kid = rsa_keypair
    public_key = private_key.public_key()
    jwk_str = RSAAlgorithm.to_jwk(public_key)
    import json
    jwk = json.loads(jwk_str)
    # to_jwk() no incluye kid/alg/use → los agregamos manualmente
    jwk["kid"] = kid
    jwk["alg"] = "RS256"
    jwk["use"] = "sig"
    return jwk


def _pem_to_jwk(pem_bytes: bytes, kid: str) -> str:
    """Helper legacy (no usado): convierte PEM público a JWK string con kid."""
    public_key = serialization.load_pem_public_key(pem_bytes)
    jwk_str = RSAAlgorithm.to_jwk(public_key)
    import json
    jwk = json.loads(jwk_str)
    jwk["kid"] = kid
    jwk["alg"] = "RS256"
    jwk["use"] = "sig"
    return json.dumps(jwk)


@pytest.fixture
def primed_jwks_cache(jwk_public) -> ExternalJWKSCache:
    """Cache pre-poblada con la public key de test, evita fetch HTTP en tests."""
    cache = ExternalJWKSCache(ttl_seconds=60)
    google_uri = "https://www.googleapis.com/oauth2/v3/certs"
    microsoft_uri = "https://login.microsoftonline.com/test-tenant/discovery/v2.0/keys"
    entry = _CacheEntry(keys=[jwk_public], fetched_at=time.monotonic())
    cache._cache[google_uri] = entry
    cache._cache[microsoft_uri] = entry
    return cache


def _make_token(
    rsa_keypair,
    *,
    iss: str,
    aud: str,
    sub: str = "test-subject",
    extra: dict | None = None,
    exp_offset: int = 3600,
) -> str:
    """Genera un id_token RS256 firmado con la test private key."""
    private_key, kid = rsa_keypair
    pem = private_key.private_bytes(
        encoding=serialization.Encoding.PEM,
        format=serialization.PrivateFormat.PKCS8,
        encryption_algorithm=serialization.NoEncryption(),
    )
    now = int(time.time())
    payload: dict[str, Any] = {
        "iss": iss,
        "aud": aud,
        "sub": sub,
        "iat": now,
        "exp": now + exp_offset,
    }
    if extra:
        payload.update(extra)
    return pyjwt.encode(payload, pem, algorithm="RS256", headers={"kid": kid})


# ---------------------------------------------------------------------------
# Google validator tests
# ---------------------------------------------------------------------------
@pytest.mark.asyncio
async def test_google_valid_token(rsa_keypair, primed_jwks_cache) -> None:
    token = _make_token(
        rsa_keypair,
        iss="https://accounts.google.com",
        aud="my-google-client-id",
        sub="google-sub-123",
        extra={
            "email": "user@gmail.com",
            "email_verified": True,
            "name": "User Test",
            "picture": "https://google.com/photo.jpg",
        },
    )
    claims = await validate_google_id_token(
        token, primed_jwks_cache, client_id="my-google-client-id"
    )
    assert claims.provider == "google"
    assert claims.subject == "google-sub-123"
    assert claims.email == "user@gmail.com"
    assert claims.name == "User Test"
    assert claims.picture == "https://google.com/photo.jpg"


@pytest.mark.asyncio
async def test_google_email_not_verified_raises_special(rsa_keypair, primed_jwks_cache) -> None:
    token = _make_token(
        rsa_keypair,
        iss="accounts.google.com",
        aud="my-google-client-id",
        extra={"email": "x@gmail.com", "email_verified": False},
    )
    with pytest.raises(EmailNotVerifiedError):
        await validate_google_id_token(token, primed_jwks_cache, client_id="my-google-client-id")


@pytest.mark.asyncio
async def test_google_wrong_audience_rejected(rsa_keypair, primed_jwks_cache) -> None:
    token = _make_token(
        rsa_keypair,
        iss="accounts.google.com",
        aud="wrong-audience",
        extra={"email": "x@gmail.com", "email_verified": True},
    )
    with pytest.raises(InvalidExternalTokenError, match="audience"):
        await validate_google_id_token(token, primed_jwks_cache, client_id="my-google-client-id")


@pytest.mark.asyncio
async def test_google_expired_rejected(rsa_keypair, primed_jwks_cache) -> None:
    token = _make_token(
        rsa_keypair,
        iss="accounts.google.com",
        aud="my-google-client-id",
        extra={"email": "x@gmail.com", "email_verified": True},
        exp_offset=-10,
    )
    with pytest.raises(InvalidExternalTokenError, match="expired"):
        await validate_google_id_token(token, primed_jwks_cache, client_id="my-google-client-id")


@pytest.mark.asyncio
async def test_google_no_email_claim_rejected(rsa_keypair, primed_jwks_cache) -> None:
    token = _make_token(
        rsa_keypair,
        iss="accounts.google.com",
        aud="my-google-client-id",
        extra={"email_verified": True},
    )
    with pytest.raises(InvalidExternalTokenError, match="email"):
        await validate_google_id_token(token, primed_jwks_cache, client_id="my-google-client-id")


# ---------------------------------------------------------------------------
# Microsoft validator tests
# ---------------------------------------------------------------------------
@pytest.mark.asyncio
async def test_microsoft_valid_token(rsa_keypair, primed_jwks_cache) -> None:
    tenant_id = "test-tenant"
    token = _make_token(
        rsa_keypair,
        iss=f"https://login.microsoftonline.com/{tenant_id}/v2.0",
        aud="my-ms-client-id",
        sub="ms-sub-1",
        extra={
            "oid": "00000000-0000-0000-0000-000000000aaa",
            "email": "user@org.com",
            "name": "User MS",
        },
    )
    claims = await validate_microsoft_id_token(
        token, primed_jwks_cache, tenant_id=tenant_id, client_id="my-ms-client-id"
    )
    assert claims.provider == "microsoft"
    assert claims.subject == "00000000-0000-0000-0000-000000000aaa"  # oid wins over sub
    assert claims.email == "user@org.com"


@pytest.mark.asyncio
async def test_microsoft_email_fallback_preferred_username(rsa_keypair, primed_jwks_cache) -> None:
    tenant_id = "test-tenant"
    token = _make_token(
        rsa_keypair,
        iss=f"https://login.microsoftonline.com/{tenant_id}/v2.0",
        aud="my-ms-client-id",
        extra={
            "oid": "ms-oid",
            "preferred_username": "user@org.com",
            "name": "Fallback User",
        },
    )
    claims = await validate_microsoft_id_token(
        token, primed_jwks_cache, tenant_id=tenant_id, client_id="my-ms-client-id"
    )
    assert claims.email == "user@org.com"


@pytest.mark.asyncio
async def test_microsoft_wrong_tenant_rejected(rsa_keypair, primed_jwks_cache) -> None:
    token = _make_token(
        rsa_keypair,
        iss="https://login.microsoftonline.com/OTRO-tenant/v2.0",
        aud="my-ms-client-id",
        extra={"oid": "x", "email": "y@z.com"},
    )
    with pytest.raises(InvalidExternalTokenError, match="issuer"):
        await validate_microsoft_id_token(
            token, primed_jwks_cache, tenant_id="test-tenant", client_id="my-ms-client-id"
        )


@pytest.mark.asyncio
async def test_microsoft_no_email_no_upn_rejected(rsa_keypair, primed_jwks_cache) -> None:
    tenant_id = "test-tenant"
    token = _make_token(
        rsa_keypair,
        iss=f"https://login.microsoftonline.com/{tenant_id}/v2.0",
        aud="my-ms-client-id",
        extra={"oid": "x", "name": "no email user"},
    )
    with pytest.raises(InvalidExternalTokenError, match="email"):
        await validate_microsoft_id_token(
            token, primed_jwks_cache, tenant_id=tenant_id, client_id="my-ms-client-id"
        )


# ---------------------------------------------------------------------------
# Dispatcher tests
# ---------------------------------------------------------------------------
@pytest.mark.asyncio
async def test_dispatch_routes_google(rsa_keypair, primed_jwks_cache, test_settings_for_dispatch) -> None:
    settings = test_settings_for_dispatch
    token = _make_token(
        rsa_keypair,
        iss="https://accounts.google.com",
        aud=settings.auth.google.client_id,
        extra={"email": "g@gmail.com", "email_verified": True, "name": "G"},
    )
    claims = await dispatch_validator(token, settings, primed_jwks_cache)
    assert claims.provider == "google"


@pytest.mark.asyncio
async def test_dispatch_routes_microsoft(rsa_keypair, primed_jwks_cache, test_settings_for_dispatch) -> None:
    settings = test_settings_for_dispatch
    token = _make_token(
        rsa_keypair,
        iss=f"https://login.microsoftonline.com/{settings.auth.microsoft.tenant_id}/v2.0",
        aud=settings.auth.microsoft.app_client_id,
        extra={"oid": "ms-oid", "email": "u@org.com"},
    )
    claims = await dispatch_validator(token, settings, primed_jwks_cache)
    assert claims.provider == "microsoft"


@pytest.mark.asyncio
async def test_dispatch_unknown_issuer_rejected(rsa_keypair, primed_jwks_cache, test_settings_for_dispatch) -> None:
    settings = test_settings_for_dispatch
    token = _make_token(
        rsa_keypair,
        iss="https://evil.com/v2.0",
        aud="anything",
        extra={"sub": "x"},
    )
    with pytest.raises(InvalidExternalTokenError, match="unknown issuer"):
        await dispatch_validator(token, settings, primed_jwks_cache)
