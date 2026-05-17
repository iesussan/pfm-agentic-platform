"""users.provider CHECK constraint extendido para incluir 'test' — feature auth-oauth@v0.1.2.

Razón: el feature `qa-e2e@v0.1.0` introduce un test resolver pluggable
(ADR-003) que necesita crear filas de usuario con `provider='test'`. El
CHECK original (migration 003) solo permitía 'google' o 'microsoft' por
correctitud del Modelo A productivo. Esta migration EXTIENDE el set para
admitir 'test' como provider reservado para infraestructura de QA.

Mitigaciones documentadas en spec auth-oauth@0.1.2 §3.6:
- Test resolver disabled by default (config TOML apunta a oauth_resolver real).
- Test resolver gated por environment + L1-L4 defense-in-depth de ADR-003.
- `provider='test'` documentado como interno/reservado.
- Métricas de usuarios reales deben filtrar `WHERE provider IN ('google', 'microsoft')`.
- Endpoint test-only cleanup (gated runtime) elimina test-owned data.

Cambio de seguridad: NINGUNO. El CHECK no participa de decisiones de auth.
Solo restringe la forma de los datos. Las defensas reales viven en el resolver.

Revision ID: 008
Revises: 007
Create Date: 2026-05-10
"""

from typing import Sequence, Union

from alembic import op


revision: str = "008"
down_revision: Union[str, None] = "007"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # Postgres no permite ALTER CHECK directamente — DROP + ADD.
    op.execute("ALTER TABLE users DROP CONSTRAINT IF EXISTS users_provider_chk")
    op.execute(
        """
        ALTER TABLE users
          ADD CONSTRAINT users_provider_chk
          CHECK (provider IN ('google', 'microsoft', 'test'))
        """
    )


def downgrade() -> None:
    # Downgrade: solo si NO hay filas con provider='test' (fallaría el CHECK nuevo).
    op.execute("DELETE FROM users WHERE provider = 'test'")
    op.execute("ALTER TABLE users DROP CONSTRAINT IF EXISTS users_provider_chk")
    op.execute(
        """
        ALTER TABLE users
          ADD CONSTRAINT users_provider_chk
          CHECK (provider IN ('google', 'microsoft'))
        """
    )
