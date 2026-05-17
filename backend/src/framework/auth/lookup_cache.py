"""lookup_cache — TTL cache de `(provider, subject) → user_id`.

Reduce hits a Postgres en sesión activa. Cuando un id_token externo se valida,
buscamos al user por `(provider, subject)`. Si está cacheado y el email del
token coincide con el del cache, retornamos el `user_id` directo. Si no,
hacemos `users_repo.upsert_on_login` (que actualiza last_login_at + email).

API:
    cache = UserLookupCache()
    cache.set("google", "12345", "uuid-of-user", "x@gmail.com")
    cached = cache.get("google", "12345")  # CachedUserRef | None
    cache.invalidate("google", "12345")
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Optional

from cachetools import TTLCache

_DEFAULT_TTL_SECONDS = 300   # 5 min
_DEFAULT_MAXSIZE = 1024


@dataclass(frozen=True)
class CachedUserRef:
    """Referencia cacheada de un user. Email se incluye para detectar mismatch."""

    user_id: str
    email: str


class UserLookupCache:
    """Cache thread-safe de `(provider, subject) → CachedUserRef`."""

    def __init__(
        self,
        ttl_seconds: int = _DEFAULT_TTL_SECONDS,
        maxsize: int = _DEFAULT_MAXSIZE,
    ) -> None:
        self._cache: TTLCache[tuple[str, str], CachedUserRef] = TTLCache(
            maxsize=maxsize, ttl=ttl_seconds
        )

    @staticmethod
    def _key(provider: str, subject: str) -> tuple[str, str]:
        return (provider, subject)

    def get(self, provider: str, subject: str) -> Optional[CachedUserRef]:
        return self._cache.get(self._key(provider, subject))

    def set(
        self,
        provider: str,
        subject: str,
        user_id: str,
        email: str,
    ) -> None:
        self._cache[self._key(provider, subject)] = CachedUserRef(
            user_id=str(user_id), email=email
        )

    def invalidate(self, provider: str, subject: str) -> None:
        self._cache.pop(self._key(provider, subject), None)

    def clear(self) -> None:
        self._cache.clear()
