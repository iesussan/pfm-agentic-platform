"""PostgresStorageAdapter — psycopg v3 sync, table-per-entity.

Cada entidad mapea a una tabla cuyas columnas matchean los campos del modelo
Pydantic. Adapter genérico: pasa entity_class, id_field, criteria_to_where
en construcción para reusar para cualquier entidad/tabla.

Notas:
- datetime fields se almacenan/recuperan nativos por psycopg v3.
- dict/list fields → columnas JSONB; psycopg v3 los serializa con `Jsonb()`.
- Adapter abre y cierra una conexión por operación. Para prod, considerar
  `psycopg_pool.ConnectionPool`.
"""

from __future__ import annotations

import re
from typing import Any, Callable, Generic, Optional, TypeVar

import psycopg
from psycopg import sql
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb
from pydantic import BaseModel

from framework.history_provider.adapters.storage_adapter import StorageAdapter
from framework.history_provider.models import Page

T = TypeVar("T", bound=BaseModel)
C = TypeVar("C")

WhereClause = tuple[str, dict[str, Any]]

_SAFE_IDENT = re.compile(r"^[a-zA-Z_][a-zA-Z0-9_]*$")


def _validate_identifier(value: str, label: str) -> str:
    if not _SAFE_IDENT.match(value):
        raise ValueError(
            f"Invalid {label}: {value!r}. Only alphanumeric and underscores allowed."
        )
    return value


def _jsonb_wrap(params: dict[str, Any]) -> dict[str, Any]:
    """Envuelve dict/list values con `Jsonb()` para columnas JSONB."""
    return {
        k: Jsonb(v) if isinstance(v, (dict, list)) else v
        for k, v in params.items()
    }


class PostgresStorageAdapter(StorageAdapter[T, C], Generic[T, C]):
    def __init__(
        self,
        connection_string: str,
        table_name: str,
        entity_class: type[T],
        id_field: str,
        criteria_to_where: Callable[[C], WhereClause],
    ) -> None:
        self._dsn = connection_string
        self._table = _validate_identifier(table_name, "table_name")
        self._entity_class = entity_class
        self._id_field = _validate_identifier(id_field, "id_field")
        self._criteria_to_where = criteria_to_where
        # Columnas = nombres de fields del Pydantic model
        self._columns = list(entity_class.model_fields.keys())

    def _connect(self):
        return psycopg.connect(self._dsn, row_factory=dict_row)

    def _row_to_entity(self, row: dict) -> T:
        return self._entity_class.model_validate(row)

    def find_by_id(self, entity_id: str) -> Optional[T]:
        q = sql.SQL("SELECT * FROM {tbl} WHERE {id} = %(id)s LIMIT 1").format(
            tbl=sql.Identifier(self._table),
            id=sql.Identifier(self._id_field),
        )
        with self._connect() as conn, conn.cursor() as cur:
            cur.execute(q, {"id": entity_id})
            row = cur.fetchone()
            return self._row_to_entity(row) if row else None

    def find_all(self, criteria: C) -> Page[T]:
        where_sql, params = self._criteria_to_where(criteria)
        limit = getattr(criteria, "limit", 100) or 100
        offset = getattr(criteria, "offset", 0) or 0

        count_q = sql.SQL("SELECT COUNT(*) AS n FROM {tbl} WHERE {where}").format(
            tbl=sql.Identifier(self._table),
            where=sql.SQL(where_sql),
        )
        list_q = sql.SQL(
            "SELECT * FROM {tbl} WHERE {where} ORDER BY {id} DESC LIMIT %(_limit)s OFFSET %(_offset)s"
        ).format(
            tbl=sql.Identifier(self._table),
            where=sql.SQL(where_sql),
            id=sql.Identifier(self._id_field),
        )
        with self._connect() as conn, conn.cursor() as cur:
            cur.execute(count_q, params)
            total = (cur.fetchone() or {"n": 0})["n"]

            cur.execute(list_q, {**params, "_limit": limit, "_offset": offset})
            rows = cur.fetchall()
            data = [self._row_to_entity(r) for r in rows]

        return Page(
            data=data,
            total=int(total),
            limit=limit,
            offset=offset,
            has_more=offset + limit < int(total),
        )

    def save(self, entity: T) -> T:
        """Upsert por id_field."""
        d = entity.model_dump()
        d_wrapped = _jsonb_wrap(d)

        cols = self._columns
        col_idents = sql.SQL(", ").join(sql.Identifier(c) for c in cols)
        placeholders = sql.SQL(", ").join(sql.Placeholder(c) for c in cols)
        update_set = sql.SQL(", ").join(
            sql.SQL("{col} = EXCLUDED.{col}").format(col=sql.Identifier(c))
            for c in cols
            if c != self._id_field
        )

        q = sql.SQL(
            "INSERT INTO {tbl} ({cols}) VALUES ({vals}) "
            "ON CONFLICT ({id}) DO UPDATE SET {sets} "
            "RETURNING *"
        ).format(
            tbl=sql.Identifier(self._table),
            cols=col_idents,
            vals=placeholders,
            id=sql.Identifier(self._id_field),
            sets=update_set,
        )

        with self._connect() as conn, conn.cursor() as cur:
            cur.execute(q, d_wrapped)
            row = cur.fetchone()
            conn.commit()
            return self._row_to_entity(row) if row else entity

    def save_all(self, entities: list[T]) -> None:
        for e in entities:
            self.save(e)

    def update_by_id(self, entity_id: str, **kwargs) -> Optional[T]:
        if not kwargs:
            return self.find_by_id(entity_id)

        # Validar que cada key es columna conocida
        invalid = [k for k in kwargs if k not in self._columns]
        if invalid:
            raise ValueError(f"Unknown columns in update_by_id: {invalid}")

        kwargs_wrapped = _jsonb_wrap(kwargs)
        sets = sql.SQL(", ").join(
            sql.SQL("{col} = {ph}").format(col=sql.Identifier(c), ph=sql.Placeholder(c))
            for c in kwargs
        )
        q = sql.SQL(
            "UPDATE {tbl} SET {sets} WHERE {id} = %(_id)s RETURNING *"
        ).format(
            tbl=sql.Identifier(self._table),
            sets=sets,
            id=sql.Identifier(self._id_field),
        )

        with self._connect() as conn, conn.cursor() as cur:
            cur.execute(q, {**kwargs_wrapped, "_id": entity_id})
            row = cur.fetchone()
            conn.commit()
            return self._row_to_entity(row) if row else None

    def delete_by_id(self, entity_id: str) -> bool:
        q = sql.SQL("DELETE FROM {tbl} WHERE {id} = %(id)s").format(
            tbl=sql.Identifier(self._table),
            id=sql.Identifier(self._id_field),
        )
        with self._connect() as conn, conn.cursor() as cur:
            cur.execute(q, {"id": entity_id})
            conn.commit()
            return cur.rowcount > 0
