"""Dynamic provider registry.

Reads ``Settings`` to select the storage backend (file, postgres, …) and
which providers to enable, then wires adapters → providers in one call.
The resulting ``ProviderRegistry`` is attached to ``app.state`` during the
FastAPI lifespan so every route / dependency can access it.

Usage in lifespan::

    from framework.history_provider.registry import build_providers

    app.state.providers = build_providers(get_settings())

Usage in dependencies::

    def get_session_provider(request: Request) -> SessionProvider:
        return request.app.state.providers.session

Usage in agent factory::

    providers = request.app.state.providers
    agent = build_agent(
        ...,
        context_providers=providers.agent_context_providers(current_user),
    )
"""

from __future__ import annotations

import os
import time
from dataclasses import fields as dc_fields
from typing import Any

from framework.config import Settings
from framework.history_provider.adapters.storage_adapter import StorageAdapter
from framework.history_provider.checkpoint_provider import CheckPointProvider
from framework.history_provider.compaction_provider import build_compaction_provider
from framework.history_provider.context_provider import ContextProvider
from framework.history_provider.conversation_provider import ConversationProvider
from framework.history_provider.models import (
    Checkpoint,
    CheckpointCriteria,
    ConversationMessage,
    MessageCriteria,
    Session,
    SessionCriteria,
    UserPreferences,
    UserPreferencesCriteria,
)
from framework.history_provider.session_provider import SessionProvider
from framework.utils.logging import get_logger

logger = get_logger()


# ---------------------------------------------------------------------------
# Generic criteria helpers (work for ANY criteria dataclass automatically)
# ---------------------------------------------------------------------------


def _generic_criteria_filter(entity: Any, criteria: Any) -> bool:
    """Return True if *entity* matches every non-None filter field on *criteria*."""
    for f in dc_fields(criteria):
        if f.name in ("limit", "offset"):
            continue
        val = getattr(criteria, f.name)
        if val is not None and getattr(entity, f.name, None) != val:
            return False
    return True


def _generic_criteria_to_where(criteria: Any) -> tuple[str, dict[str, Any]]:
    """Build a ``WHERE`` fragment from *criteria* non-None filter fields."""
    clauses: list[str] = []
    params: dict[str, Any] = {}
    for f in dc_fields(criteria):
        if f.name in ("limit", "offset"):
            continue
        val = getattr(criteria, f.name)
        if val is not None:
            clauses.append(f"{f.name} = %({f.name})s")
            params[f.name] = val
    return " AND ".join(clauses) if clauses else "TRUE", params


def _generic_criteria_to_cosmos_query(
    criteria: Any,
) -> tuple[str, list[dict[str, Any]]]:
    """Build a Cosmos SQL ``WHERE`` fragment from *criteria* non-None fields."""
    clauses: list[str] = []
    params: list[dict[str, Any]] = []
    for f in dc_fields(criteria):
        if f.name in ("limit", "offset"):
            continue
        val = getattr(criteria, f.name)
        if val is not None:
            clauses.append(f"c.{f.name} = @{f.name}")
            params.append({"name": f"@{f.name}", "value": val})
    return " AND ".join(clauses) if clauses else "true", params


# ---------------------------------------------------------------------------
# Entity descriptors — one dict per entity type
# ---------------------------------------------------------------------------

_ENTITY_MAP: dict[str, dict[str, Any]] = {
    "session": {
        "entity_class": Session,
        "criteria_class": SessionCriteria,
        "id_field": "session_id",
        "file_name": "sessions.jsonl",
        "table_name": "sessions",
        "container_name": "sessions",
        "partition_key_field": "user_email",
        "key_prefix": "sessions",
    },
    "conversation": {
        "entity_class": ConversationMessage,
        "criteria_class": MessageCriteria,
        "id_field": "message_id",
        "file_name": "messages.jsonl",
        "table_name": "messages",
        "container_name": "messages",
        "partition_key_field": "session_id",
        "key_prefix": "messages",
    },
    "context": {
        "entity_class": UserPreferences,
        "criteria_class": UserPreferencesCriteria,
        "id_field": "preference_id",
        "file_name": "preferences.jsonl",
        "table_name": "preferences",
        "container_name": "preferences",
        "partition_key_field": "user_email",
        "key_prefix": "preferences",
    },
    "checkpoint": {
        "entity_class": Checkpoint,
        "criteria_class": CheckpointCriteria,
        "id_field": "checkpoint_id",
        "file_name": "checkpoints.jsonl",
        "table_name": "checkpoints",
        "container_name": "checkpoints",
        "partition_key_field": "workflow_name",
        "key_prefix": "checkpoints",
    },
}


