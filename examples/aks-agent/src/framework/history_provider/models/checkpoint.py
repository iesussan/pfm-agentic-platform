from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any, Optional

from pydantic import BaseModel, Field


class Checkpoint(BaseModel):
    """Persistable representation of a ``WorkflowCheckpoint``.

    Stores the full checkpoint payload as a JSON-serialisable dict so
    any storage backend (file, Postgres JSONB, Cosmos, Redis) can persist
    and restore it without knowing the internal structure.
    """

    checkpoint_id: str = Field(..., description="Unique checkpoint identifier.")
    workflow_name: str = Field(..., description="Logical workflow name.")
    graph_signature_hash: str = Field(..., description="Hash of the workflow graph topology.")
    previous_checkpoint_id: Optional[str] = Field(None, description="Previous checkpoint in the chain.")
    timestamp: str = Field(..., description="ISO-8601 creation timestamp.")
    iteration_count: int = Field(0, description="Iteration number when checkpoint was created.")
    version: str = Field("1.0", description="Checkpoint format version.")
    data: dict[str, Any] = Field(
        default_factory=dict,
        description="Full checkpoint payload (messages, state, pending events, metadata).",
    )
    created_at: datetime = Field(
        default_factory=lambda: datetime.now(timezone.utc),
        description="Row creation timestamp for ordering and audit.",
    )


@dataclass
class CheckpointCriteria:
    workflow_name: Optional[str] = None
    limit: int = 20
    offset: int = 0
