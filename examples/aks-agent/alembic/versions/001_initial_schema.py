"""Initial schema: sessions, messages, preferences, checkpoints.

Revision ID: 001
Revises: None
Create Date: 2026-04-22
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "001"
down_revision: Union[str, None] = None
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # ── sessions ──────────────────────────────────────────────────────────
    op.create_table(
        "sessions",
        sa.Column("session_id", sa.String(255), primary_key=True),
        sa.Column("agent_id", sa.String(255), nullable=False),
        sa.Column("session_title", sa.String(500), nullable=False),
        sa.Column("user_email", sa.String(255), nullable=False),
        sa.Column("serialized_state", sa.Text(), nullable=False),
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
        sa.Column("session_id", sa.String(255), nullable=False),
        sa.Column("role", sa.String(50), nullable=False),
        sa.Column("content", sa.Text(), nullable=False),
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
        sa.Column("user_email", sa.String(255), nullable=False),
        sa.Column("preference", sa.Text(), nullable=False),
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

    # ── checkpoints ───────────────────────────────────────────────────────
    op.create_table(
        "checkpoints",
        sa.Column("checkpoint_id", sa.String(255), primary_key=True),
        sa.Column("workflow_name", sa.String(255), nullable=False),
        sa.Column("graph_signature_hash", sa.String(255), nullable=False),
        sa.Column("previous_checkpoint_id", sa.String(255), nullable=True),
        sa.Column("timestamp", sa.String(50), nullable=False),
        sa.Column("iteration_count", sa.Integer(), nullable=False, server_default=sa.text("0")),
        sa.Column("version", sa.String(20), nullable=False, server_default=sa.text("'1.0'")),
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

    # ── Foreign keys (NOT VALID — validated in migration 002) ─────────────
    op.create_foreign_key(
        "fk_messages_session_id",
        "messages",
        "sessions",
        ["session_id"],
        ["session_id"],
        ondelete="CASCADE",
        postgresql_not_valid=True,
    )
    op.create_foreign_key(
        "fk_checkpoints_previous",
        "checkpoints",
        "checkpoints",
        ["previous_checkpoint_id"],
        ["checkpoint_id"],
        ondelete="SET NULL",
        postgresql_not_valid=True,
    )

    # ── Indexes (concurrent for zero-downtime on future runs) ─────────────
    with op.get_context().autocommit_block():
        op.create_index(
            "ix_sessions_user_email_created",
            "sessions",
            ["user_email", sa.text("created_at DESC")],
            postgresql_concurrently=True,
        )
        op.create_index(
            "ix_sessions_agent_id_created",
            "sessions",
            ["agent_id", sa.text("created_at DESC")],
            postgresql_concurrently=True,
        )
        op.create_index(
            "ix_messages_session_id_created",
            "messages",
            ["session_id", sa.text("created_at DESC")],
            postgresql_concurrently=True,
        )
        op.create_index(
            "ix_preferences_user_email_created",
            "preferences",
            ["user_email", sa.text("created_at DESC")],
            postgresql_concurrently=True,
        )
        op.create_index(
            "ix_checkpoints_workflow_created",
            "checkpoints",
            ["workflow_name", sa.text("created_at DESC")],
            postgresql_concurrently=True,
        )


def downgrade() -> None:
    with op.get_context().autocommit_block():
        op.drop_index("ix_checkpoints_workflow_created", "checkpoints", postgresql_concurrently=True)
        op.drop_index("ix_preferences_user_email_created", "preferences", postgresql_concurrently=True)
        op.drop_index("ix_messages_session_id_created", "messages", postgresql_concurrently=True)
        op.drop_index("ix_sessions_agent_id_created", "sessions", postgresql_concurrently=True)
        op.drop_index("ix_sessions_user_email_created", "sessions", postgresql_concurrently=True)

    op.drop_constraint("fk_checkpoints_previous", "checkpoints", type_="foreignkey")
    op.drop_constraint("fk_messages_session_id", "messages", type_="foreignkey")

    op.drop_table("checkpoints")
    op.drop_table("preferences")
    op.drop_table("messages")
    op.drop_table("sessions")
