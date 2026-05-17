"""Phase 2 tables: sessions, messages, preferences (schema-ready, providers DESACTIVADOS).

Las tablas se crean para que las migraciones queden completas y futuras
features (chat-financiero) puedan activar los providers cambiando solo
`storage.enabled_providers` en config.toml — sin migrations adicionales.

Revision ID: 002
Revises: 001
Create Date: 2026-05-10
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "002"
down_revision: Union[str, None] = "001"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # ── sessions ──────────────────────────────────────────────────────────
    op.create_table(
        "sessions",
        sa.Column("session_id", sa.String(255), primary_key=True),
        sa.Column("agent_id", sa.String(255), nullable=False),
        sa.Column("session_title", sa.String(500), nullable=False, server_default=""),
        sa.Column("user_id", sa.dialects.postgresql.UUID(), nullable=False, index=True),
        sa.Column("serialized_state", sa.Text(), nullable=False, server_default=""),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
    )

    # ── messages ──────────────────────────────────────────────────────────
    op.create_table(
        "messages",
        sa.Column("message_id", sa.String(255), primary_key=True),
        sa.Column("session_id", sa.String(255), nullable=False, index=True),
        sa.Column("role", sa.String(50), nullable=False),
        sa.Column("content", sa.Text(), nullable=False, server_default=""),
        sa.Column("metadata_", sa.Text(), nullable=True),
        sa.Column(
            "raw_response",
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

    # ── preferences ───────────────────────────────────────────────────────
    op.create_table(
        "preferences",
        sa.Column("preference_id", sa.String(255), primary_key=True),
        sa.Column("user_id", sa.dialects.postgresql.UUID(), nullable=False, index=True),
        sa.Column("preference", sa.Text(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
    )


def downgrade() -> None:
    op.drop_table("preferences")
    op.drop_table("messages")
    op.drop_table("sessions")
