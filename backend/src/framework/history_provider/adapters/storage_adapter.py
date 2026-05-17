"""Generic StorageAdapter interface — sync; providers wrap con asyncio.to_thread."""

from __future__ import annotations

from typing import Generic, Optional, Protocol, TypeVar, runtime_checkable

from pydantic import BaseModel

from framework.history_provider.models import Page

T = TypeVar("T", bound=BaseModel)
C = TypeVar("C")


@runtime_checkable
class StorageAdapter(Protocol, Generic[T, C]):
    """Interface CRUD genérica para entidades Pydantic.

    Implementaciones: file (JSONL), postgres (psycopg sync), cosmos, redis.
    Operaciones síncronas — los providers que las exponen las envuelven con
    `asyncio.to_thread` para no bloquear el event loop.
    """

    def find_by_id(self, entity_id: str) -> Optional[T]: ...

    def find_all(self, criteria: C) -> Page[T]: ...

    def save(self, entity: T) -> T: ...

    def save_all(self, entities: list[T]) -> None: ...

    def update_by_id(self, entity_id: str, **kwargs) -> Optional[T]: ...

    def delete_by_id(self, entity_id: str) -> bool: ...
