"""BNDV: dados a mais do cliente, compras anteriores e estoque para conferir

O cliente ganha RG, data de nascimento, segundo telefone e "como conheceu a loja" (vêm do
cadastro do BNDV; a API também edita). `compras_anteriores` guarda o histórico de veículos
vendidos no BNDV (sem valores: fora de faturamento e relatórios). `bndv_estoque` guarda o que o
BNDV dava como em estoque, até alguém conferir.

Revision ID: 0022
Revises: 0021
Create Date: 2026-12-12 10:00:00
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0022"
down_revision: str | None = "0021"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("clientes", sa.Column("rg", sa.String(20), nullable=True))
    op.add_column("clientes", sa.Column("data_nascimento", sa.Date(), nullable=True))
    op.add_column("clientes", sa.Column("telefone2", sa.String(20), nullable=True))
    op.add_column("clientes", sa.Column("como_conheceu", sa.String(60), nullable=True))

    op.create_table(
        "compras_anteriores",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("origem", sa.String(20), nullable=False),
        sa.Column(
            "cliente_id",
            sa.Integer(),
            sa.ForeignKey("clientes.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("comprador", sa.String(160), nullable=False),
        sa.Column("placa", sa.String(7), nullable=True),
        sa.Column("veiculo", sa.String(160), nullable=False),
        sa.Column("data_entrada", sa.Date(), nullable=True),
        sa.Column("data_venda", sa.Date(), nullable=False),
        sa.Column(
            "importado_em",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.Column("importado_por_id", sa.Integer(), sa.ForeignKey("usuarios.id"), nullable=True),
        sa.UniqueConstraint("origem", "placa", "data_venda", name="uq_compras_anteriores"),
    )
    op.create_index("ix_compras_anteriores_cliente_id", "compras_anteriores", ["cliente_id"])
    op.create_index("ix_compras_anteriores_placa", "compras_anteriores", ["placa"])

    op.create_table(
        "bndv_estoque",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("placa", sa.String(7), nullable=False, unique=True),
        sa.Column("veiculo", sa.String(160), nullable=False),
        sa.Column("em_compra", sa.Boolean(), nullable=False),
        sa.Column("data_entrada", sa.Date(), nullable=True),
        sa.Column("decisao", sa.String(30), nullable=False),
        sa.Column(
            "veiculo_id",
            sa.Integer(),
            sa.ForeignKey("veiculos.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("decidido_por_id", sa.Integer(), sa.ForeignKey("usuarios.id"), nullable=True),
        sa.Column("decidido_em", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "importado_em",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
    )


def downgrade() -> None:
    op.drop_table("bndv_estoque")
    op.drop_index("ix_compras_anteriores_placa", table_name="compras_anteriores")
    op.drop_index("ix_compras_anteriores_cliente_id", table_name="compras_anteriores")
    op.drop_table("compras_anteriores")
    for coluna in ("como_conheceu", "telefone2", "data_nascimento", "rg"):
        op.drop_column("clientes", coluna)
