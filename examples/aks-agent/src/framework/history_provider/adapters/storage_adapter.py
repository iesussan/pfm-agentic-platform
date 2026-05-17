"""Abstract storage adapter.

Providers (SessionProvider, ConversationProvider, ContextProvider, …) depend
only on this interface. Any concrete backend (Postgres, Redis, file, Cosmos)
is injected at construction time, making backends fully interchangeable without
touching provider logic.

Usage pattern (composition, not inheritance):

    adapter: StorageAdapter[Session, SessionCriteria] = PostgresStorageAdapter(...)
    provider = SessionProvider(adapter)
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from typing import Generic, Optional, TypeVar

from framework.history_provider.models import Page

T = TypeVar("T")
C = TypeVar("C")


class StorageAdapter(ABC, Generic[T, C]):

    @abstractmethod
    def find_by_id(self, entity_id: str) -> Optional[T]:
        """Return the entity matching *entity_id*, or None if not found."""

    @abstractmethod
    def save(self, entity: T) -> T:
        """Persist a new entity and return the saved instance."""

    @abstractmethod
    def update_by_id(self, entity_id: str, **kwargs) -> Optional[T]:
        """Apply field-level updates and return the updated entity, or None."""

    @abstractmethod
    def delete_by_id(self, entity_id: str) -> bool:
        """Delete by primary key. Returns True if the record existed."""

    @abstractmethod
    def find_all(self, criteria: C) -> Page[T]:
        """Return a paginated, filtered result set."""

    @abstractmethod
    def save_all(self, entities: list[T]) -> list[T]:
        """Bulk-insert entities and return the saved list."""
