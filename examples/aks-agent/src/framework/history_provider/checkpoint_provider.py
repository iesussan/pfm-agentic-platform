from __future__ import annotations

import asyncio
from typing import TypeAlias

from agent_framework import (
    CheckpointStorage,
    WorkflowCheckpoint,
)
from agent_framework._workflows._checkpoint_encoding import (
    decode_checkpoint_value,
    encode_checkpoint_value,
)

from framework.history_provider.adapters.storage_adapter import StorageAdapter
from framework.history_provider.models import Checkpoint, CheckpointCriteria
from framework.utils.logging import get_logger

CheckpointID: TypeAlias = str

logger = get_logger()


def _checkpoint_to_entity(cp: WorkflowCheckpoint) -> Checkpoint:
    """Convert a framework ``WorkflowCheckpoint`` into our persistable model."""
    full = cp.to_dict()
    encoded = encode_checkpoint_value(full)
    return Checkpoint(
        checkpoint_id=encoded.pop("checkpoint_id"),
        workflow_name=encoded.pop("workflow_name"),
        graph_signature_hash=encoded.pop("graph_signature_hash"),
        previous_checkpoint_id=encoded.pop("previous_checkpoint_id", None),
        timestamp=encoded.pop("timestamp"),
        iteration_count=encoded.pop("iteration_count", 0),
        version=encoded.pop("version", "1.0"),
        data=encoded,
    )


def _entity_to_checkpoint(entity: Checkpoint) -> WorkflowCheckpoint:
    """Reconstruct a framework ``WorkflowCheckpoint`` from our stored model."""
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
    decoded = decode_checkpoint_value(merged)
    return WorkflowCheckpoint.from_dict(decoded)


class CheckPointProvider(CheckpointStorage):
    """Checkpoint storage backed by a ``StorageAdapter``.

    All public methods are ``async``; the underlying adapter is synchronous,
    so calls are dispatched via ``asyncio.to_thread`` to avoid blocking the
    event loop.
    """

    def __init__(
        self,
        adapter: StorageAdapter[Checkpoint, CheckpointCriteria],
    ) -> None:
        super().__init__()
        self._adapter = adapter

    # -- save ---------------------------------------------------------------

    async def save(self, checkpoint: WorkflowCheckpoint) -> CheckpointID:
        entity = _checkpoint_to_entity(checkpoint)
        saved = await asyncio.to_thread(self._adapter.save, entity)
        logger.info(
            "checkpoint saved",
            checkpoint_id=saved.checkpoint_id,
            workflow=saved.workflow_name,
        )
        return saved.checkpoint_id

    # -- load ---------------------------------------------------------------

    async def load(self, checkpoint_id: CheckpointID) -> WorkflowCheckpoint | None:
        entity = await asyncio.to_thread(self._adapter.find_by_id, checkpoint_id)
        if entity is None:
            return None
        return _entity_to_checkpoint(entity)

    # -- list_checkpoints ---------------------------------------------------

    async def list_checkpoints(self, *, workflow_name: str) -> list[WorkflowCheckpoint]:
        criteria = CheckpointCriteria(workflow_name=workflow_name)
        page = await asyncio.to_thread(self._adapter.find_all, criteria)
        return [_entity_to_checkpoint(e) for e in page.data]

    # -- update_by_id -------------------------------------------------------

    async def update_by_id(
        self, checkpoint_id: CheckpointID, **kwargs
    ) -> WorkflowCheckpoint | None:
        entity = await asyncio.to_thread(
            self._adapter.update_by_id, checkpoint_id, **kwargs
        )
        if entity is None:
            return None
        logger.info("checkpoint updated", checkpoint_id=checkpoint_id)
        return _entity_to_checkpoint(entity)

    # -- delete -------------------------------------------------------------

    async def delete(self, checkpoint_id: CheckpointID) -> bool:
        deleted = await asyncio.to_thread(self._adapter.delete_by_id, checkpoint_id)
        logger.info("checkpoint deleted", checkpoint_id=checkpoint_id, deleted=deleted)
        return deleted

    # -- get_latest ---------------------------------------------------------

    async def get_latest(self, *, workflow_name: str) -> WorkflowCheckpoint | None:
        criteria = CheckpointCriteria(workflow_name=workflow_name, limit=1)
        page = await asyncio.to_thread(self._adapter.find_all, criteria)
        if not page.data:
            return None
        # Rely on adapter ordering (newest first); pick the one with the
        # highest timestamp as a safeguard.
        latest_entity = max(page.data, key=lambda e: e.timestamp)
        return _entity_to_checkpoint(latest_entity)

    # -- list_checkpoint_ids ------------------------------------------------

    async def list_checkpoint_ids(self, *, workflow_name: str) -> list[CheckpointID]:
        criteria = CheckpointCriteria(workflow_name=workflow_name)
        page = await asyncio.to_thread(self._adapter.find_all, criteria)
        return [e.checkpoint_id for e in page.data]
