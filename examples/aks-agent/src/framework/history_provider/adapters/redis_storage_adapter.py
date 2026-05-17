"""Redis storage adapter.

Each entity is stored as a JSON string at key ``{prefix}:{entity_id}``.
An auxiliary Redis Set at ``{prefix}:__idx`` tracks all live entity IDs so
``find_all`` can enumerate them without ``SCAN``.

The adapter uses the **synchronous** ``redis.Redis`` client — provider
methods already offload calls via ``asyncio.to_thread()``.

Installation requirements (already in pyproject.toml):
    redis[asyncio]   (the sync client is included by default)

Usage:

    import redis
    from framework.history_provider.adapters import RedisStorageAdapter
    from framework.history_provider.models import Session, SessionCriteria

    client = redis.Redis.from_url("redis://localhost:6379/0")
    adapter = RedisStorageAdapter(
        client=client,
        key_prefix="sessions",
        entity_class=Session,
        id_field="session_id",
        criteria_filter=some_filter_fn,
    )
"""

from __future__ import annotations

from typing import Any, Callable, Generic, Optional, TypeVar

from pydantic import BaseModel
from redis import Redis

from framework.history_provider.adapters.storage_adapter import StorageAdapter
from framework.history_provider.models import Page
from framework.utils.logging import get_logger

logger = get_logger()

T = TypeVar("T", bound=BaseModel)
C = TypeVar("C")


class RedisStorageAdapter(StorageAdapter[T, C], Generic[T, C]):
    """Generic synchronous Redis adapter for Pydantic entities.

    Args:
        client:          Pre-built ``redis.Redis`` instance (reuse as singleton).
        key_prefix:      Namespace for Redis keys (e.g. ``"sessions"``).
        entity_class:    Pydantic model for serialisation / deserialisation.
        id_field:        Entity primary-key field name.
        criteria_filter: ``(entity, criteria) -> bool`` for ``find_all``.
                         Defaults to accepting every entity.
    """

    def __init__(
        self,
        client: Redis,
        key_prefix: str,
        entity_class: type[T],
        id_field: str,
        criteria_filter: Callable[[T, C], bool] | None = None,
    ) -> None:
        self._r = client
        self._prefix = key_prefix
        self._entity_class = entity_class
        self._id_field = id_field
        self._idx_key = f"{key_prefix}:__idx"
        self._criteria_filter: Callable[[T, C], bool] = criteria_filter or (
            lambda _entity, _criteria: True
        )

    # ------------------------------------------------------------------
    # Internal helpers
    # ------------------------------------------------------------------

    def _key(self, entity_id: str) -> str:
        return f"{self._prefix}:{entity_id}"

    def _get_id(self, entity: T) -> Any:
        return getattr(entity, self._id_field)

    def _deserialise(self, raw: bytes | str) -> T:
        return self._entity_class.model_validate_json(raw)

    # ------------------------------------------------------------------
    # StorageAdapter interface
    # ------------------------------------------------------------------

    def find_by_id(self, entity_id: str) -> Optional[T]:
        raw = self._r.get(self._key(entity_id))
        if raw is None:
            return None
        return self._deserialise(raw)

    def save(self, entity: T) -> T:
        entity_id = str(self._get_id(entity))
        pipe = self._r.pipeline()
        pipe.set(self._key(entity_id), entity.model_dump_json())
        pipe.sadd(self._idx_key, entity_id)
        pipe.execute()
        return entity

    def update_by_id(self, entity_id: str, **kwargs: Any) -> Optional[T]:
        existing = self.find_by_id(entity_id)
        if existing is None:
            return None
        updated = existing.model_copy(update=kwargs)
        pipe = self._r.pipeline()
        pipe.set(self._key(entity_id), updated.model_dump_json())
        pipe.sadd(self._idx_key, entity_id)
        pipe.execute()
        return updated

    def delete_by_id(self, entity_id: str) -> bool:
        key = self._key(entity_id)
        pipe = self._r.pipeline()
        pipe.delete(key)
        pipe.srem(self._idx_key, entity_id)
        deleted, _ = pipe.execute()
        return deleted > 0

    def find_all(self, criteria: C) -> Page[T]:
        ids: set[bytes | str] = self._r.smembers(self._idx_key)
        if not ids:
            return Page(data=[], total=0, limit=20, offset=0, has_more=False)

        # Fetch all values in a single MGET round-trip.
        keys = [self._key(eid.decode() if isinstance(eid, bytes) else eid) for eid in ids]
        raw_values = self._r.mget(keys)

        entities: list[T] = []
        stale_ids: list[str] = []
        for eid, raw in zip(ids, raw_values):
            eid_str = eid.decode() if isinstance(eid, bytes) else eid
            if raw is None:
                stale_ids.append(eid_str)
                continue
            entity = self._deserialise(raw)
            if self._criteria_filter(entity, criteria):
                entities.append(entity)

        # Housekeeping: remove stale IDs from the index set.
        if stale_ids:
            self._r.srem(self._idx_key, *stale_ids)

        # Sort by created_at to guarantee chronological order.
        # Redis Sets are unordered; without this, history is fed to the LLM
        # in arbitrary order, causing the model to lose previously confirmed state.
        entities.sort(key=lambda e: getattr(e, "created_at", None) or "")

        total = len(entities)
        limit: int = getattr(criteria, "limit", 20)
        offset: int = getattr(criteria, "offset", 0)
        page_data = entities[offset : offset + limit]
        return Page(
            data=page_data,
            total=total,
            limit=limit,
            offset=offset,
            has_more=(offset + limit) < total,
        )

    def save_all(self, entities: list[T]) -> list[T]:
        if not entities:
            return []
        pipe = self._r.pipeline()
        for entity in entities:
            entity_id = str(self._get_id(entity))
            pipe.set(self._key(entity_id), entity.model_dump_json())
            pipe.sadd(self._idx_key, entity_id)
        pipe.execute()
        return entities
