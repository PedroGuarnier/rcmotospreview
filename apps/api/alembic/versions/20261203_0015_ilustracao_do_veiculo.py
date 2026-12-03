"""ilustração do veículo

- `veiculos.ilustracao`: desenho do veículo (PNG com fundo transparente, caminho relativo a
  UPLOADS_DIR). Aparece no site e nas telas enquanto o veículo não tem foto.

Revision ID: 0015
Revises: 0014
Create Date: 2026-12-03 10:00:00
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0015"
down_revision: str | None = "0014"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("veiculos", sa.Column("ilustracao", sa.String(length=255), nullable=True))


def downgrade() -> None:
    op.drop_column("veiculos", "ilustracao")
