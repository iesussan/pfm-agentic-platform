"""Initial schema: tabla `checkpoints` (activa Fase 1 — framework-base).

Revision ID: 001
Revises: None
Create Date: 2026-05-10
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "001"
down_revision: Union[str, None] = None
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # Extensiones requeridas (idempotente)
    op.execute("CREATE EXTENSION IF NOT EXISTS pgcrypto")
    op.execute("CREATE EXTENSION IF NOT EXISTS citext")
    op.execute("CREATE EXTENSION IF NOT EXISTS pg_trgm")

    # Tabla checkpoints — bridge para WorkflowCheckpoint de MAF
    op.create_table(
        "checkpoints",
        sa.Column("checkpoint_id", sa.String(255), primary_key=True),
        sa.Column("workflow_name", sa.String(255), nullable=False, index=True),
        sa.Column("graph_signature_hash", sa.String(255), nullable=False, server_default=""),
        sa.Column("previous_checkpoint_id", sa.String(255), nullable=True),
        sa.Column("timestamp", sa.String(64), nullable=False, server_default=""),
        sa.Column("iteration_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("version", sa.String(32), nullable=False, server_default="1.0"),
        sa.Column(
            "data",
            sa.dialects.postgresql.JSONB(),
            nullable=False,
            server_default=sa.text("'{}'::jsonb"),
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
    )

    op.create_index(
        "checkpoints_workflow_timestamp_idx",
        "checkpoints",
        ["workflow_name", "timestamp"],
    )


def downgrade() -> None:
    op.drop_index("checkpoints_workflow_timestamp_idx", table_name="checkpoints")
    op.drop_table("checkpoints")
