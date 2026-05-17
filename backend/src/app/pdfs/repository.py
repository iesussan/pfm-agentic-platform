"""pdfs_repo — acceso a tabla `pdfs` con awareness de Row-Level Security.

Patrón idéntico a `framework/auth/users_repo.py`:
- psycopg v3 sync envuelto desde el caller en `asyncio.to_thread`.
- Cada operación abre una conexión nueva (no pool en v0.1.0; aceptable
  para el throughput del MVP).
- `_set_rls_user` setea la GUC `app.current_user_id` (ADR-001) antes de
  cualquier query SELECT/UPDATE/DELETE para activar la policy `pdfs_owner`.
- `find_by_user_sha` y `insert` no necesitan la GUC para v0.1.0 (owner-bypass)
  pero se setean igual por consistencia; en v0.2.0 con role no-owner, son
  obligatorias.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import date, datetime, timezone
from typing import Optional

import psycopg
from psycopg.rows import dict_row


@dataclass(frozen=True)
class PdfRow:
    """Fila de la tabla `pdfs` deserializada."""

    id: str
    user_id: str
    bank: str
    card_type: str
    card_last4: Optional[str]
    period_start: Optional[date]
    period_end: Optional[date]
    payment_due_date: Optional[date]
    blob_path: str
    sha256: str
    size_bytes: int
    original_name: str
    status: str
    uploaded_at: datetime
    analyzed_at: Optional[datetime]
    deleted_at: Optional[datetime]


_SELECT_COLUMNS = (
    "id, user_id, bank, card_type, card_last4, period_start, period_end, "
    "payment_due_date, blob_path, sha256, size_bytes, original_name, status, "
    "uploaded_at, analyzed_at, deleted_at"
)


class PdfsRepo:
    """Repositorio sync sobre la tabla `pdfs`. Usa psycopg v3."""

    def __init__(self, connection_string: str) -> None:
        self._dsn = connection_string

    # ------------------------------------------------------------------
    # Helpers
    # ------------------------------------------------------------------
    def _connect(self):
        return psycopg.connect(self._dsn, row_factory=dict_row)

    def _set_rls_user(self, cur, user_id: str | uuid.UUID) -> None:
        """Setea la GUC `app.current_user_id` (ADR-001)."""
        cur.execute(
            "SELECT set_config('app.current_user_id', %s, true)",
            (str(user_id),),
        )

    def _row_to_pdf(self, row: dict) -> PdfRow:
        return PdfRow(
            id=str(row["id"]),
            user_id=str(row["user_id"]),
            bank=row["bank"],
            card_type=row["card_type"],
            card_last4=row["card_last4"],
            period_start=row["period_start"],
            period_end=row["period_end"],
            payment_due_date=row["payment_due_date"],
            blob_path=row["blob_path"],
            sha256=row["sha256"],
            size_bytes=row["size_bytes"],
            original_name=row["original_name"],
            status=row["status"],
            uploaded_at=row["uploaded_at"],
            analyzed_at=row["analyzed_at"],
            deleted_at=row["deleted_at"],
        )

    # ------------------------------------------------------------------
    # Queries RLS-aware
    # ------------------------------------------------------------------
    def find_all_by_user(
        self,
        user_id: str | uuid.UUID,
        limit: int = 50,
        offset: int = 0,
    ) -> list[PdfRow]:
        """Lista PDFs no-deleted del usuario, ordenados por uploaded_at DESC."""
        with self._connect() as conn, conn.cursor() as cur:
            self._set_rls_user(cur, user_id)
            cur.execute(
                f"SELECT {_SELECT_COLUMNS} FROM pdfs "
                "WHERE user_id = %s AND status != 'deleted' "
                "ORDER BY uploaded_at DESC "
                "LIMIT %s OFFSET %s",
                (str(user_id), limit, offset),
            )
            rows = cur.fetchall()
            conn.commit()
        return [self._row_to_pdf(r) for r in rows]

    def count_by_user(self, user_id: str | uuid.UUID) -> int:
        """Cuenta total de PDFs no-deleted del usuario."""
        with self._connect() as conn, conn.cursor() as cur:
            self._set_rls_user(cur, user_id)
            cur.execute(
                "SELECT count(*) AS n FROM pdfs "
                "WHERE user_id = %s AND status != 'deleted'",
                (str(user_id),),
            )
            row = cur.fetchone()
            conn.commit()
        return int(row["n"]) if row else 0

    def find_by_id(
        self, pdf_id: str | uuid.UUID, user_id: str | uuid.UUID
    ) -> Optional[PdfRow]:
        """Retorna PDF del usuario o None. NO retorna deleted."""
        with self._connect() as conn, conn.cursor() as cur:
            self._set_rls_user(cur, user_id)
            cur.execute(
                f"SELECT {_SELECT_COLUMNS} FROM pdfs "
                "WHERE id = %s AND user_id = %s AND status != 'deleted' LIMIT 1",
                (str(pdf_id), str(user_id)),
            )
            row = cur.fetchone()
            conn.commit()
        return self._row_to_pdf(row) if row else None

    def find_by_user_sha(
        self, user_id: str | uuid.UUID, sha256: str
    ) -> Optional[PdfRow]:
        """Lookup para dedup. Incluye deleted (para re-activar)."""
        with self._connect() as conn, conn.cursor() as cur:
            self._set_rls_user(cur, user_id)
            cur.execute(
                f"SELECT {_SELECT_COLUMNS} FROM pdfs "
                "WHERE user_id = %s AND sha256 = %s LIMIT 1",
                (str(user_id), sha256),
            )
            row = cur.fetchone()
            conn.commit()
        return self._row_to_pdf(row) if row else None

    def insert(
        self,
        *,
        user_id: str | uuid.UUID,
        bank: str,
        card_type: str,
        card_last4: Optional[str],
        period_start: Optional[date],
        period_end: Optional[date],
        payment_due_date: Optional[date],
        blob_path: str,
        sha256: str,
        size_bytes: int,
        original_name: str,
    ) -> PdfRow:
        """Inserta nueva fila. Asume dedup ya validado.

        Si race condition crea conflicto con `(user_id, sha256)` UNIQUE,
        `ON CONFLICT DO NOTHING` evita error y devolvemos la fila existente.
        """
        with self._connect() as conn, conn.cursor() as cur:
            self._set_rls_user(cur, user_id)
            cur.execute(
                f"""
                INSERT INTO pdfs (
                    user_id, bank, card_type, card_last4,
                    period_start, period_end, payment_due_date,
                    blob_path, sha256, size_bytes, original_name
                )
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
                ON CONFLICT (user_id, sha256) DO NOTHING
                RETURNING {_SELECT_COLUMNS}
                """,
                (
                    str(user_id), bank, card_type, card_last4,
                    period_start, period_end, payment_due_date,
                    blob_path, sha256, size_bytes, original_name,
                ),
            )
            row = cur.fetchone()

            if row is None:
                # Race: otra transacción insertó la fila — buscarla
                cur.execute(
                    f"SELECT {_SELECT_COLUMNS} FROM pdfs "
                    "WHERE user_id = %s AND sha256 = %s LIMIT 1",
                    (str(user_id), sha256),
                )
                row = cur.fetchone()

            conn.commit()

        if row is None:
            raise RuntimeError("pdfs.insert no retornó fila tras INSERT + lookup race")
        return self._row_to_pdf(row)

    def reactivate(
        self, pdf_id: str | uuid.UUID, user_id: str | uuid.UUID
    ) -> Optional[PdfRow]:
        """Reactiva un PDF soft-deleted (status='deleted' → 'uploaded')."""
        with self._connect() as conn, conn.cursor() as cur:
            self._set_rls_user(cur, user_id)
            cur.execute(
                f"""
                UPDATE pdfs
                SET status = 'uploaded',
                    deleted_at = NULL,
                    uploaded_at = %s
                WHERE id = %s AND user_id = %s AND status = 'deleted'
                RETURNING {_SELECT_COLUMNS}
                """,
                (datetime.now(tz=timezone.utc), str(pdf_id), str(user_id)),
            )
            row = cur.fetchone()
            conn.commit()
        return self._row_to_pdf(row) if row else None

    def soft_delete(
        self, pdf_id: str | uuid.UUID, user_id: str | uuid.UUID
    ) -> bool:
        """Marca PDF como deleted. Retorna True si afectó fila, False si not found."""
        with self._connect() as conn, conn.cursor() as cur:
            self._set_rls_user(cur, user_id)
            cur.execute(
                """
                UPDATE pdfs
                SET status = 'deleted',
                    deleted_at = %s
                WHERE id = %s AND user_id = %s AND status != 'deleted'
                """,
                (datetime.now(tz=timezone.utc), str(pdf_id), str(user_id)),
            )
            affected = cur.rowcount
            conn.commit()
        return affected > 0

    def hard_delete_all_by_user(
        self, user_id: str | uuid.UUID
    ) -> list[str]:
        """Borra HARD todas las filas pdfs del user_id. Solo para test cleanup.

        D4 + qa-e2e@0.1.0 T1.6 — usado por el endpoint `_test/cleanup` gated
        runtime; NO expuesto vía API productiva.

        Retorna la lista de `blob_path` borrados, para que el caller pueda
        limpiar los blobs en Azure / Azurite.

        Setea la GUC `app.current_user_id` antes del DELETE para respetar RLS.
        """
        with self._connect() as conn, conn.cursor() as cur:
            self._set_rls_user(cur, user_id)
            cur.execute(
                "DELETE FROM pdfs WHERE user_id = %s RETURNING blob_path",
                (str(user_id),),
            )
            rows = cur.fetchall()
            conn.commit()
        return [r["blob_path"] for r in rows]
