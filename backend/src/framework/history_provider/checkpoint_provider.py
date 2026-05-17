"""CheckPointProvider — extiende `agent_framework.CheckpointStorage`.

Bridge entre los `WorkflowCheckpoint` de MAF y la capa de storage genérica.
Persiste checkpoints en cualquier `StorageAdapter` (file, postgres, ...).

NOTA sobre MAF 1.2.2: la API de CheckpointStorage incluye:
  - save(checkpoint) -> str (checkpoint_id)
  - load(checkpoint_id) -> WorkflowCheckpoint | None
  - list_checkpoints(*, workflow_name) -> list[WorkflowCheckpoint]
  - update_by_id(checkpoint_id, **kwargs) -> WorkflowCheckpoint | None  (custom miluca)
  - delete(checkpoint_id) -> bool
  - get_latest(*, workflow_name) -> WorkflowCheckpoint | None
  - list_checkpoint_ids(*, workflow_name) -> list[str]

Si la API de MAF cambia entre versiones, ajustar aquí; el resto del framework
no toca CheckpointStorage directamente.
"""

from __future__ import annotations

import asyncio
from typing import Any, Optional, TypeAlias

from framework.history_provider.adapters.storage_adapter import StorageAdapter
from framework.history_provider.models import Checkpoint, CheckpointCriteria
from framework.utils.logging import get_logger

logger = get_logger()

CheckpointID: TypeAlias = str

# Lazy imports para no romper si MAF no está instalado en algún test.
try:
    from agent_framework import CheckpointStorage, WorkflowCheckpoint  # type: ignore
    _MAF_AVAILABLE = True
except ImportError:  # pragma: no cover
    CheckpointStorage = object  # type: ignore[misc, assignment]
    WorkflowCheckpoint = None  # type: ignore[misc, assignment]
    _MAF_AVAILABLE = False


def _wfc_to_entity(cp: Any) -> Checkpoint:
    """Convierte un `WorkflowCheckpoint` MAF a nuestra entidad persistible."""
    full = cp.to_dict() if hasattr(cp, "to_dict") else dict(cp)
    return Checkpoint(
        checkpoint_id=full.get("checkpoint_id", ""),
        workflow_name=full.get("workflow_name", ""),
        graph_signature_hash=full.get("graph_signature_hash", ""),
        previous_checkpoint_id=full.get("previous_checkpoint_id"),
        timestamp=str(full.get("timestamp", "")),
        iteration_count=int(full.get("iteration_count", 0)),
        version=str(full.get("version", "1.0")),
        data={k: v for k, v in full.items() if k not in {
            "checkpoint_id", "workflow_name", "graph_signature_hash",
            "previous_checkpoint_id", "timestamp", "iteration_count", "version",
        }},
    )


def _entity_to_wfc(entity: Checkpoint) -> Any:
    """Reconstruye un `WorkflowCheckpoint` MAF desde nuestra entidad."""
    if not _MAF_AVAILABLE:
        raise RuntimeError("agent_framework no instalado — CheckPointProvider requiere MAF")
    merged: dict = {
        "checkpoint_id": entity.checkpoint_id,
        "workflow_name": entity.workflow_name,
        "graph_signature_hash": entity.graph_signature_hash,
        "previous_checkpoint_id": entity.previous_checkpoint_id,
        "timestamp": entity.timestamp,
        "iteration_count": entity.iteration_count,
        "version": entity.version,
        **entity.data,
    }
    return WorkflowCheckpoint.from_dict(merged)  # type: ignore[union-attr]


class CheckPointProvider(CheckpointStorage):  # type: ignore[misc, valid-type]
    """Storage de checkpoints con `StorageAdapter` debajo.

    Operaciones públicas son async; el adapter es sync y se despacha vía
    `asyncio.to_thread` para no bloquear el event loop.
    """

    def __init__(
        self,
        adapter: StorageAdapter[Checkpoint, CheckpointCriteria],
    ) -> None:
        if _MAF_AVAILABLE:
            super().__init__()
        self._adapter = adapter

    # -- save ---------------------------------------------------------------

    async def save(self, checkpoint: Any) -> CheckpointID:  # WorkflowCheckpoint
        entity = _wfc_to_entity(checkpoint)
        saved = await asyncio.to_thread(self._adapter.save, entity)
        logger.info(
            "checkpoint saved",
            checkpoint_id=saved.checkpoint_id,
            workflow=saved.workflow_name,
        )
        return saved.checkpoint_id

    # -- load ---------------------------------------------------------------

    async def load(self, checkpoint_id: CheckpointID) -> Optional[Any]:
        entity = await asyncio.to_thread(self._adapter.find_by_id, checkpoint_id)
        if entity is None:
            return None
        return _entity_to_wfc(entity)

    # -- list_checkpoints ---------------------------------------------------

    async def list_checkpoints(self, *, workflow_name: str) -> list[Any]:
        criteria = CheckpointCriteria(workflow_name=workflow_name)
        page = await asyncio.to_thread(self._adapter.find_all, criteria)
        return [_entity_to_wfc(e) for e in page.data]

    # -- update_by_id -------------------------------------------------------

    async def update_by_id(
        self, checkpoint_id: CheckpointID, **kwargs: Any
    ) -> Optional[Any]:
        entity = await asyncio.to_thread(
            self._adapter.update_by_id, checkpoint_id, **kwargs
        )
        if entity is None:
            return None
        logger.info("checkpoint updated", checkpoint_id=checkpoint_id)
        return _entity_to_wfc(entity)

    # -- delete -------------------------------------------------------------

    async def delete(self, checkpoint_id: CheckpointID) -> bool:
        deleted = await asyncio.to_thread(self._adapter.delete_by_id, checkpoint_id)
        logger.info("checkpoint deleted", checkpoint_id=checkpoint_id, deleted=deleted)
        return deleted

    # -- get_latest ---------------------------------------------------------

    async def get_latest(self, *, workflow_name: str) -> Optional[Any]:
        criteria = CheckpointCriteria(workflow_name=workflow_name, limit=1000)
        page = await asyncio.to_thread(self._adapter.find_all, criteria)
        if not page.data:
            return None
        latest = max(page.data, key=lambda e: e.timestamp)
        return _entity_to_wfc(latest)

    # -- list_checkpoint_ids ------------------------------------------------

    async def list_checkpoint_ids(self, *, workflow_name: str) -> list[CheckpointID]:
        criteria = CheckpointCriteria(workflow_name=workflow_name)
        page = await asyncio.to_thread(self._adapter.find_all, criteria)
        return [e.checkpoint_id for e in page.data]
