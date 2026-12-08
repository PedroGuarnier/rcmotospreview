"""Vendas importadas do Asaas só para a conta de TI até liberar

A chave por usuário do histórico do Asaas volta a valer (a 0020 publicada antes a apagava: aqui
ela volta, se tiver saído). E a configuração ganha a liberação das vendas importadas para a
equipe (quando e quem).

Revision ID: 0021
Revises: 0020
Create Date: 2026-12-08 18:00:00
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0021"
down_revision: str | None = "0020"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.execute(
        "ALTER TABLE usuarios ADD COLUMN IF NOT EXISTS acesso_historico_asaas "
        "BOOLEAN NOT NULL DEFAULT false"
    )
    op.add_column(
        "configuracao",
        sa.Column("asaas_importadas_liberadas_em", sa.DateTime(timezone=True), nullable=True),
    )
    op.add_column(
        "configuracao",
        sa.Column("asaas_importadas_liberadas_por_id", sa.Integer(), nullable=True),
    )
    op.create_foreign_key(
        "configuracao_asaas_importadas_liberadas_por_id_fkey",
        "configuracao",
        "usuarios",
        ["asaas_importadas_liberadas_por_id"],
        ["id"],
        ondelete="SET NULL",
    )


def downgrade() -> None:
    op.drop_constraint(
        "configuracao_asaas_importadas_liberadas_por_id_fkey", "configuracao", type_="foreignkey"
    )
    op.drop_column("configuracao", "asaas_importadas_liberadas_por_id")
    op.drop_column("configuracao", "asaas_importadas_liberadas_em")
    # a chave do histórico do Asaas fica (era da 0019)
