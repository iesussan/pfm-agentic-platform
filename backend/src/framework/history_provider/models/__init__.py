"""Persistable models para storage layer."""

from typing import Generic, TypeVar

from pydantic import BaseModel

from framework.history_provider.models.checkpoint import Checkpoint, CheckpointCriteria

T = TypeVar("T")


class Page(BaseModel, Generic[T]):
    """Resultado paginado de `find_all`."""

    data: list[T]
    total: int
    limit: int
    offset: int
    has_more: bool


__all__ = [
    "Checkpoint",
    "CheckpointCriteria",
    "Page",
]
