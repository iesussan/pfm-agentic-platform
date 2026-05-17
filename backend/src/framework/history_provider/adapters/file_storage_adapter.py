"""FileStorageAdapter — append-only JSONL, ideal para CI tests + dev sin Postgres.

Cada entidad se serializa como una línea JSON al final del archivo.
`find_by_id` y filtros recorren el archivo entero (O(n)) — aceptable para
tests con <10K registros. NO usar en prod.

Pattern de update: append una nueva línea con `entity_id` que ya existe; el
adapter retorna el último registro coincidente.

**T3.7 (AC1 extension)**: lineas inválidas (JSON malformado o schema fail)
se SKIPean para resilencia, pero emiten un structured warning con
`event_code="file_storage.corrupted_line_skipped"`, `line_number`, `error_type`.
NO se logea el contenido raw de la línea (puede contener PII). Cualquier otra
excepción (IO, permisos, runtime) NO es capturada — propaga normalmente.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Callable, Generic, Optional, TypeVar

from pydantic import BaseModel, ValidationError

from framework.history_provider.models import Page
from framework.utils.logging import get_logger

_logger = get_logger(component="history_provider.file_storage_adapter")

T = TypeVar("T", bound=BaseModel)
C = TypeVar("C")


class FileStorageAdapter(Generic[T, C]):
    """Adapter JSONL para CI / dev local sin DB."""

    def __init__(
        self,
        file_path: str | Path,
        entity_class: type[T],
        id_field: str,
        criteria_filter: Callable[[T, C], bool],
    ) -> None:
        self._path = Path(file_path)
        self._path.parent.mkdir(parents=True, exist_ok=True)
        self._path.touch(exist_ok=True)
        self._entity_class = entity_class
        self._id_field = id_field
        self._criteria_filter = criteria_filter

    # ---- helpers ---------------------------------------------------------

    def _read_all(self) -> list[T]:
        if not self._path.exists() or self._path.stat().st_size == 0:
            return []
        out: list[T] = []
        with self._path.open(encoding="utf-8") as f:
            for line_number, raw in enumerate(f, start=1):
                line = raw.strip()
                if not line:
                    continue
                try:
                    out.append(self._entity_class.model_validate_json(line))
                except (json.JSONDecodeError, ValidationError, ValueError) as exc:
                    # Boundary narrow: solo errores esperables de parseo.
                    # Cualquier otra excepción (IOError, runtime) propaga.
                    # Anti-PII: NO loguear `line` raw (puede contener user_id,
                    # blob_path, emails). Solo metadatos: línea + clase de error.
                    _logger.warning(
                        "file_storage: corrupted line skipped",
                        event_code="file_storage.corrupted_line_skipped",
                        line_number=line_number,
                        error_type=type(exc).__name__,
                    )
                    continue
        return out

    def _write_all(self, entities: list[T]) -> None:
        # Reescribe el archivo con una línea por entidad (deduplicación incluida).
        with self._path.open("w", encoding="utf-8") as f:
            for e in entities:
                f.write(e.model_dump_json() + "\n")

    @staticmethod
    def _entity_id(entity: BaseModel, id_field: str) -> Any:
        return getattr(entity, id_field)

    # ---- CRUD -----------------------------------------------------------

    def find_by_id(self, entity_id: str) -> Optional[T]:
        for e in reversed(self._read_all()):  # último append wins
            if self._entity_id(e, self._id_field) == entity_id:
                return e
        return None

    def find_all(self, criteria: C) -> Page[T]:
        all_entities = self._read_all()
        # Dedupe por id (último gana)
        seen: dict[Any, T] = {}
        for e in all_entities:
            seen[self._entity_id(e, self._id_field)] = e
        deduped = list(seen.values())

        filtered = [e for e in deduped if self._criteria_filter(e, criteria)]

        limit = getattr(criteria, "limit", 100) or 100
        offset = getattr(criteria, "offset", 0) or 0
        page_data = filtered[offset : offset + limit]
        return Page(
            data=page_data,
            total=len(filtered),
            limit=limit,
            offset=offset,
            has_more=offset + limit < len(filtered),
        )

    def save(self, entity: T) -> T:
        # Append-only: re-escribimos el archivo con dedupe por id (último gana)
        existing = self._read_all()
        existing.append(entity)
        # Dedupe manteniendo último
        seen: dict[Any, T] = {}
        for e in existing:
            seen[self._entity_id(e, self._id_field)] = e
        self._write_all(list(seen.values()))
        return entity

    def save_all(self, entities: list[T]) -> None:
        for e in entities:
            self.save(e)

    def update_by_id(self, entity_id: str, **kwargs) -> Optional[T]:
        existing = self.find_by_id(entity_id)
        if existing is None:
            return None
        updated = existing.model_copy(update=kwargs)
        return self.save(updated)

    def delete_by_id(self, entity_id: str) -> bool:
        all_entities = self._read_all()
        seen: dict[Any, T] = {}
        for e in all_entities:
            seen[self._entity_id(e, self._id_field)] = e
        if entity_id not in seen:
            return False
        del seen[entity_id]
        self._write_all(list(seen.values()))
        return True
