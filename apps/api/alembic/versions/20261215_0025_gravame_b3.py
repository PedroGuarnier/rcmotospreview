"""Gravame pela API da B3: apontamento na pós-venda, operações e códigos TOM

Revision ID: 0025
Revises: 0024
Create Date: 2026-12-15 10:00:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision: str = "0025"
down_revision: str | None = "0024"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("pos_venda", sa.Column("gravame_b3_apontamento", sa.BigInteger(), nullable=True))
    op.add_column("pos_venda", sa.Column("gravame_b3_situacao", sa.String(60), nullable=True))
    op.add_column("pos_venda", sa.Column("gravame_b3_detalhe", sa.String(120), nullable=True))
    op.add_column(
        "pos_venda",
        sa.Column("gravame_b3_consultado_em", sa.DateTime(timezone=True), nullable=True),
    )
    op.create_table(
        "gravame_b3_operacoes",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("venda_id", sa.Integer(), sa.ForeignKey("vendas.id"), nullable=False),
        sa.Column("tipo", sa.String(20), nullable=False),
        sa.Column("sucesso", sa.Boolean(), nullable=False),
        sa.Column("codigo", sa.Integer(), nullable=True),
        sa.Column("mensagem", sa.String(500), nullable=True),
        sa.Column("apontamento", sa.BigInteger(), nullable=True),
        sa.Column("homologacao", sa.Boolean(), nullable=False),
        sa.Column("enviado", postgresql.JSONB(), nullable=True),
        sa.Column("resposta", postgresql.JSONB(), nullable=True),
        sa.Column("usuario_id", sa.Integer(), sa.ForeignKey("usuarios.id"), nullable=True),
        sa.Column(
            "criado_em", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
    )
    op.create_index("ix_gravame_b3_operacoes_venda_id", "gravame_b3_operacoes", ["venda_id"])
    op.create_table(
        "municipios_tom",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("uf", sa.String(2), nullable=False),
        sa.Column("cidade", sa.String(80), nullable=False),
        sa.Column("codigo", sa.Integer(), nullable=False),
        sa.Column(
            "atualizado_em",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.UniqueConstraint("uf", "cidade"),
    )


def downgrade() -> None:
    op.drop_table("municipios_tom")
    op.drop_index("ix_gravame_b3_operacoes_venda_id", table_name="gravame_b3_operacoes")
    op.drop_table("gravame_b3_operacoes")
    op.drop_column("pos_venda", "gravame_b3_consultado_em")
    op.drop_column("pos_venda", "gravame_b3_detalhe")
    op.drop_column("pos_venda", "gravame_b3_situacao")
    op.drop_column("pos_venda", "gravame_b3_apontamento")
