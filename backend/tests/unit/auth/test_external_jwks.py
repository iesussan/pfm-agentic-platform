"""Unit tests para framework.auth.external_jwks."""

from __future__ import annotations

import asyncio
from unittest.mock import AsyncMock, patch

import httpx
import pytest

from framework.auth.external_jwks import ExternalJWKSCache, JWKSFetchError

_FAKE_JWKS_URI = "https://example.test/jwks"
_FAKE_KEYS = [
    {"kid": "k1", "kty": "RSA", "n": "x", "e": "AQAB"},
    {"kid": "k2", "kty": "RSA", "n": "y", "e": "AQAB"},
]


def _ok_response() -> httpx.Response:
    request = httpx.Request("GET", _FAKE_JWKS_URI)
    return httpx.Response(status_code=200, json={"keys": _FAKE_KEYS}, request=request)


@pytest.mark.asyncio
async def test_cache_miss_fetches_and_caches() -> None:
    cache = ExternalJWKSCache(ttl_seconds=60)

    mock_get = AsyncMock(return_value=_ok_response())
    with patch.object(httpx.AsyncClient, "get", new=mock_get):
        keys = await cache.get_keys(_FAKE_JWKS_URI)
        assert keys == _FAKE_KEYS
        assert mock_get.await_count == 1

        # Segundo llamado debe servir cache (no fetch)
        keys2 = await cache.get_keys(_FAKE_JWKS_URI)
        assert keys2 == _FAKE_KEYS
        assert mock_get.await_count == 1, "cache hit no debió fetch de nuevo"


@pytest.mark.asyncio
async def test_ttl_expires_triggers_refetch() -> None:
    cache = ExternalJWKSCache(ttl_seconds=0)  # expira instantáneo

    mock_get = AsyncMock(return_value=_ok_response())
    with patch.object(httpx.AsyncClient, "get", new=mock_get):
        await cache.get_keys(_FAKE_JWKS_URI)
        await asyncio.sleep(0.01)
        await cache.get_keys(_FAKE_JWKS_URI)

    assert mock_get.await_count == 2, "TTL=0 debe forzar refetch en el segundo llamado"


@pytest.mark.asyncio
async def test_fetch_error_with_no_cache_raises() -> None:
    cache = ExternalJWKSCache(ttl_seconds=60)

    mock_get = AsyncMock(side_effect=httpx.ConnectError("network down"))
    with patch.object(httpx.AsyncClient, "get", new=mock_get):
        with pytest.raises(JWKSFetchError):
            await cache.get_keys(_FAKE_JWKS_URI)


@pytest.mark.asyncio
async def test_fetch_error_with_stale_cache_serves_stale() -> None:
    cache = ExternalJWKSCache(ttl_seconds=0)  # entries always stale

    fetch_count = 0

    async def fake_get(*args, **kwargs):
        nonlocal fetch_count
        fetch_count += 1
        if fetch_count == 1:
            return _ok_response()
        raise httpx.ConnectError("network down on refresh")

    with patch.object(httpx.AsyncClient, "get", new=fake_get):
        # Primer call popula cache
        first = await cache.get_keys(_FAKE_JWKS_URI)
        assert first == _FAKE_KEYS

        await asyncio.sleep(0.01)

        # Segundo call: TTL expirado, fetch falla, debe servir stale
        second = await cache.get_keys(_FAKE_JWKS_URI)
        assert second == _FAKE_KEYS, "Debió servir stale cuando refresh falla"

    assert fetch_count >= 2


# ---------------------------------------------------------------------------
# T2.10 — structured logging cuando fetch falla (AC1 observability)
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_fetch_error_with_stale_logs_warning_with_classification() -> None:
    """T2.10 RED — sirviendo stale cache tras fetch failure DEBE emitir
    structured warning con event_code=auth.jwks_fetch_failed + jwks_uri +
    error_type. Sin logs, el operador no sabe que el cache se está
    sirviendo en modo degradado y no puede correlacionar con incidentes
    del proveedor (Google/Microsoft)."""
    import structlog

    cache = ExternalJWKSCache(ttl_seconds=0)

    fetch_count = 0

    async def fake_get(*args, **kwargs):
        nonlocal fetch_count
        fetch_count += 1
        if fetch_count == 1:
            return _ok_response()
        raise httpx.ConnectError("network down on refresh")

    with structlog.testing.capture_logs() as captured:
        with patch.object(httpx.AsyncClient, "get", new=fake_get):
            await cache.get_keys(_FAKE_JWKS_URI)
            await asyncio.sleep(0.01)
            await cache.get_keys(_FAKE_JWKS_URI)

    serving_stale = [
        c for c in captured if c.get("event_code") == "auth.jwks_fetch_failed"
    ]
    assert serving_stale, (
        "Warning con event_code=auth.jwks_fetch_failed obligatorio para "
        "que el operador detecte serving-stale en logs estructurados"
    )

    record = serving_stale[0]
    assert record["log_level"] == "warning"
    assert record["jwks_uri"] == _FAKE_JWKS_URI
    assert record["error_type"] == "ConnectError"
    assert record["stale_served"] is True


