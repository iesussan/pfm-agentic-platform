"""pdfs.payment_due_date — feature gestion-pdfs (D16).

Agrega la columna `payment_due_date DATE` a la tabla `pdfs`. Es la fecha
límite máxima de pago extraída del PDF (e.g. "23/02/26" en el ejemplo BCP).

Es nullable porque la extracción es best-effort: si el regex no matchea,
el campo queda NULL y el feature `analisis-pdf-bcp-visa` lo intentará
re-extraer con más contexto.

Revision ID: 007
Revises: 006
Create Date: 2026-05-10
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op


revision: str = "007"
down_revision: Union[str, None] = "006"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column(
        "pdfs",
        sa.Column("payment_due_date", sa.Date(), nullable=True),
    )


def downgrade() -> None:
    op.drop_column("pdfs", "payment_due_date")
