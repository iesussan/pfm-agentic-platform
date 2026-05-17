"""Azure Cosmos DB (NoSQL) storage adapter.

Each entity type maps to one Cosmos DB container.  Documents are stored as
JSON with the Cosmos ``id`` property set to the entity's primary-key value.
A configurable *partition_key_field* enables efficient single-partition
queries on ``find_all``.

The adapter uses the **synchronous** ``azure.cosmos`` client — provider
methods already offload calls via ``asyncio.to_thread()``.

Installation requirements (already satisfied by agent-framework-azure-cosmos):
    azure-cosmos  azure-identity

Usage:

    from azure.cosmos import CosmosClient
    from framework.history_provider.adapters import CosmosStorageAdapter
    from framework.history_provider.models import Session, SessionCriteria

    client = CosmosClient(url="https://...", credential=cred)
    adapter = CosmosStorageAdapter(
        client=client,
        database_name="cloudopsai",
        container_name="sessions",
        entity_class=Session,
        id_field="session_id",
        partition_key_field="user_email",
    )

Notes:
- datetime fields are serialised as ISO-8601 strings (``model_dump(mode="json")``)
  and deserialised back transparently by Pydantic.
- dict fields (``raw_response``) are stored natively as JSON sub-documents.
- The adapter reuses a pre-built ``CosmosClient`` singleton (SDK best practice).
- ``upsert_item`` is used for all writes (idempotent, matches Postgres
  ON CONFLICT behaviour).
"""

from __future__ import annotations

from typing import Any, Callable, Generic, Optional, TypeVar

from azure.cosmos import CosmosClient
from azure.cosmos.exceptions import CosmosHttpResponseError
from pydantic import BaseModel

from framework.history_provider.adapters.storage_adapter import StorageAdapter
from framework.history_provider.models import Page
from framework.utils.logging import get_logger

logger = get_logger()

T = TypeVar("T", bound=BaseModel)
C = TypeVar("C")

# Cosmos DB system properties injected into every document.
_COSMOS_SYSTEM_KEYS = frozenset({"_rid", "_self", "_etag", "_attachments", "_ts"})

# Type alias: (WHERE fragment, Cosmos parameters list)
CosmosQueryClause = tuple[str, list[dict[str, Any]]]


class CosmosStorageAdapter(StorageAdapter[T, C], Generic[T, C]):
    """Generic synchronous Cosmos DB (NoSQL API) adapter.

    Args:
        client:              Pre-built ``CosmosClient`` (reuse as singleton).
        database_name:       Target Cosmos DB database.
        container_name:      Target container inside the database.
        entity_class:        Pydantic model for deserialisation.
        id_field:            Entity primary-key field (mapped to Cosmos ``id``).
        partition_key_field: Entity field that serves as the container's
                             partition key (e.g. ``"user_email"``).
        criteria_to_query:   Converts a criteria object to
                             ``(WHERE SQL, [{"name": "@p", "value": v}, …])``.
                             Defaults to match-all.
    """

    def __init__(
        self,
        client: CosmosClient,
        database_name: str,
        container_name: str,
        entity_class: type[T],
        id_field: str,
        partition_key_field: str,
        criteria_to_query: Callable[[C], CosmosQueryClause] | None = None,
    ) -> None:
        self._entity_class = entity_class
        self._id_field = id_field
        self._pk_field = partition_key_field
        self._criteria_to_query: Callable[[C], CosmosQueryClause] = (
            criteria_to_query or (lambda _c: ("true", []))
        )
        db = client.get_database_client(database_name)
        self._container = db.get_container_client(container_name)

    # ------------------------------------------------------------------
    # Helpers
    # ------------------------------------------------------------------

    def _to_doc(self, entity: T) -> dict[str, Any]:
        """Serialise entity → Cosmos-ready document (JSON types + ``id``)."""
        data = entity.model_dump(mode="json")
        # Map entity PK → Cosmos mandatory ``id`` property
        data["id"] = str(data[self._id_field])
        return data

    def _to_entity(self, doc: dict[str, Any]) -> T:
        """Deserialise Cosmos document → Pydantic entity."""
        cleaned = {k: v for k, v in doc.items() if k not in _COSMOS_SYSTEM_KEYS}
        return self._entity_class.model_validate(cleaned)

    # ------------------------------------------------------------------
    # StorageAdapter interface
    # ------------------------------------------------------------------

    def find_by_id(self, entity_id: str) -> Optional[T]:
        items = list(self._container.query_items(
            query="SELECT * FROM c WHERE c.id = @eid",
            parameters=[{"name": "@eid", "value": entity_id}],
            enable_cross_partition_query=True,
        ))
        return self._to_entity(items[0]) if items else None

    def save(self, entity: T) -> T:
        self._container.upsert_item(body=self._to_doc(entity))
        return entity

    def update_by_id(self, entity_id: str, **kwargs: Any) -> Optional[T]:
        existing = self.find_by_id(entity_id)
        if existing is None:
            return None
        if not kwargs:
            return existing
        merged = existing.model_dump()
        merged.update(kwargs)
        updated = self._entity_class.model_validate(merged)
        return self.save(updated)

    def delete_by_id(self, entity_id: str) -> bool:
        # Cosmos delete requires the partition key — read the doc first.
        existing = self.find_by_id(entity_id)
        if existing is None:
            return False
        pk_value = str(getattr(existing, self._pk_field))
        try:
            self._container.delete_item(item=entity_id, partition_key=pk_value)
            return True
        except CosmosHttpResponseError as exc:
            if exc.status_code == 404:
                return False
            raise

    def find_all(self, criteria: C) -> Page[T]:
        where_clause, params = self._criteria_to_query(criteria)
        limit: int = getattr(criteria, "limit", 20)
        offset: int = getattr(criteria, "offset", 0)

        # Scope to a single partition when the criteria includes the PK value
        pk_value = getattr(criteria, self._pk_field, None)
        scope: dict[str, Any] = (
            {"partition_key": str(pk_value)}
            if pk_value is not None
            else {"enable_cross_partition_query": True}
        )

        # Total count
        count_items = list(self._container.query_items(
            query=f"SELECT VALUE COUNT(1) FROM c WHERE {where_clause}",
            parameters=params,
            **scope,
        ))
        total: int = count_items[0] if count_items else 0

        # Paginated data (ORDER BY created_at DESC matches Postgres adapter)
        data_query = (
            f"SELECT * FROM c WHERE {where_clause} "
            f"ORDER BY c.created_at DESC "
            f"OFFSET @_pg_offset LIMIT @_pg_limit"
        )
        data_params = [
            *params,
            {"name": "@_pg_offset", "value": offset},
            {"name": "@_pg_limit", "value": limit},
        ]
        rows = list(self._container.query_items(
            query=data_query,
            parameters=data_params,
            **scope,
        ))

        return Page(
            data=[self._to_entity(r) for r in rows],
            total=total,
            limit=limit,
            offset=offset,
            has_more=(offset + limit) < total,
        )

    def save_all(self, entities: list[T]) -> list[T]:
        for entity in entities:
            self._container.upsert_item(body=self._to_doc(entity))
        return entities