@pytest.mark.asyncio
async def test_fetch_error_no_cache_logs_warning_before_raise() -> None:
    """T2.10 RED — fetch fail sin cache DEBE emitir structured warning antes
    de propagar JWKSFetchError. event_code estable + error_type clasificado
    + stale_served=False (operator sabe que NO sirvió stale)."""
    import structlog

    cache = ExternalJWKSCache(ttl_seconds=60)
    mock_get = AsyncMock(side_effect=httpx.ConnectError("network down"))

    with structlog.testing.capture_logs() as captured:
        with patch.object(httpx.AsyncClient, "get", new=mock_get):
            with pytest.raises(JWKSFetchError):
                await cache.get_keys(_FAKE_JWKS_URI)

    serving_logs = [
        c for c in captured if c.get("event_code") == "auth.jwks_fetch_failed"
    ]
    assert serving_logs, "Warning event_code=auth.jwks_fetch_failed obligatorio"
    record = serving_logs[0]
    assert record["log_level"] == "warning"
    assert record["jwks_uri"] == _FAKE_JWKS_URI
    assert record["error_type"] == "ConnectError"
    assert record["stale_served"] is False


@pytest.mark.asyncio
async def test_fetch_error_log_does_not_leak_exception_message() -> None:
    """T2.10 anti-leak — el error message de httpx puede contener URLs internas,
    tokens, hostnames. structured log debe emitir error_type (clase) NO str(exc).
    Mutation: si alguien añade `error=str(exc)` al log → este test FAIL."""
    import structlog

    cache = ExternalJWKSCache(ttl_seconds=60)
    secret_in_exc = "internal-token-leak-7f3a2b1c"
    mock_get = AsyncMock(side_effect=httpx.ConnectError(f"network down {secret_in_exc}"))

    with structlog.testing.capture_logs() as captured:
        with patch.object(httpx.AsyncClient, "get", new=mock_get):
            with pytest.raises(JWKSFetchError):
                await cache.get_keys(_FAKE_JWKS_URI)

    for record in captured:
        rendered = str(record)
        assert secret_in_exc not in rendered, (
            f"Anti-leak: str(exc) no debe aparecer en log structured fields. "
            f"Found in record: {rendered}"
        )


# ---------------------------------------------------------------------------
# Coverage gates (regla H-2.11 cero-deuda) — paths no cubiertos por specs T2.10
# pero presentes en el módulo tocado.
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_fetch_response_without_keys_array_raises_jwks_fetch_error() -> None:
    """external_jwks._fetch: response sin `keys` array → JWKSFetchError (defensa
    contra proveedor que cambie shape del payload). Mutation: si alguien
    elimina `if not isinstance(keys, list)`, este test FAIL porque el flow
    intentaría iterar sobre None y raise distinto."""
    cache = ExternalJWKSCache(ttl_seconds=60)
    request = httpx.Request("GET", _FAKE_JWKS_URI)
    bad_response = httpx.Response(status_code=200, json={"notkeys": []}, request=request)

    mock_get = AsyncMock(return_value=bad_response)
    with patch.object(httpx.AsyncClient, "get", new=mock_get):
        with pytest.raises(JWKSFetchError) as exc_info:
            await cache.get_keys(_FAKE_JWKS_URI)

    # El raise interno de _fetch ("no 'keys' array") se re-wrappea por el
    # except del get_keys outer (sin cache fallback). __cause__ preserva el
    # raise original — verificable para mutation detection.
    cause = exc_info.value.__cause__
    assert isinstance(cause, JWKSFetchError)
    assert "no 'keys' array" in str(cause)


@pytest.mark.asyncio
async def test_concurrent_calls_collapse_into_single_fetch() -> None:
    """Slow-path lock: si dos coroutines hit cache-miss simultáneo, solo una
    fetch (la otra ve la cache populada al re-check post-lock). Cubre la
    rama `entry is not None and self._is_fresh(entry)` dentro del lock."""
    cache = ExternalJWKSCache(ttl_seconds=60)

    fetch_count = 0
    fetch_started = asyncio.Event()
    proceed_fetch = asyncio.Event()

    async def slow_get(*_args, **_kwargs):
        nonlocal fetch_count
        fetch_count += 1
        fetch_started.set()
        await proceed_fetch.wait()
        return _ok_response()

    with patch.object(httpx.AsyncClient, "get", new=slow_get):
        task1 = asyncio.create_task(cache.get_keys(_FAKE_JWKS_URI))
        await fetch_started.wait()
        task2 = asyncio.create_task(cache.get_keys(_FAKE_JWKS_URI))
        await asyncio.sleep(0)
        proceed_fetch.set()
        results = await asyncio.gather(task1, task2)

    assert results == [_FAKE_KEYS, _FAKE_KEYS]
    assert fetch_count == 1, (
        "Lock + double-check debe colapsar 2 calls concurrentes en 1 fetch"
    )


@pytest.mark.asyncio
async def test_find_key_returns_jwk_when_kid_matches() -> None:
    """find_key cubre el path happy + miss interno."""
    cache = ExternalJWKSCache(ttl_seconds=60)
    mock_get = AsyncMock(return_value=_ok_response())
    with patch.object(httpx.AsyncClient, "get", new=mock_get):
        await cache.get_keys(_FAKE_JWKS_URI)

    found = cache.find_key(_FAKE_JWKS_URI, "k1")
    assert found is not None
    assert found["kid"] == "k1"

    miss = cache.find_key(_FAKE_JWKS_URI, "no-such-kid")
    assert miss is None


def test_find_key_returns_none_when_uri_not_cached() -> None:
    """find_key sin cache previo → None (no raise, no fetch)."""
    cache = ExternalJWKSCache(ttl_seconds=60)
    assert cache.find_key("https://uncached.test/jwks", "anything") is None
