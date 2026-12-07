"""Histórico do Asaas (espelho da conta, só leitura)

Clientes e cobranças da conta inteira do Asaas, inclusive de antes do sistema, para consulta.
Por enquanto só quem tem a chave `acesso_historico_asaas` (a conta de TI) vê.

Revision ID: 0019
Revises: 0018
Create Date: 2026-12-07 21:00:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision: str = "0019"
down_revision: str | None = "0018"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "usuarios",
        sa.Column(
            "acesso_historico_asaas", sa.Boolean(), server_default=sa.text("false"), nullable=False
        ),
    )
    op.create_table(
        "asaas_sincronizacoes",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column(
            "iniciada_em", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.Column("terminada_em", sa.DateTime(timezone=True), nullable=True),
        sa.Column("situacao", sa.String(length=12), nullable=False),
        sa.Column("por_id", sa.Integer(), sa.ForeignKey("usuarios.id"), nullable=True),
        sa.Column("clientes", sa.Integer(), nullable=True),
        sa.Column("cobrancas", sa.Integer(), nullable=True),
        sa.Column("erro", sa.String(length=500), nullable=True),
    )
    op.create_table(
        "asaas_clientes",
        sa.Column("id", sa.String(length=40), primary_key=True),
        sa.Column("nome", sa.String(length=200), nullable=True),
        sa.Column("cpf_cnpj", sa.String(length=20), nullable=True),
        sa.Column("email", sa.String(length=200), nullable=True),
        sa.Column("telefone", sa.String(length=30), nullable=True),
        sa.Column("celular", sa.String(length=30), nullable=True),
        sa.Column("cadastrado_em", sa.Date(), nullable=True),
        sa.Column("excluido", sa.Boolean(), nullable=False),
        sa.Column("dados", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("sincronizacao_id", sa.Integer(), nullable=False),
        sa.Column(
            "atualizado_em",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
    )
    op.create_index("ix_asaas_clientes_cpf_cnpj", "asaas_clientes", ["cpf_cnpj"])
    op.create_table(
        "asaas_cobrancas",
        sa.Column("id", sa.String(length=40), primary_key=True),
        sa.Column("cliente_id", sa.String(length=40), nullable=True),
        sa.Column("parcelamento_id", sa.String(length=60), nullable=True),
        sa.Column("numero_parcela", sa.Integer(), nullable=True),
        sa.Column("valor", sa.Numeric(12, 2), nullable=True),
        sa.Column("valor_liquido", sa.Numeric(12, 2), nullable=True),
        sa.Column("status", sa.String(length=40), nullable=True),
        sa.Column("forma", sa.String(length=20), nullable=True),
        sa.Column("vencimento", sa.Date(), nullable=True),
        sa.Column("pago_em", sa.Date(), nullable=True),
        sa.Column("criada_em", sa.Date(), nullable=True),
        sa.Column("descricao", sa.String(length=500), nullable=True),
        sa.Column("referencia_externa", sa.String(length=100), nullable=True),
        sa.Column("link_fatura", sa.String(length=300), nullable=True),
        sa.Column("excluida", sa.Boolean(), nullable=False),
        sa.Column("dados", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("sincronizacao_id", sa.Integer(), nullable=False),
        sa.Column(
            "atualizado_em",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
    )
    op.create_index("ix_asaas_cobrancas_cliente_id", "asaas_cobrancas", ["cliente_id"])
    op.create_index("ix_asaas_cobrancas_parcelamento_id", "asaas_cobrancas", ["parcelamento_id"])
    op.create_index("ix_asaas_cobrancas_status", "asaas_cobrancas", ["status"])
    op.create_index("ix_asaas_cobrancas_vencimento", "asaas_cobrancas", ["vencimento"])


def downgrade() -> None:
    op.drop_table("asaas_cobrancas")
    op.drop_table("asaas_clientes")
    op.drop_table("asaas_sincronizacoes")
    op.drop_column("usuarios", "acesso_historico_asaas")
