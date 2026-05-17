"""JSON-lines flat-file storage adapter.

Each entity is stored as one JSON line (JSONL format) in the target file.
All reads load the full file; writes rewrite it atomically via a temp-file swap.
Suitable for development, testing, and small workloads.

Usage:

    from framework.history_provider.adapters import FileStorageAdapter
    from framework.history_provider.models import Session, SessionCriteria

    def session_filter(entity: Session, criteria: SessionCriteria) -> bool:
        if criteria.user_email and entity.user_email != criteria.user_email:
            return False
        if criteria.agent_id and entity.agent_id != criteria.agent_id:
            return False
        return True

    adapter = FileStorageAdapter(
        file_path="data/sessions.jsonl",
        entity_class=Session,
        id_field="session_id",
        criteria_filter=session_filter,
    )
"""

from __future__ import annotations

import os
import pathlib
import tempfile
from typing import Any, Callable, Generic, Optional, TypeVar

from pydantic import BaseModel

from framework.history_provider.adapters.storage_adapter import StorageAdapter
from framework.history_provider.models import Page

T = TypeVar("T", bound=BaseModel)
C = TypeVar("C")


class FileStorageAdapter(StorageAdapter[T, C], Generic[T, C]):
    """JSONL-backed storage adapter for Pydantic entities.

    Args:
        file_path:       Path to the ``.jsonl`` file (created on first write).
        entity_class:    Pydantic model class used for serialisation / deserialisation.
        id_field:        Name of the primary-key field on the entity
                         (e.g. ``"session_id"``, ``"message_id"``).
        criteria_filter: Optional callable ``(entity, criteria) -> bool``.
                         Return ``True`` to include the entity in ``find_all`` results.
                         Defaults to accepting every entity.
    """

    def __init__(
        self,
        file_path: str,
        entity_class: type[T],
        id_field: str,
        criteria_filter: Callable[[T, C], bool] | None = None,
    ) -> None:
        self._path = pathlib.Path(file_path)
        self._entity_class = entity_class
        self._id_field = id_field
        self._criteria_filter: Callable[[T, C], bool] = criteria_filter or (
            lambda _entity, _criteria: True
        )

    # ------------------------------------------------------------------
    # Internal helpers
    # ------------------------------------------------------------------

    def _load_all(self) -> list[T]:
        """Read and deserialise every line in the JSONL file."""
        if not self._path.exists():
            return []
        entities: list[T] = []
        for line in self._path.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if line:
                entities.append(self._entity_class.model_validate_json(line))
        return entities

    def _persist_all(self, entities: list[T]) -> None:
        """Atomically overwrite the JSONL file with *entities*."""
        self._path.parent.mkdir(parents=True, exist_ok=True)
        content = "\n".join(e.model_dump_json() for e in entities)
        # Write to a temp file in the same directory, then rename for atomicity.
        fd, tmp_path = tempfile.mkstemp(dir=self._path.parent, suffix=".tmp")
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as fh:
                fh.write(content)
            os.replace(tmp_path, self._path)
        except Exception:
            os.unlink(tmp_path)
            raise

    def _get_id(self, entity: T) -> Any:
        return getattr(entity, self._id_field)

    # ------------------------------------------------------------------
    # StorageAdapter interface
    # ------------------------------------------------------------------

    def find_by_id(self, entity_id: str) -> Optional[T]:
        return next(
            (e for e in self._load_all() if str(self._get_id(e)) == entity_id),
            None,
        )

    def save(self, entity: T) -> T:
        entities = self._load_all()
        entity_id = str(self._get_id(entity))
        replaced = False
        new_list: list[T] = []
        for existing in entities:
            if str(self._get_id(existing)) == entity_id:
                new_list.append(entity)
                replaced = True
            else:
                new_list.append(existing)
        if not replaced:
            new_list.append(entity)
        self._persist_all(new_list)
        return entity

    def update_by_id(self, entity_id: str, **kwargs: Any) -> Optional[T]:
        entities = self._load_all()
        updated: Optional[T] = None
        new_list: list[T] = []
        for e in entities:
            if str(self._get_id(e)) == entity_id:
                updated = e.model_copy(update=kwargs)
                new_list.append(updated)
            else:
                new_list.append(e)
        if updated is not None:
            self._persist_all(new_list)
        return updated

    def delete_by_id(self, entity_id: str) -> bool:
        entities = self._load_all()
        new_list = [e for e in entities if str(self._get_id(e)) != entity_id]
        if len(new_list) == len(entities):
            return False
        self._persist_all(new_list)
        return True

    def find_all(self, criteria: C) -> Page[T]:
        all_entities = self._load_all()
        filtered = [e for e in all_entities if self._criteria_filter(e, criteria)]
        total = len(filtered)
        limit: int = getattr(criteria, "limit", 20)
        offset: int = getattr(criteria, "offset", 0)
        page_data = filtered[offset : offset + limit]
        return Page(
            data=page_data,
            total=total,
            limit=limit,
            offset=offset,
            has_more=(offset + limit) < total,
        )

    def save_all(self, entities: list[T]) -> list[T]:
        # Optimised path: merge the incoming batch with existing data in one pass.
        existing = {str(self._get_id(e)): e for e in self._load_all()}
        for entity in entities:
            existing[str(self._get_id(entity))] = entity
        self._persist_all(list(existing.values()))
        return entities
