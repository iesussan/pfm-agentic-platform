"""Validate foreign keys created in 001.

Revision ID: 002
Revises: 001
Create Date: 2026-04-22
"""

from typing import Sequence, Union

from alembic import op

revision: str = "002"
down_revision: Union[str, None] = "001"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.execute("ALTER TABLE messages VALIDATE CONSTRAINT fk_messages_session_id")
    op.execute("ALTER TABLE checkpoints VALIDATE CONSTRAINT fk_checkpoints_previous")


def downgrade() -> None:
    # Validation is idempotent; nothing to undo.
    pass
