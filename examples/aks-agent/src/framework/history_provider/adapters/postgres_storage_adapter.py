"""PostgreSQL storage adapter using psycopg v3 (synchronous).

Each entity type maps to one table whose columns must exactly match the
Pydantic model's field names.  The adapter is fully generic: pass the
entity class, primary-key field name, and an optional ``criteria_to_where``
callable at construction time to make it work for any entity / table.

Installation requirement (already in pyproject.toml):
    psycopg[binary]>=3.1

Usage:

    from framework.history_provider.adapters import PostgresStorageAdapter
    from framework.history_provider.models import Session, SessionCriteria

    def session_where(c: SessionCriteria) -> tuple[str, dict]:
        clauses, params = ["TRUE"], {}
        if c.user_email:
            clauses.append("user_email = %(user_email)s")
            params["user_email"] = c.user_email
        if c.agent_id:
            clauses.append("agent_id = %(agent_id)s")
            params["agent_id"] = c.agent_id
        return " AND ".join(clauses), params

    adapter = PostgresStorageAdapter(
        connection_string="postgresql://user:pass@localhost:5432/mydb",
        table_name="sessions",
        entity_class=Session,
        id_field="session_id",
        criteria_to_where=session_where,
    )

Notes:
- datetime fields are stored/retrieved natively by psycopg v3.
- dict / list fields should use JSONB columns; psycopg v3 serialises them
  automatically when the ``psycopg.types.json`` type loader is registered
  (default when using ``psycopg[binary]``).
- The adapter opens and closes a connection per operation.  For production
  use, replace ``_connect()`` with a connection-pool call (e.g.
  ``psycopg_pool.ConnectionPool``).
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

# Type alias: WHERE clause SQL + named parameters dict
WhereClause = tuple[str, dict[str, Any]]

_SAFE_IDENTIFIER_RE = re.compile(r"^[a-zA-Z_][a-zA-Z0-9_]*$")


def _validate_identifier(value: str, label: str) -> str:
    """Validate that *value* is a safe SQL identifier (table/column name)."""
    if not _SAFE_IDENTIFIER_RE.match(value):
        raise ValueError(
            f"Invalid {label}: {value!r}. "
            "Only alphanumeric characters and underscores are allowed."
        )
    return value


def _jsonb_wrap(params: dict[str, Any]) -> dict[str, Any]:
    """Wrap dict/list values with ``Jsonb()`` so psycopg serialises them for JSONB columns."""
    return {
        k: Jsonb(v) if isinstance(v, (dict, list)) else v
        for k, v in params.items()
    }


class PostgresStorageAdapter(StorageAdapter[T, C], Generic[T, C]):
    """Generic synchronous PostgreSQL adapter backed by psycopg v3.

    Args:
        connection_string: libpq connection string (DSN or keyword-value).
        table_name:        Target table name (validated against safe pattern).
        entity_class:      Pydantic model class for deserialisation.
        id_field:          Primary-key column / field name on the entity.
        criteria_to_where: Maps a criteria object to ``(WHERE SQL, params)``.
                           The SQL fragment uses ``%(name)s`` placeholders.
                           Defaults to ``"TRUE"`` (no filtering).
    """

    def __init__(
        self,
        connection_string: str,
        table_name: str,
        entity_class: type[T],
        id_field: str,
        criteria_to_where: Callable[[C], WhereClause] | None = None,
    ) -> None:
        # psycopg v3 expects "postgresql://" — strip SQLAlchemy-style drivers.
        self._conn_str = re.sub(r"^postgresql\+\w+://", "postgresql://", connection_string)
        self._table = _validate_identifier(table_name, "table_name")
        self._table_id = sql.Identifier(table_name)
        self._entity_class = entity_class
        self._id_field = _validate_identifier(id_field, "id_field")
        self._id_field_id = sql.Identifier(id_field)
        self._criteria_to_where: Callable[[C], WhereClause] = criteria_to_where or (
            lambda _c: ("TRUE", {})
        )

    # ------------------------------------------------------------------
    # Internal helpers
    # ------------------------------------------------------------------

    def _connect(self) -> psycopg.Connection:
        return psycopg.connect(self._conn_str, row_factory=dict_row)

    def _to_entity(self, row: dict[str, Any]) -> T:
        return self._entity_class.model_validate(row)

    def _build_upsert(self, data: dict[str, Any]) -> sql.Composed:
        """Build a safe INSERT ... ON CONFLICT DO UPDATE statement."""
        columns = sql.SQL(", ").join(sql.Identifier(k) for k in data)
        placeholders = sql.SQL(", ").join(sql.Placeholder(k) for k in data)
        conflict_updates = sql.SQL(", ").join(
            sql.SQL("{col} = EXCLUDED.{col}").format(col=sql.Identifier(k))
            for k in data
            if k != self._id_field
        )
        return sql.SQL(
            "INSERT INTO {table} ({columns}) "
            "VALUES ({placeholders}) "
            "ON CONFLICT ({id_field}) DO UPDATE SET {updates}"
        ).format(
            table=self._table_id,
            columns=columns,
            placeholders=placeholders,
            id_field=self._id_field_id,
            updates=conflict_updates,
        )

    # ------------------------------------------------------------------
    # StorageAdapter interface
    # ------------------------------------------------------------------

    def find_by_id(self, entity_id: str) -> Optional[T]:
        query = sql.SQL("SELECT * FROM {table} WHERE {id_field} = %(id)s").format(
            table=self._table_id,
            id_field=self._id_field_id,
        )
        with self._connect() as conn:
            with conn.cursor() as cur:
                cur.execute(query, {"id": entity_id})
                row = cur.fetchone()
        return self._to_entity(row) if row else None

    def save(self, entity: T) -> T:
        data = entity.model_dump()
        query = self._build_upsert(data)
        with self._connect() as conn:
            with conn.cursor() as cur:
                cur.execute(query, _jsonb_wrap(data))
        return entity

    def update_by_id(self, entity_id: str, **kwargs: Any) -> Optional[T]:
        if not kwargs:
            return self.find_by_id(entity_id)
        for key in kwargs:
            _validate_identifier(key, "update column")
        set_clause = sql.SQL(", ").join(
            sql.SQL("{col} = %({col})s").format(col=sql.Identifier(k))
            for k in kwargs
        )
        params: dict[str, Any] = {**kwargs, "_id": entity_id}
        query = sql.SQL(
            "UPDATE {table} SET {set_clause} WHERE {id_field} = %(_id)s"
        ).format(
            table=self._table_id,
            set_clause=set_clause,
            id_field=self._id_field_id,
        )
        with self._connect() as conn:
            with conn.cursor() as cur:
                cur.execute(query, _jsonb_wrap(params))
                if cur.rowcount == 0:
                    return None
        return self.find_by_id(entity_id)

    def delete_by_id(self, entity_id: str) -> bool:
        query = sql.SQL("DELETE FROM {table} WHERE {id_field} = %(id)s").format(
            table=self._table_id,
            id_field=self._id_field_id,
        )
        with self._connect() as conn:
            with conn.cursor() as cur:
                cur.execute(query, {"id": entity_id})
                return cur.rowcount > 0

    def find_all(self, criteria: C) -> Page[T]:
        where_sql, where_params = self._criteria_to_where(criteria)
        limit: int = getattr(criteria, "limit", 20)
        offset: int = getattr(criteria, "offset", 0)

        count_query = sql.SQL(
            "SELECT COUNT(*) AS total FROM {table} WHERE " + where_sql
        ).format(table=self._table_id)
        data_query = sql.SQL(
            "SELECT * FROM {table} WHERE " + where_sql
            + " ORDER BY created_at DESC LIMIT %(limit)s OFFSET %(offset)s"
        ).format(table=self._table_id)

        with self._connect() as conn:
            with conn.cursor() as cur:
                cur.execute(count_query, where_params)
                count_row = cur.fetchone()
                total: int = count_row["total"] if count_row else 0

                cur.execute(data_query, {**where_params, "limit": limit, "offset": offset})
                rows = cur.fetchall()

        return Page(
            data=[self._to_entity(r) for r in rows],
            total=total,
            limit=limit,
            offset=offset,
            has_more=(offset + limit) < total,
        )

    def save_all(self, entities: list[T]) -> list[T]:
        if not entities:
            return entities

        sample = entities[0].model_dump()
        query = self._build_upsert(sample)
        with self._connect() as conn:
            with conn.cursor() as cur:
                cur.executemany(query, [_jsonb_wrap(e.model_dump()) for e in entities])
        return entities
