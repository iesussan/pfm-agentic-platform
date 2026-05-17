"""users_repo — acceso a tabla `users` con awareness de Row-Level Security.

`find_by_id` setea la GUC `app.current_user_id` antes del SELECT, de modo que
la policy `user_self_access` matchee. `find_by_provider_subject` y
`upsert_on_login` (login flow) usan el bypass automático que tiene el dueño
de la tabla cuando RLS está habilitada (no afecta al user runtime que NO
es dueño en prod).

En miluca v0.1.0 NO hay roles BYPASSRLS distintos: la conexión es del owner.
Si esto cambia (ej: prod con role `miluca_app` separado), `find_by_provider_subject`
y `upsert_on_login` deberán usar una conexión BYPASSRLS dedicada.

Referencias:
- https://www.postgresql.org/docs/current/ddl-rowsecurity.html
- migration 003_users_table.py
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Optional

import psycopg
from psycopg.rows import dict_row

from framework.errors import DataCorruptionError


@dataclass(frozen=True)
class UserRow:
    """Fila de la tabla `users` deserializada."""

    id: str
    email: str
    provider: str
    provider_subject: str
    display_name: str
    picture_url: str
    created_at: datetime
    last_login_at: Optional[datetime]


class UsersRepo:
    """Repositorio sync sobre la tabla `users`. Usa psycopg v3."""

    def __init__(self, connection_string: str) -> None:
        self._dsn = connection_string

    # ------------------------------------------------------------------
    # Helpers de conexión / RLS
    # ------------------------------------------------------------------
    def _connect(self):
        return psycopg.connect(self._dsn, row_factory=dict_row)

    def _set_rls_user(self, cur, user_id: str | uuid.UUID) -> None:
        """Setea la GUC `app.current_user_id` para la transacción actual."""
        cur.execute(
            "SELECT set_config('app.current_user_id', %s, true)",
            (str(user_id),),
        )

    def _row_to_user(self, row: dict) -> UserRow:
        return UserRow(
            id=str(row["id"]),
            email=str(row["email"]),
            provider=row["provider"],
            provider_subject=row["provider_subject"],
            display_name=row["display_name"] or "",
            picture_url=row["picture_url"] or "",
            created_at=row["created_at"],
            last_login_at=row["last_login_at"],
        )

    # ------------------------------------------------------------------
    # Lectura — RLS-respecting (la GUC limita resultados al user_id solicitado)
    # ------------------------------------------------------------------
    def find_by_id(self, user_id: str | uuid.UUID) -> Optional[UserRow]:
        """Retorna `UserRow` si existe y coincide con el GUC. Else None."""
        with self._connect() as conn:
            with conn.cursor() as cur:
                self._set_rls_user(cur, user_id)
                cur.execute(
                    "SELECT id, email, provider, provider_subject, "
                    "display_name, picture_url, created_at, last_login_at "
                    "FROM users WHERE id = %s LIMIT 1",
                    (str(user_id),),
                )
                row = cur.fetchone()
                conn.commit()
        return self._row_to_user(row) if row else None

    # ------------------------------------------------------------------
    # Lectura/escritura BYPASSRLS — requeridas en login flow (Capa 4)
    # ------------------------------------------------------------------
    def find_by_provider_subject(
        self, provider: str, provider_subject: str
    ) -> Optional[UserRow]:
        """Lookup en login flow (NO sabemos el user_id aún)."""
        with self._connect() as conn, conn.cursor() as cur:
            cur.execute(
                "SELECT id, email, provider, provider_subject, "
                "display_name, picture_url, created_at, last_login_at "
                "FROM users WHERE provider = %s AND provider_subject = %s LIMIT 1",
                (provider, provider_subject),
            )
            row = cur.fetchone()
        return self._row_to_user(row) if row else None

    def upsert_on_login(
        self,
        *,
        provider: str,
        provider_subject: str,
        email: str,
        display_name: str = "",
        picture_url: str = "",
    ) -> UserRow:
        """Crea o actualiza el user en login. Retorna la fila resultante."""
        if provider not in {"google", "microsoft"}:
            raise ValueError(f"provider inválido: {provider!r}")

        with self._connect() as conn, conn.cursor() as cur:
            cur.execute(
                """
                INSERT INTO users (
                    email, provider, provider_subject,
                    display_name, picture_url, last_login_at
                )
                VALUES (%s, %s, %s, %s, %s, %s)
                ON CONFLICT (provider, provider_subject) DO UPDATE SET
                    email         = EXCLUDED.email,
                    display_name  = EXCLUDED.display_name,
                    picture_url   = EXCLUDED.picture_url,
                    last_login_at = EXCLUDED.last_login_at
                RETURNING id, email, provider, provider_subject,
                          display_name, picture_url, created_at, last_login_at
                """,
                (
                    email,
                    provider,
                    provider_subject,
                    display_name or None,
                    picture_url or None,
                    datetime.now(tz=timezone.utc),
                ),
            )
            row = cur.fetchone()
            conn.commit()
        if row is None:
            # T2.16 (RD11-4): D6 taxonomy — upsert con RETURNING que no retorna fila
            # viola invariante de datos (la INSERT/UPDATE debería haber producido row).
            # Antes era `RuntimeError` genérico → reclasificado como ProgrammerError (500).
            # Ahora `DataCorruptionError` → HTTP 409 con error_code estable.
            # Message NO incluye provider/email/provider_subject (anti PII leak).
            raise DataCorruptionError(
                "users_repo upsert_on_login returned no row",
                error_code="data.users_upsert_returned_no_row",
            )
        return self._row_to_user(row)
