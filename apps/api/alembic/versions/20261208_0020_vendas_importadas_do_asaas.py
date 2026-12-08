"""Vendas importadas do Asaas e histórico pelo perfil

Os carnês antigos do Asaas (de antes do sistema) viram vendas importadas: entram na cobrança,
mas não no faturamento, lucro, comissões, metas nem na linha do veículo. O histórico do Asaas
passa a ser visto pelo perfil (dono, gerente e financeiro): sai a chave por usuário.

Revision ID: 0020
Revises: 0019
Create Date: 2026-12-08 12:00:00
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0020"
down_revision: str | None = "0019"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "vendas",
        sa.Column("importada", sa.Boolean(), server_default=sa.text("false"), nullable=False),
    )
    op.add_column(
        "veiculos",
        sa.Column("importado", sa.Boolean(), server_default=sa.text("false"), nullable=False),
    )
    op.drop_column("usuarios", "acesso_historico_asaas")


def downgrade() -> None:
    op.add_column(
        "usuarios",
        sa.Column(
            "acesso_historico_asaas", sa.Boolean(), server_default=sa.text("false"), nullable=False
        ),
    )
    op.drop_column("veiculos", "importado")
    op.drop_column("vendas", "importada")
