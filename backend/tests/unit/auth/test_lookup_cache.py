"""Unit tests para framework.auth.lookup_cache."""

from __future__ import annotations

import time

from framework.auth.lookup_cache import UserLookupCache


def test_set_and_get_round_trip() -> None:
    cache = UserLookupCache(ttl_seconds=60, maxsize=10)
    cache.set("google", "sub-1", "uuid-1", "x@gmail.com")
    cached = cache.get("google", "sub-1")
    assert cached is not None
    assert cached.user_id == "uuid-1"
    assert cached.email == "x@gmail.com"

    # Different (provider, subject) → no hit
    assert cache.get("microsoft", "sub-1") is None
    assert cache.get("google", "sub-2") is None


def test_invalidate_removes_entry() -> None:
    cache = UserLookupCache(ttl_seconds=60, maxsize=10)
    cache.set("google", "sub-1", "uuid-1", "x@gmail.com")
    cache.invalidate("google", "sub-1")
    assert cache.get("google", "sub-1") is None

    # Invalidate sobre una key no existente no falla
    cache.invalidate("microsoft", "no-existe")


def test_ttl_expires_entries() -> None:
    cache = UserLookupCache(ttl_seconds=1, maxsize=10)
    cache.set("google", "sub-x", "uuid-x", "y@gmail.com")
    assert cache.get("google", "sub-x") is not None
    time.sleep(1.1)
    # cachetools TTLCache borra al lookup tras expiración
    assert cache.get("google", "sub-x") is None
