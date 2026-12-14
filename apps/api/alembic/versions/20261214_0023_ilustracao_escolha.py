"""Escolha da ilustração do veículo sem foto

"automatica" (o desenho enviado ou a silhueta pelo modelo), uma silhueta da lista ou "nenhuma".

Revision ID: 0023
Revises: 0022
Create Date: 2026-12-14 12:00:00
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0023"
down_revision: str | None = "0022"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "veiculos",
        sa.Column("ilustracao_escolha", sa.String(20), nullable=False, server_default="automatica"),
    )


def downgrade() -> None:
    op.drop_column("veiculos", "ilustracao_escolha")
