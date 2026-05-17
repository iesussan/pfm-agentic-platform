"""Checkpoint model — bridge entre `agent_framework.WorkflowCheckpoint` y storage."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Optional

from pydantic import BaseModel, Field


class Checkpoint(BaseModel):
    """Representación persistible de un `WorkflowCheckpoint` de MAF."""

    checkpoint_id: str
    workflow_name: str
    graph_signature_hash: str = ""
    previous_checkpoint_id: Optional[str] = None
    timestamp: str = ""
    iteration_count: int = 0
    version: str = "1.0"
    data: dict[str, Any] = Field(default_factory=dict)


@dataclass
class CheckpointCriteria:
    """Filtros para `find_all` sobre checkpoints."""

    checkpoint_id: Optional[str] = None
    workflow_name: Optional[str] = None
    graph_signature_hash: Optional[str] = None
    limit: int = 100
    offset: int = 0
