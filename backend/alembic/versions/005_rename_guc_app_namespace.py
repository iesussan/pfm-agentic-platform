"""Rename RLS GUC namespace: miluca.current_user_id → app.current_user_id.

ADR-001 (2026-05-10): adoptar la convención estándar Postgres RLS `app.*` con
nombre `app.current_user_id` para la GUC que activa Row-Level Security en
todas las tablas tenant-scoped. Razonamiento:

  - Convención estándar (Supabase, Neon, AWS RDS docs todos usan `app.*`).
  - Desacopla el schema del nombre del producto (miluca).
  - `current_user_id` es semántico (vs `user_id` que es ambiguo en contexto
    de queries — podría confundirse con el FK).

Esta migration:
  1. Reemplaza la policy `user_self_access` en la tabla `users` para leer
     `current_setting('app.current_user_id', true)::uuid` en lugar de
     `current_setting('miluca.current_user_id', true)::uuid`.
  2. La política sigue siendo fail-closed (NULL cuando GUC no seteada).

El código backend (`framework/auth/users_repo.py`) se actualiza en paralelo
para setear `app.current_user_id` en lugar de `miluca.current_user_id` —
ambos cambios son atómicos para el deploy local.

Revision ID: 005
Revises: 003
Create Date: 2026-05-10
"""

from typing import Sequence, Union

from alembic import op


revision: str = "005"
down_revision: Union[str, None] = "003"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # Drop policy vieja
    op.execute("DROP POLICY IF EXISTS user_self_access ON users")
    # Recrear con nuevo GUC name
    op.execute(
        """
        CREATE POLICY user_self_access ON users
          FOR ALL
          USING (id = current_setting('app.current_user_id', true)::uuid)
          WITH CHECK (id = current_setting('app.current_user_id', true)::uuid)
        """
    )


def downgrade() -> None:
    op.execute("DROP POLICY IF EXISTS user_self_access ON users")
    op.execute(
        """
        CREATE POLICY user_self_access ON users
          FOR ALL
          USING (id = current_setting('miluca.current_user_id', true)::uuid)
          WITH CHECK (id = current_setting('miluca.current_user_id', true)::uuid)
        """
    )
