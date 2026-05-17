"""ProviderRegistry — wire dinámico de StorageAdapter → providers según Settings.

Lee `settings.storage.backend` (file | postgres) y `settings.storage.enabled_providers`
para decidir qué providers se construyen y con qué backend.

En `framework-base@0.1.0`:
  - Active providers: `checkpoint`
  - Backends soportados: `file` (CI/local), `postgres` (local docker / Azure)
  - Deferred providers (Fase 2): session, conversation, context, compaction
"""

from __future__ import annotations

import os
import time
from dataclasses import fields as dc_fields
from typing import Any

from framework.config import Settings
from framework.history_provider.adapters.storage_adapter import StorageAdapter
from framework.history_provider.checkpoint_provider import CheckPointProvider
from framework.history_provider.models import Checkpoint, CheckpointCriteria
from framework.utils.logging import get_logger

logger = get_logger()


# ---------------------------------------------------------------------------
# Generic criteria helpers (work for ANY criteria dataclass via reflection)
# ---------------------------------------------------------------------------


def _generic_criteria_filter(entity: Any, criteria: Any) -> bool:
    """Retorna True si *entity* matchea cada campo no-None de *criteria*."""
    for f in dc_fields(criteria):
        if f.name in ("limit", "offset"):
            continue
        val = getattr(criteria, f.name)
        if val is not None and getattr(entity, f.name, None) != val:
            return False
    return True


def _generic_criteria_to_where(criteria: Any) -> tuple[str, dict[str, Any]]:
    """Construye un fragmento WHERE (psycopg) desde campos no-None de *criteria*."""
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


# ---------------------------------------------------------------------------
# Entity descriptors — declarative registration
# ---------------------------------------------------------------------------

_ENTITY_MAP: dict[str, dict[str, Any]] = {
    "checkpoint": {
        "entity_class": Checkpoint,
        "criteria_class": CheckpointCriteria,
        "id_field": "checkpoint_id",
        "file_name": "checkpoints.jsonl",
        "table_name": "checkpoints",
    },
    # Fase 2 (placeholder — schema-ready but providers DESACTIVADOS):
    #   "session", "conversation", "context" — pendientes hasta ADR Fase 2.
}


# ---------------------------------------------------------------------------
# Adapter factories per backend
# ---------------------------------------------------------------------------


def _build_file_adapter(settings: Settings, desc: dict[str, Any]) -> StorageAdapter:
    from framework.history_provider.adapters.file_storage_adapter import FileStorageAdapter

    path = os.path.join(settings.storage.file_dir, desc["file_name"])
    return FileStorageAdapter(
        file_path=path,
        entity_class=desc["entity_class"],
        id_field=desc["id_field"],
        criteria_filter=_generic_criteria_filter,
    )


def _build_postgres_adapter(settings: Settings, desc: dict[str, Any]) -> StorageAdapter:
    from framework.history_provider.adapters.postgres_storage_adapter import PostgresStorageAdapter

    return PostgresStorageAdapter(
        connection_string=settings.storage.postgres_dsn,
        table_name=desc["table_name"],
        entity_class=desc["entity_class"],
        id_field=desc["id_field"],
        criteria_to_where=_generic_criteria_to_where,
    )


_BACKEND_BUILDERS: dict[str, Any] = {
    "file": _build_file_adapter,
    "postgres": _build_postgres_adapter,
}


# ---------------------------------------------------------------------------
# ProviderRegistry
# ---------------------------------------------------------------------------


class ProviderRegistry:
    """Holds providers enabled and exposes verify() for health probe."""

    def __init__(
        self,
        checkpoint: CheckPointProvider | None = None,
    ) -> None:
        self.checkpoint = checkpoint

    def verify(self) -> dict[str, dict[str, Any]]:
        """Probe cada provider habilitado y reporta latency_ms."""
        report: dict[str, dict[str, Any]] = {}

        if self.checkpoint is not None:
            t0 = time.perf_counter()
            try:
                self.checkpoint._adapter.find_all(CheckpointCriteria(limit=1))  # noqa: SLF001
                elapsed = (time.perf_counter() - t0) * 1000
                report["checkpoint"] = {"ok": True, "latency_ms": round(elapsed, 2)}
                logger.info("provider probe passed", provider="checkpoint", latency_ms=round(elapsed, 2))
            except Exception as exc:  # noqa: BLE001 - last-resort: provider probe boundary (GAP-TT)
                # GAP-TT: report["error"] se propaga vía StorageProvider.startup().extra
                # → JSON público de /health/*. Debe ser clase, no str(exc) (DSN,
                # credentials, paths internos). Stacktrace queda en log con exc_info.
                error_type = type(exc).__name__
                elapsed = (time.perf_counter() - t0) * 1000
                report["checkpoint"] = {
                    "ok": False,
                    "latency_ms": round(elapsed, 2),
                    "error_type": error_type,
                }
                logger.error(
                    "provider probe failed",
                    event_code="storage.provider_probe_failed",
                    provider="checkpoint",
                    error_type=error_type,
                    exc_info=True,
                )

        return report


# ---------------------------------------------------------------------------
# Public factory
# ---------------------------------------------------------------------------


def build_providers(settings: Settings) -> ProviderRegistry:
    """Wire adapters y providers basado en *settings*."""
    backend = settings.storage.backend
    if backend not in _BACKEND_BUILDERS:
        raise ValueError(
            f"Unknown storage.backend={backend!r}. "
            f"Supported: {', '.join(_BACKEND_BUILDERS)}"
        )
    builder = _BACKEND_BUILDERS[backend]
    enabled = set(settings.storage.enabled_providers)

    logger.info("building providers", backend=backend, enabled=list(enabled))

    checkpoint: CheckPointProvider | None = None
    if "checkpoint" in enabled:
        adapter = builder(settings, _ENTITY_MAP["checkpoint"])
        checkpoint = CheckPointProvider(adapter)
        logger.info("provider created", provider="checkpoint", backend=backend)

    return ProviderRegistry(checkpoint=checkpoint)
