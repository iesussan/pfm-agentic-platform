"""monthly_analyses table — feature analisis-pdf-bcp-visa@v0.1.0.

Persiste el resultado y el estado del workflow async de análisis para cada PDF
subido. Vertical slim v0.1.0: 1 row por (user_id, pdf_id) con `UNIQUE (pdf_id)`
para idempotencia (RLS asegura aislamiento por user).

Columnas:
- `status`: enum del workflow global (pending → running → completed | failed).
- `payload`: JSONB con `MonthlyAnalysis` serializado (header + transactions +
  summary). Solo poblado cuando status = completed.
- `steps`: JSONB con **checkpoints livianos por nodo** (D2 retry inteligente).
  Forma: `{ "extractor": {...}, "categorizer": {...} }` donde cada nodo tiene
  status, started_at, completed_at, model_version, prompt_version, input_hash,
  output|error. Permite reusar steps completados en retries cuando model_version,
  prompt_version e input_hash siguen siendo compatibles.
- `model_versions` / `prompt_versions`: snapshots del último run (denormalizado
  desde `steps` para queries rápidas).
- `error_message` / `error_at`: poblados cuando status = failed.

RLS policy `monthly_analyses_owner` (ADR-001).

Revision ID: 009
Revises: 008
Create Date: 2026-05-11
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op


revision: str = "009"
down_revision: Union[str, None] = "008"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "monthly_analyses",
        sa.Column(
            "id",
            sa.dialects.postgresql.UUID(as_uuid=True),
            primary_key=True,
            server_default=sa.text("gen_random_uuid()"),
        ),
        sa.Column(
            "pdf_id",
            sa.dialects.postgresql.UUID(as_uuid=True),
            sa.ForeignKey("pdfs.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "user_id",
            sa.dialects.postgresql.UUID(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("workflow_run_id", sa.Text(), nullable=False),
        sa.Column(
            "status",
            sa.Text(),
            nullable=False,
            server_default="pending",
        ),
        sa.Column(
            "payload",
            sa.dialects.postgresql.JSONB(),
            nullable=True,
        ),
        sa.Column(
            "steps",
            sa.dialects.postgresql.JSONB(),
            nullable=False,
            server_default=sa.text("'{}'::jsonb"),
        ),
        sa.Column(
            "model_versions",
            sa.dialects.postgresql.JSONB(),
            nullable=True,
        ),
        sa.Column(
            "prompt_versions",
            sa.dialects.postgresql.JSONB(),
            nullable=True,
        ),
        sa.Column("error_message", sa.Text(), nullable=True),
        sa.Column(
            "error_at",
            sa.dialects.postgresql.TIMESTAMP(timezone=True),
            nullable=True,
        ),
        sa.Column(
            "started_at",
            sa.dialects.postgresql.TIMESTAMP(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.Column(
            "completed_at",
            sa.dialects.postgresql.TIMESTAMP(timezone=True),
            nullable=True,
        ),
        sa.UniqueConstraint("pdf_id", name="monthly_analyses_pdf_unique"),
        sa.CheckConstraint(
            "status IN ('pending', 'running', 'completed', 'failed')",
            name="monthly_analyses_status_chk",
        ),
    )

    op.execute(
        """
        CREATE INDEX monthly_analyses_user_idx
          ON monthly_analyses (user_id, started_at DESC)
        """
    )

    # ── Row-Level Security ────────────────────────────────────────────────
    op.execute("ALTER TABLE monthly_analyses ENABLE ROW LEVEL SECURITY")
    op.execute(
        """
        CREATE POLICY monthly_analyses_owner ON monthly_analyses
          FOR ALL
          USING (user_id = current_setting('app.current_user_id', true)::uuid)
          WITH CHECK (user_id = current_setting('app.current_user_id', true)::uuid)
        """
    )


def downgrade() -> None:
    op.execute("DROP POLICY IF EXISTS monthly_analyses_owner ON monthly_analyses")
    op.execute("ALTER TABLE monthly_analyses DISABLE ROW LEVEL SECURITY")
    op.execute("DROP INDEX IF EXISTS monthly_analyses_user_idx")
    op.drop_table("monthly_analyses")
