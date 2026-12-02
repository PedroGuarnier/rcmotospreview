"""documentos emitidos, hora da devolução, financiamento na devolução e alteração do texto

- `documentos_emitidos`: com que modelo (e com que texto de modelo) cada documento da venda
  saiu por último, impresso ou baixado em Word. A 2ª via abre com o mesmo texto, mesmo que o
  modelo em uso mude, seja editado ou arquivado. Um por venda e tipo.
- `devolucoes_venda.hora_devolucao` (termo de devolução: período de uso com data e hora) e
  `devolucoes_venda.financiamento_situacao` (venda financiada: como fica o financiamento).
- `modelos_documento.texto_alterado_em`: última mudança do nome ou do texto (definir como
  padrão não conta). Modelos que já existem ficam sem a data (não se sabe).

Revision ID: 0014
Revises: 0013
Create Date: 2026-12-02 18:00:00
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0014"
down_revision: str | None = "0013"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "documentos_emitidos",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("venda_id", sa.Integer(), nullable=False),
        sa.Column(
            "tipo",
            sa.Enum(
                "contrato",
                "recibo",
                "garantia",
                "responsabilidade",
                "devolucao",
                "notificacao",
                name="tipomodelo",
                native_enum=False,
                length=30,
            ),
            nullable=False,
        ),
        sa.Column("modelo_id", sa.Integer(), nullable=True),
        sa.Column("modelo_nome", sa.String(length=120), nullable=False),
        sa.Column("provisorio", sa.Boolean(), nullable=False),
        sa.Column("texto", sa.Text(), nullable=False),
        sa.Column("emitido_em", sa.DateTime(timezone=True), nullable=False),
        sa.Column("emitido_por_id", sa.Integer(), nullable=True),
        sa.ForeignKeyConstraint(["venda_id"], ["vendas.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["modelo_id"], ["modelos_documento.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["emitido_por_id"], ["usuarios.id"]),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("venda_id", "tipo", name="uq_documentos_emitidos_venda"),
    )
    op.create_index("ix_documentos_emitidos_venda_id", "documentos_emitidos", ["venda_id"])
    op.add_column("devolucoes_venda", sa.Column("hora_devolucao", sa.Time(), nullable=True))
    op.add_column(
        "devolucoes_venda",
        sa.Column("financiamento_situacao", sa.String(length=300), nullable=True),
    )
    op.add_column(
        "modelos_documento",
        sa.Column("texto_alterado_em", sa.DateTime(timezone=True), nullable=True),
    )


def downgrade() -> None:
    op.drop_column("modelos_documento", "texto_alterado_em")
    op.drop_column("devolucoes_venda", "financiamento_situacao")
    op.drop_column("devolucoes_venda", "hora_devolucao")
    op.drop_index("ix_documentos_emitidos_venda_id", table_name="documentos_emitidos")
    op.drop_table("documentos_emitidos")
