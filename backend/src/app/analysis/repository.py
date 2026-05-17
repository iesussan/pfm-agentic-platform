"""analysis_repo — acceso a tabla `monthly_analyses` con awareness de RLS.

Patrón idéntico a `app/pdfs/repository.py`:
- psycopg v3 sync envuelto desde el caller en `asyncio.to_thread`.
- Cada operación abre una conexión nueva.
- `_set_rls_user` setea la GUC `app.current_user_id` (ADR-001) antes de
  cualquier query SELECT/UPDATE/DELETE/INSERT para activar la policy
  `monthly_analyses_owner`.

D2 retry inteligente: el orquestador lee `steps` JSONB y decide qué nodos
reusar antes de re-ejecutar. Este repo expone `update_step` para mutar
checkpoints individuales sin reescribir todo el JSON.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import datetime
from typing import Any, Optional

import psycopg
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb


@dataclass(frozen=True)
class MonthlyAnalysisRow:
    """Fila de la tabla `monthly_analyses` deserializada."""

    id: str
    pdf_id: str
    user_id: str
    workflow_run_id: str
    status: str
    payload: Optional[dict[str, Any]]
    steps: dict[str, Any]
    model_versions: Optional[dict[str, str]]
    prompt_versions: Optional[dict[str, str]]
    error_message: Optional[str]
    error_at: Optional[datetime]
    started_at: datetime
    completed_at: Optional[datetime]


_SELECT_COLUMNS = (
    "id, pdf_id, user_id, workflow_run_id, status, payload, steps, "
    "model_versions, prompt_versions, error_message, error_at, "
    "started_at, completed_at"
)


class MonthlyAnalysesRepo:
    """Repositorio sync sobre la tabla `monthly_analyses`."""

    def __init__(self, connection_string: str) -> None:
        self._dsn = connection_string

    def _connect(self):
        return psycopg.connect(self._dsn, row_factory=dict_row)

    def _set_rls_user(self, cur, user_id: str | uuid.UUID) -> None:
        cur.execute(
            "SELECT set_config('app.current_user_id', %s, true)",
            (str(user_id),),
        )

    def _row_to_obj(self, row: dict) -> MonthlyAnalysisRow:
        return MonthlyAnalysisRow(
            id=str(row["id"]),
            pdf_id=str(row["pdf_id"]),
            user_id=str(row["user_id"]),
            workflow_run_id=row["workflow_run_id"],
            status=row["status"],
            payload=row["payload"],
            steps=row["steps"] or {},
            model_versions=row["model_versions"],
            prompt_versions=row["prompt_versions"],
            error_message=row["error_message"],
            error_at=row["error_at"],
            started_at=row["started_at"],
            completed_at=row["completed_at"],
        )

    # ------------------------------------------------------------------
    # Reads
    # ------------------------------------------------------------------
    def find_by_pdf(
        self, pdf_id: str | uuid.UUID, user_id: str | uuid.UUID
    ) -> Optional[MonthlyAnalysisRow]:
        with self._connect() as conn, conn.cursor() as cur:
            self._set_rls_user(cur, user_id)
            cur.execute(
                f"SELECT {_SELECT_COLUMNS} FROM monthly_analyses "
                "WHERE pdf_id = %s AND user_id = %s LIMIT 1",
                (str(pdf_id), str(user_id)),
            )
            row = cur.fetchone()
            conn.commit()
        return self._row_to_obj(row) if row else None

    # ------------------------------------------------------------------
    # Writes
    # ------------------------------------------------------------------
    def insert_pending(
        self,
        *,
        pdf_id: str | uuid.UUID,
        user_id: str | uuid.UUID,
        workflow_run_id: str,
    ) -> MonthlyAnalysisRow:
        """Crea row inicial en `pending`. Idempotente por `(pdf_id)`."""
        with self._connect() as conn, conn.cursor() as cur:
            self._set_rls_user(cur, user_id)
            cur.execute(
                f"""
                INSERT INTO monthly_analyses (pdf_id, user_id, workflow_run_id)
                VALUES (%s, %s, %s)
                ON CONFLICT (pdf_id) DO NOTHING
                RETURNING {_SELECT_COLUMNS}
                """,
                (str(pdf_id), str(user_id), workflow_run_id),
            )
            row = cur.fetchone()
            if row is None:
                cur.execute(
                    f"SELECT {_SELECT_COLUMNS} FROM monthly_analyses "
                    "WHERE pdf_id = %s AND user_id = %s LIMIT 1",
                    (str(pdf_id), str(user_id)),
                )
                row = cur.fetchone()
            conn.commit()
        if row is None:
            raise RuntimeError(
                f"insert_pending: no se pudo obtener row para pdf_id={pdf_id}"
            )
        return self._row_to_obj(row)

    def mark_running(
        self,
        *,
        analysis_id: str | uuid.UUID,
        user_id: str | uuid.UUID,
        workflow_run_id: str,
    ) -> None:
        """Reset suave para retry: status → running, started_at → now(), limpia error."""
        with self._connect() as conn, conn.cursor() as cur:
            self._set_rls_user(cur, user_id)
            cur.execute(
                """
                UPDATE monthly_analyses
                SET status = 'running',
                    workflow_run_id = %s,
                    error_message = NULL,
                    error_at = NULL,
                    completed_at = NULL,
                    started_at = NOW()
                WHERE id = %s AND user_id = %s
                """,
                (workflow_run_id, str(analysis_id), str(user_id)),
            )
            conn.commit()

    def update_step(
        self,
        *,
        analysis_id: str | uuid.UUID,
        user_id: str | uuid.UUID,
        node: str,
        step_data: dict[str, Any],
    ) -> None:
        """Actualiza un nodo individual en `steps` JSONB usando jsonb_set."""
        with self._connect() as conn, conn.cursor() as cur:
            self._set_rls_user(cur, user_id)
            cur.execute(
                """
                UPDATE monthly_analyses
                SET steps = jsonb_set(
                    COALESCE(steps, '{}'::jsonb),
                    ARRAY[%s],
                    %s::jsonb,
                    true
                )
                WHERE id = %s AND user_id = %s
                """,
                (node, Jsonb(step_data), str(analysis_id), str(user_id)),
            )
            conn.commit()

    def mark_completed(
        self,
        *,
        analysis_id: str | uuid.UUID,
        user_id: str | uuid.UUID,
        payload: dict[str, Any],
        model_versions: dict[str, str],
        prompt_versions: dict[str, str],
    ) -> None:
        with self._connect() as conn, conn.cursor() as cur:
            self._set_rls_user(cur, user_id)
            cur.execute(
                """
                UPDATE monthly_analyses
                SET status = 'completed',
                    payload = %s,
                    model_versions = %s,
                    prompt_versions = %s,
                    completed_at = NOW(),
                    error_message = NULL,
                    error_at = NULL
                WHERE id = %s AND user_id = %s
                """,
                (
                    Jsonb(payload),
                    Jsonb(model_versions),
                    Jsonb(prompt_versions),
                    str(analysis_id),
                    str(user_id),
                ),
            )
            conn.commit()

    def mark_failed(
        self,
        *,
        analysis_id: str | uuid.UUID,
        user_id: str | uuid.UUID,
        error_message: str,
    ) -> None:
        with self._connect() as conn, conn.cursor() as cur:
            self._set_rls_user(cur, user_id)
            cur.execute(
                """
                UPDATE monthly_analyses
                SET status = 'failed',
                    error_message = %s,
                    error_at = NOW(),
                    completed_at = NOW()
                WHERE id = %s AND user_id = %s
                """,
                (error_message[:2000], str(analysis_id), str(user_id)),
            )
            conn.commit()

    def hard_delete_by_user(self, user_id: str | uuid.UUID) -> int:
        """Borra TODO el contenido del usuario. Usado por `/_test/cleanup`."""
        with self._connect() as conn, conn.cursor() as cur:
            self._set_rls_user(cur, user_id)
            cur.execute(
                "DELETE FROM monthly_analyses WHERE user_id = %s",
                (str(user_id),),
            )
            n = cur.rowcount
            conn.commit()
        return n
