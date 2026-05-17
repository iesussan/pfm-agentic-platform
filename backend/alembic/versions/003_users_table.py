"""Users table + RLS — feature auth-oauth@v0.1.0.

Tabla `users` con UUID PK, email CITEXT case-insensitive y enforced provider+subject
únicos. Row-Level Security habilitada para que el código de negocio NUNCA pueda
leer/escribir users de otros tenants aunque olvide filtrar por `id`.

La policy `user_self_access` filtra por la GUC `miluca.current_user_id` que el
backend setea via `SET LOCAL miluca.current_user_id = '<uuid>'` al inicio de cada
transacción autenticada (lo hace `framework.auth.oauth_resolver:resolve_oauth_user`).

Si la GUC no está seteada, `current_setting(..., true)` devuelve NULL → la policy
no matchea ninguna fila → fail-closed. Una sesión sin contexto NO leakea datos.

Revision ID: 003
Revises: 002
Create Date: 2026-05-10
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "003"
down_revision: Union[str, None] = "002"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # ── Extensiones (citext para email case-insensitive, pgcrypto para gen_random_uuid) ──
    # Ya creadas por migration 001, idempotente por seguridad.
    op.execute("CREATE EXTENSION IF NOT EXISTS pgcrypto")
    op.execute("CREATE EXTENSION IF NOT EXISTS citext")

    # ── Tabla users ────────────────────────────────────────────────────────
    op.create_table(
        "users",
        sa.Column(
            "id",
            sa.dialects.postgresql.UUID(as_uuid=True),
            primary_key=True,
            server_default=sa.text("gen_random_uuid()"),
        ),
        sa.Column("email", sa.dialects.postgresql.CITEXT(), nullable=False),
        sa.Column("provider", sa.Text(), nullable=False),
        sa.Column("provider_subject", sa.Text(), nullable=False),
        sa.Column("display_name", sa.Text(), nullable=True),
        sa.Column("picture_url", sa.Text(), nullable=True),
        sa.Column(
            "created_at",
            sa.dialects.postgresql.TIMESTAMP(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.Column(
            "last_login_at",
            sa.dialects.postgresql.TIMESTAMP(timezone=True),
            nullable=True,
        ),
        sa.UniqueConstraint("email", name="users_email_key"),
        sa.UniqueConstraint(
            "provider", "provider_subject", name="users_provider_subject_key"
        ),
        sa.CheckConstraint(
            "provider IN ('google', 'microsoft')",
            name="users_provider_chk",
        ),
    )

    # Índices auxiliares para lookups frecuentes
    op.create_index(
        "users_provider_subject_idx",
        "users",
        ["provider", "provider_subject"],
    )

    # ── Row-Level Security ────────────────────────────────────────────────
    # Policy fail-closed: cuando GUC no está seteada, NULL = id retorna false
    # y la policy no expone NINGUNA fila.
    op.execute("ALTER TABLE users ENABLE ROW LEVEL SECURITY")
    op.execute(
        """
        CREATE POLICY user_self_access ON users
          FOR ALL
          USING (id = current_setting('miluca.current_user_id', true)::uuid)
          WITH CHECK (id = current_setting('miluca.current_user_id', true)::uuid)
        """
    )


def downgrade() -> None:
    op.execute("DROP POLICY IF EXISTS user_self_access ON users")
    op.execute("ALTER TABLE users DISABLE ROW LEVEL SECURITY")
    op.drop_index("users_provider_subject_idx", table_name="users")
    op.drop_table("users")
