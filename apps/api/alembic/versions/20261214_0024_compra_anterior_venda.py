"""Compra do BNDV ligada ao carnê do Asaas (venda importada do mesmo cliente)

Revision ID: 0024
Revises: 0023
Create Date: 2026-12-14 18:00:00
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0024"
down_revision: str | None = "0023"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("compras_anteriores", sa.Column("venda_id", sa.Integer(), nullable=True))
    op.create_foreign_key(
        "fk_compras_anteriores_venda_id",
        "compras_anteriores",
        "vendas",
        ["venda_id"],
        ["id"],
        ondelete="SET NULL",
    )
    op.create_unique_constraint(
        "uq_compras_anteriores_venda_id", "compras_anteriores", ["venda_id"]
    )


def downgrade() -> None:
    op.drop_constraint("uq_compras_anteriores_venda_id", "compras_anteriores", type_="unique")
    op.drop_constraint("fk_compras_anteriores_venda_id", "compras_anteriores", type_="foreignkey")
    op.drop_column("compras_anteriores", "venda_id")
