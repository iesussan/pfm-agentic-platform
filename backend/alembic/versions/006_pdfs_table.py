"""pdfs table — feature gestion-pdfs@v0.1.0.

Tabla para metadata de PDFs subidos por usuarios. Storage físico vive en
Blob privado bajo `pdfs/{user_id}/{sha256}.pdf`. Dedup intra-tenant vía
UNIQUE `(user_id, sha256)` — mismo PDF en dos cuentas distintas resulta en
dos filas separadas, pero el mismo user subiendo el mismo PDF es idempotente
(retorna referencia existente).

Status enum:
- `uploaded`  : recién subido, sin analizar.
- `analyzing` : feature `analisis-pdf-bcp-visa` está procesando.
- `analyzed`  : análisis completado, resultados en otra tabla.
- `failed`    : análisis falló (banco distinto, parsing error, etc.).
- `deleted`   : soft-delete; blob persiste hasta Azure lifecycle.

RLS policy `pdfs_owner` filtra por `app.current_user_id` GUC (ADR-001).
La GUC es seteada por el resolver de auth-oauth + repository helpers.

Revision ID: 006
Revises: 005
Create Date: 2026-05-10
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op


revision: str = "006"
down_revision: Union[str, None] = "005"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "pdfs",
        sa.Column(
            "id",
            sa.dialects.postgresql.UUID(as_uuid=True),
            primary_key=True,
            server_default=sa.text("gen_random_uuid()"),
        ),
        sa.Column(
            "user_id",
            sa.dialects.postgresql.UUID(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("bank", sa.Text(), nullable=False, server_default="BCP"),
        sa.Column("card_type", sa.Text(), nullable=False, server_default="Visa"),
        sa.Column("card_last4", sa.Text(), nullable=True),
        sa.Column("period_start", sa.Date(), nullable=True),
        sa.Column("period_end", sa.Date(), nullable=True),
        sa.Column("blob_path", sa.Text(), nullable=False),
        sa.Column("sha256", sa.Text(), nullable=False),
        sa.Column("size_bytes", sa.BigInteger(), nullable=False),
        sa.Column("original_name", sa.Text(), nullable=False),
        sa.Column(
            "status",
            sa.Text(),
            nullable=False,
            server_default="uploaded",
        ),
        sa.Column(
            "uploaded_at",
            sa.dialects.postgresql.TIMESTAMP(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.Column(
            "analyzed_at",
            sa.dialects.postgresql.TIMESTAMP(timezone=True),
            nullable=True,
        ),
        sa.Column(
            "deleted_at",
            sa.dialects.postgresql.TIMESTAMP(timezone=True),
            nullable=True,
        ),
        sa.UniqueConstraint("user_id", "sha256", name="pdfs_user_sha_key"),
        sa.CheckConstraint(
            "status IN ('uploaded', 'analyzing', 'analyzed', 'failed', 'deleted')",
            name="pdfs_status_chk",
        ),
    )

    # Index para listados rápidos por user (excluye deleted)
    op.execute(
        """
        CREATE INDEX pdfs_user_status_idx
          ON pdfs (user_id, uploaded_at DESC)
          WHERE status != 'deleted'
        """
    )

    # ── Row-Level Security ────────────────────────────────────────────────
    op.execute("ALTER TABLE pdfs ENABLE ROW LEVEL SECURITY")
    op.execute(
        """
        CREATE POLICY pdfs_owner ON pdfs
          FOR ALL
          USING (user_id = current_setting('app.current_user_id', true)::uuid)
          WITH CHECK (user_id = current_setting('app.current_user_id', true)::uuid)
        """
    )


def downgrade() -> None:
    op.execute("DROP POLICY IF EXISTS pdfs_owner ON pdfs")
    op.execute("ALTER TABLE pdfs DISABLE ROW LEVEL SECURITY")
    op.execute("DROP INDEX IF EXISTS pdfs_user_status_idx")
    op.drop_table("pdfs")