# ---------------------------------------------------------------------------
# Adapter factory per backend
# ---------------------------------------------------------------------------


def _build_file_adapter(settings: Settings, desc: dict[str, Any]) -> StorageAdapter:
    from framework.history_provider.adapters.file_storage_adapter import FileStorageAdapter

    path = os.path.join(settings.storage_file_dir, desc["file_name"])
    return FileStorageAdapter(
        file_path=path,
        entity_class=desc["entity_class"],
        id_field=desc["id_field"],
        criteria_filter=_generic_criteria_filter,
    )


def _build_postgres_adapter(settings: Settings, desc: dict[str, Any]) -> StorageAdapter:
    from framework.history_provider.adapters.postgres_storage_adapter import PostgresStorageAdapter

    return PostgresStorageAdapter(
        connection_string=settings.storage_postgres_dsn,
        table_name=desc["table_name"],
        entity_class=desc["entity_class"],
        id_field=desc["id_field"],
        criteria_to_where=_generic_criteria_to_where,
    )


def _build_cosmos_adapter(settings: Settings, desc: dict[str, Any]) -> StorageAdapter:
    from azure.cosmos import CosmosClient
    from azure.identity import DefaultAzureCredential

    from framework.history_provider.adapters.cosmos_storage_adapter import CosmosStorageAdapter

    # Lazily create a singleton client stored as a function attribute.
    if not hasattr(_build_cosmos_adapter, "_client"):
        _build_cosmos_adapter._client = CosmosClient(
            url=settings.cosmos_endpoint,
            credential=DefaultAzureCredential(),
        )

    return CosmosStorageAdapter(
        client=_build_cosmos_adapter._client,
        database_name=settings.cosmos_database,
        container_name=desc["container_name"],
        entity_class=desc["entity_class"],
        id_field=desc["id_field"],
        partition_key_field=desc["partition_key_field"],
        criteria_to_query=_generic_criteria_to_cosmos_query,
    )


def _build_redis_adapter(settings: Settings, desc: dict[str, Any]) -> StorageAdapter:
    import redis

    from framework.history_provider.adapters.redis_storage_adapter import RedisStorageAdapter

    # Lazily create a singleton client stored as a function attribute.
    if not hasattr(_build_redis_adapter, "_client"):
        _build_redis_adapter._client = redis.Redis.from_url(settings.redis_url)

    return RedisStorageAdapter(
        client=_build_redis_adapter._client,
        key_prefix=desc["key_prefix"],
        entity_class=desc["entity_class"],
        id_field=desc["id_field"],
        criteria_filter=_generic_criteria_filter,
    )


_BACKEND_BUILDERS: dict[str, Any] = {
    "file": _build_file_adapter,
    "postgres": _build_postgres_adapter,
    "cosmos": _build_cosmos_adapter,
    "redis": _build_redis_adapter,
}


# ---------------------------------------------------------------------------
# ProviderRegistry
# ---------------------------------------------------------------------------


