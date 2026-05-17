"""external_jwks — cache TTL 24h de JWKS Google + Microsoft.

Cada provider publica sus public keys en un endpoint JWKS. Para validar la
firma de un id_token, necesitamos el JWK con el `kid` del header. En lugar
de fetch-on-each-request (caro y lento), cacheamos el JWKS completo por URI
con TTL de 24h (recomendado por Google/MS; las keys se rotan rara vez).

Si el fetch falla y hay cache stale → sirve el stale (resilient).
Si no hay cache + fetch falla → propaga JWKSFetchError. Por sí sola la
clase mapea a HTTP 503 retry=true (hereda ``AuthProviderError`` → ``TransientError``
post D6). Durante validación de token de usuario, ``external_validators._verify_with_jwks``
la captura y re-emite como ``InvalidExternalTokenError`` para presentar 401 al cliente.

API:
    cache = ExternalJWKSCache()
    keys = await cache.get_keys("https://www.googleapis.com/oauth2/v3/certs")
    # keys es list[dict] con cada JWK serializado JSON.
"""

from __future__ import annotations

import asyncio
import time
from dataclasses import dataclass
from typing import Optional

import httpx

from framework.errors import AuthProviderError
from framework.utils.logging import get_logger

_DEFAULT_TTL_SECONDS = 86_400  # 24h
_DEFAULT_HTTP_TIMEOUT = 5.0

_logger = get_logger(component="auth.external_jwks")


class JWKSFetchError(AuthProviderError):
    """Raised cuando no hay forma de obtener JWKS (no cache + fetch falló).

    D6 (spec §13 / ADR-004 §1): hereda ``AuthProviderError`` que a su vez
    hereda ``TransientError`` → handler global mapea a HTTP 503 retry=true.
    Backward compat preservado: nombre y signature inalterados; ``oauth_resolver.py``
    no necesita cambios porque ``external_validators._verify_with_jwks`` ya
    convierte ``JWKSFetchError`` a ``InvalidExternalTokenError`` (HTTP 401) cuando
    la falla ocurre durante validación de un token específico del usuario.
    """

    error_code = "auth.jwks_fetch_failed"


@dataclass
class _CacheEntry:
    keys: list[dict]
    fetched_at: float


class ExternalJWKSCache:
    """Cache async-safe de JWKS por URI con TTL configurable."""

    def __init__(
        self,
        ttl_seconds: int = _DEFAULT_TTL_SECONDS,
        http_timeout: float = _DEFAULT_HTTP_TIMEOUT,
    ) -> None:
        self._ttl_seconds = ttl_seconds
        self._http_timeout = http_timeout
        self._cache: dict[str, _CacheEntry] = {}
        self._locks: dict[str, asyncio.Lock] = {}

    def _now(self) -> float:
        return time.monotonic()

    def _is_fresh(self, entry: _CacheEntry) -> bool:
        return (self._now() - entry.fetched_at) < self._ttl_seconds

    def _get_lock(self, jwks_uri: str) -> asyncio.Lock:
        if jwks_uri not in self._locks:
            self._locks[jwks_uri] = asyncio.Lock()
        return self._locks[jwks_uri]

    async def get_keys(self, jwks_uri: str) -> list[dict]:
        """Retorna las JWKs cacheadas; refresca si stale; sirve stale si fetch falla."""
        # Fast path: cache fresh
        entry = self._cache.get(jwks_uri)
        if entry is not None and self._is_fresh(entry):
            return entry.keys

        # Slow path: necesitamos refresh (o no hay cache). Lock para evitar thundering herd.
        async with self._get_lock(jwks_uri):
            entry = self._cache.get(jwks_uri)
            if entry is not None and self._is_fresh(entry):
                return entry.keys

            try:
                fresh_keys = await self._fetch(jwks_uri)
            except Exception as exc:  # noqa: BLE001 - last-resort: JWKS HTTP fetch boundary (httpx + json may raise diverse types: ConnectError, TimeoutException, HTTPStatusError, JSONDecodeError, ValueError); structured warning below emits classification
                error_type = type(exc).__name__
                # Fetch falló. Si tenemos stale, lo servimos.
                if entry is not None:
                    # T2.10: serving stale — operator MUST know cache is degraded.
                    # Anti-leak (T2.10): error_type es clase, NO str(exc)
                    # (httpx exception messages pueden contener URLs internas,
                    # tokens en query strings, hostnames).
                    _logger.warning(
                        "auth: JWKS fetch failed, serving stale cache",
                        event_code="auth.jwks_fetch_failed",
                        jwks_uri=jwks_uri,
                        error_type=error_type,
                        stale_served=True,
                    )
                    return entry.keys
                # T2.10: sin cache previo — operator necesita visibilidad antes
                # de la 503 que verá el cliente.
                _logger.warning(
                    "auth: JWKS fetch failed, no cache fallback",
                    event_code="auth.jwks_fetch_failed",
                    jwks_uri=jwks_uri,
                    error_type=error_type,
                    stale_served=False,
                )
                raise JWKSFetchError(
                    f"failed to fetch JWKS from {jwks_uri} and no cached fallback"
                ) from exc

            self._cache[jwks_uri] = _CacheEntry(keys=fresh_keys, fetched_at=self._now())
            return fresh_keys

    async def _fetch(self, jwks_uri: str) -> list[dict]:
        async with httpx.AsyncClient(timeout=self._http_timeout) as client:
            response = await client.get(jwks_uri)
            response.raise_for_status()
            data = response.json()
        keys = data.get("keys")
        if not isinstance(keys, list):
            raise JWKSFetchError(f"JWKS response from {jwks_uri} has no 'keys' array")
        return keys

    def find_key(self, jwks_uri: str, kid: str) -> Optional[dict]:
        """Busca un JWK por `kid` en el cache (sin refresh). Retorna None si no está."""
        entry = self._cache.get(jwks_uri)
        if entry is None:
            return None
        for key in entry.keys:
            if key.get("kid") == kid:
                return key
        return None
