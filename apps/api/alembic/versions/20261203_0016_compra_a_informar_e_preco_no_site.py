"""valor de compra a informar e preço no site por veículo

- `veiculos.valor_compra` passa a aceitar vazio: o veículo entra no estoque antes de a loja
  saber o valor (carga inicial). Sem ele o veículo não vai "à venda" nem é vendido.
- `veiculos.mostrar_preco`: o site mostra o preço deste veículo (padrão: não mostra).

Revision ID: 0016
Revises: 0015
Create Date: 2026-12-03 16:00:00
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0016"
down_revision: str | None = "0015"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.alter_column("veiculos", "valor_compra", existing_type=sa.Numeric(12, 2), nullable=True)
    op.add_column(
        "veiculos",
        sa.Column("mostrar_preco", sa.Boolean(), server_default=sa.text("false"), nullable=False),
    )


def downgrade() -> None:
    op.drop_column("veiculos", "mostrar_preco")
    # volta a ser obrigatório: só funciona se nenhum veículo estiver sem valor de compra
    op.alter_column("veiculos", "valor_compra", existing_type=sa.Numeric(12, 2), nullable=False)