class ProviderRegistry:
    """Holds every enabled provider and exposes per-request factories.

    Attributes:
        session:       ``SessionProvider`` instance (or ``None`` if disabled).
        conversation:  ``ConversationProvider`` instance (or ``None``).
    """

    def __init__(
        self,
        session: SessionProvider | None = None,
        conversation: ConversationProvider | None = None,
        context_adapter: StorageAdapter | None = None,
        checkpoint: CheckPointProvider | None = None,
        *,
        compaction_enabled: bool = False,
        compaction_keep_last_groups: int = 4,
    ) -> None:
        self.session = session
        self.conversation = conversation
        self._context_adapter = context_adapter
        self.checkpoint = checkpoint
        self._compaction_enabled = compaction_enabled
        self._compaction_keep_last_groups = compaction_keep_last_groups

    def create_context_provider(self, current_user: Any = None) -> ContextProvider | None:
        """Build a per-request ``ContextProvider`` bound to *current_user*.

        Returns ``None`` when the context provider is disabled.
        """
        if self._context_adapter is None:
            return None
        return ContextProvider(adapter=self._context_adapter, current_user=current_user)

    def agent_context_providers(self, current_user: Any = None) -> list[Any]:
        """Return the list of context-providers to inject into an agent run.

        Includes ``ConversationProvider`` (history replay),
        ``ContextProvider`` (user preferences), and optionally a
        ``CompactionProvider`` (sliding-window compaction) when enabled.
        """
        providers: list[Any] = []
        if self.conversation is not None:
            providers.append(self.conversation)
        ctx = self.create_context_provider(current_user)
        if ctx is not None:
            providers.append(ctx)
        if self._compaction_enabled and self.conversation is not None:
            providers.append(
                build_compaction_provider(
                    history_source_id=self.conversation.source_id,
                    keep_last_groups=self._compaction_keep_last_groups,
                )
            )
        return providers

    # ---------------------------------------------------------------
    # Startup verification
    # ---------------------------------------------------------------

    def verify(self) -> dict[str, dict[str, Any]]:
        """Probe every enabled provider and return a per-provider health map.

        Each entry contains ``ok`` (bool), ``latency_ms`` (float), and
        optionally ``error`` (str) when the probe failed.
        """
        report: dict[str, dict[str, Any]] = {}

        probes: list[tuple[str, Any, Any]] = [
            ("session", self.session, SessionCriteria),
            ("conversation", self.conversation, MessageCriteria),
        ]
        for name, provider, criteria_cls in probes:
            if provider is None:
                continue
            t0 = time.perf_counter()
            try:
                provider._adapter.find_all(criteria_cls(limit=1))
                elapsed = (time.perf_counter() - t0) * 1000
                report[name] = {"ok": True, "latency_ms": round(elapsed, 2)}
                logger.info("provider probe passed", provider=name, latency_ms=round(elapsed, 2))
            except Exception as exc:
                elapsed = (time.perf_counter() - t0) * 1000
                report[name] = {"ok": False, "latency_ms": round(elapsed, 2), "error": str(exc)}
                logger.error("provider probe failed", provider=name, error=str(exc))

        if self._context_adapter is not None:
            t0 = time.perf_counter()
            try:
                self._context_adapter.find_all(UserPreferencesCriteria(limit=1))
                elapsed = (time.perf_counter() - t0) * 1000
                report["context"] = {"ok": True, "latency_ms": round(elapsed, 2)}
                logger.info("provider probe passed", provider="context", latency_ms=round(elapsed, 2))
            except Exception as exc:
                elapsed = (time.perf_counter() - t0) * 1000
                report["context"] = {"ok": False, "latency_ms": round(elapsed, 2), "error": str(exc)}
                logger.error("provider probe failed", provider="context", error=str(exc))

        if self.checkpoint is not None:
            t0 = time.perf_counter()
            try:
                self.checkpoint._adapter.find_all(CheckpointCriteria(limit=1))
                elapsed = (time.perf_counter() - t0) * 1000
                report["checkpoint"] = {"ok": True, "latency_ms": round(elapsed, 2)}
                logger.info("provider probe passed", provider="checkpoint", latency_ms=round(elapsed, 2))
            except Exception as exc:
                elapsed = (time.perf_counter() - t0) * 1000
                report["checkpoint"] = {"ok": False, "latency_ms": round(elapsed, 2), "error": str(exc)}
                logger.error("provider probe failed", provider="checkpoint", error=str(exc))

        return report


# ---------------------------------------------------------------------------
# Public factory
# ---------------------------------------------------------------------------


def build_providers(settings: Settings) -> ProviderRegistry:
    """Wire adapters and providers based on *settings* and return a registry."""
    backend = settings.storage_backend
    if backend not in _BACKEND_BUILDERS:
        raise ValueError(
            f"Unknown storage_backend={backend!r}. "
            f"Supported: {', '.join(_BACKEND_BUILDERS)}"
        )
    builder = _BACKEND_BUILDERS[backend]
    enabled = set(settings.enabled_providers_list)

    logger.info("building providers", backend=backend, enabled=list(enabled))

    session: SessionProvider | None = None
    conversation: ConversationProvider | None = None
    context_adapter: StorageAdapter | None = None
    checkpoint: CheckPointProvider | None = None

    if "session" in enabled:
        adapter = builder(settings, _ENTITY_MAP["session"])
        session = SessionProvider(adapter)
        logger.info("provider created", provider="session", backend=backend)

    if "conversation" in enabled:
        adapter = builder(settings, _ENTITY_MAP["conversation"])
        conversation = ConversationProvider(adapter)
        logger.info("provider created", provider="conversation", backend=backend)

    if "context" in enabled:
        context_adapter = builder(settings, _ENTITY_MAP["context"])
        logger.info("provider created", provider="context", backend=backend)

    if "checkpoint" in enabled:
        adapter = builder(settings, _ENTITY_MAP["checkpoint"])
        checkpoint = CheckPointProvider(adapter)
        logger.info("provider created", provider="checkpoint", backend=backend)

    return ProviderRegistry(
        session=session,
        conversation=conversation,
        context_adapter=context_adapter,
        checkpoint=checkpoint,
        compaction_enabled=settings.compaction_enabled,
        compaction_keep_last_groups=settings.compaction_keep_last_groups,
    )
