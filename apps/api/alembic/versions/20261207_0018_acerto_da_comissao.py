"""Acerto da comissão paga de venda cancelada

Comissão já paga continua paga quando a venda é cancelada (o dinheiro saiu). Fica em aviso em
Comissões até alguém registrar o acerto: devolvida pelo vendedor, descontada da próxima ou
mantida (a loja decidiu não cobrar).

Revision ID: 0018
Revises: 0017
Create Date: 2026-12-07 18:00:00
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0018"
down_revision: str | None = "0017"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("comissoes", sa.Column("acerto_em", sa.DateTime(timezone=True), nullable=True))
    op.add_column("comissoes", sa.Column("acerto_forma", sa.String(length=20), nullable=True))
    op.add_column("comissoes", sa.Column("acerto_obs", sa.String(length=300), nullable=True))
    op.add_column("comissoes", sa.Column("acerto_por_id", sa.Integer(), nullable=True))
    op.create_foreign_key(
        "comissoes_acerto_por_id_fkey", "comissoes", "usuarios", ["acerto_por_id"], ["id"]
    )


def downgrade() -> None:
    op.drop_constraint("comissoes_acerto_por_id_fkey", "comissoes", type_="foreignkey")
    op.drop_column("comissoes", "acerto_por_id")
    op.drop_column("comissoes", "acerto_obs")
    op.drop_column("comissoes", "acerto_forma")
    op.drop_column("comissoes", "acerto_em")
