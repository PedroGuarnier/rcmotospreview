"""biblioteca de modelos de documentos, entrega da venda e devolução

- `modelos_documento`: vários modelos por tipo (contrato, recibo, garantia, termo de
  responsabilidade, termo de devolução, notificação extrajudicial), no máximo um padrão por
  tipo (índice único parcial). O que estava salvo em `configuracao_venda.*_modelo` e em
  `configuracao_linha.notificacao_modelo` vira um modelo padrão chamado "Modelo salvo antes da
  biblioteca"; depois as colunas antigas saem (o downgrade devolve o texto do padrão para elas).
- `vendas.entregue_em` e `vendas.km_entrega`: data/hora e km da entrega (termo de
  responsabilidade). Vendas antigas ficam sem hora (a equipe informa na venda, se precisar).
- `devolucoes_venda`: dados da devolução na venda cancelada (termo de devolução).

Revision ID: 0013
Revises: 0012
Create Date: 2026-12-02 10:00:00
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0013"
down_revision: str | None = "0012"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

NOME_MIGRADO = "Modelo salvo antes da biblioteca"
COLUNAS_VENDA = ("contrato", "recibo", "garantia")


def upgrade() -> None:
    op.create_table(
        "modelos_documento",
        sa.Column("id", sa.Integer(), nullable=False),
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
        sa.Column("nome", sa.String(length=120), nullable=False),
        sa.Column("texto", sa.Text(), nullable=False),
        sa.Column("padrao", sa.Boolean(), server_default=sa.text("false"), nullable=False),
        sa.Column("arquivado", sa.Boolean(), server_default=sa.text("false"), nullable=False),
        sa.Column(
            "origem",
            sa.Enum("escrito", "word", "texto", name="origemmodelo", native_enum=False, length=30),
            server_default=sa.text("'escrito'"),
            nullable=False,
        ),
        sa.Column("arquivo_nome", sa.String(length=200), nullable=True),
        sa.Column("baseado_em_id", sa.Integer(), nullable=True),
        sa.Column("foi_padrao_em", sa.DateTime(timezone=True), nullable=True),
        sa.Column("criado_por_id", sa.Integer(), nullable=True),
        sa.Column(
            "criado_em", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False
        ),
        sa.Column(
            "atualizado_em",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint("NOT (padrao AND arquivado)", name="ck_modelos_documento_padrao_ativo"),
        sa.ForeignKeyConstraint(["baseado_em_id"], ["modelos_documento.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["criado_por_id"], ["usuarios.id"]),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_modelos_documento_tipo", "modelos_documento", ["tipo"], unique=False)
    op.create_index(
        "uq_modelos_documento_padrao",
        "modelos_documento",
        ["tipo"],
        unique=True,
        postgresql_where=sa.text("padrao"),
    )

    # Migração de dados: o modelo salvo de cada tipo vira o padrão da biblioteca.
    for tipo in COLUNAS_VENDA:
        op.execute(
            sa.text(
                f"""
                INSERT INTO modelos_documento (tipo, nome, texto, padrao, origem, foi_padrao_em)
                SELECT :tipo, :nome, {tipo}_modelo, true, 'escrito', now()
                FROM configuracao_venda
                WHERE {tipo}_modelo IS NOT NULL AND btrim({tipo}_modelo) <> ''
                ORDER BY id LIMIT 1
                """
            ).bindparams(tipo=tipo, nome=NOME_MIGRADO)
        )
    op.execute(
        sa.text(
            """
            INSERT INTO modelos_documento (tipo, nome, texto, padrao, origem, foi_padrao_em)
            SELECT 'notificacao', :nome, notificacao_modelo, true, 'escrito', now()
            FROM configuracao_linha
            WHERE notificacao_modelo IS NOT NULL AND btrim(notificacao_modelo) <> ''
            ORDER BY id LIMIT 1
            """
        ).bindparams(nome=NOME_MIGRADO)
    )
    for tipo in COLUNAS_VENDA:
        op.drop_column("configuracao_venda", f"{tipo}_modelo")
    op.drop_column("configuracao_linha", "notificacao_modelo")

    # Entrega da venda (termo de responsabilidade)
    op.add_column("vendas", sa.Column("entregue_em", sa.DateTime(timezone=True), nullable=True))
    op.add_column("vendas", sa.Column("km_entrega", sa.Integer(), nullable=True))

    # Devolução da venda cancelada (termo de devolução)
    op.create_table(
        "devolucoes_venda",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("venda_id", sa.Integer(), nullable=False),
        sa.Column("data_devolucao", sa.Date(), nullable=True),
        sa.Column("km_devolucao", sa.Integer(), nullable=True),
        sa.Column("valor_devolvido", sa.Numeric(precision=12, scale=2), nullable=True),
        sa.Column(
            "forma_devolucao",
            sa.Enum(
                "pix",
                "dinheiro",
                "transferencia",
                "estorno_cartao",
                "outro",
                name="formadevolucao",
                native_enum=False,
                length=30,
            ),
            nullable=True,
        ),
        sa.Column("valor_retido", sa.Numeric(precision=12, scale=2), nullable=True),
        sa.Column("motivo_retencao", sa.String(length=300), nullable=True),
        sa.Column("observacoes", sa.Text(), nullable=True),
        sa.Column(
            "criado_em", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False
        ),
        sa.Column(
            "atualizado_em",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(["venda_id"], ["vendas.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("venda_id"),
    )


def downgrade() -> None:
    op.drop_table("devolucoes_venda")
    op.drop_column("vendas", "km_entrega")
    op.drop_column("vendas", "entregue_em")

    # Devolve o texto do padrão de cada tipo para as colunas antigas. Os outros modelos
    # (e os tipos novos: responsabilidade e devolução) não têm onde ficar e se perdem.
    op.add_column("configuracao_linha", sa.Column("notificacao_modelo", sa.Text(), nullable=True))
    for tipo in COLUNAS_VENDA:
        op.add_column("configuracao_venda", sa.Column(f"{tipo}_modelo", sa.Text(), nullable=True))
        op.execute(
            sa.text(
                f"""
                UPDATE configuracao_venda SET {tipo}_modelo = (
                    SELECT texto FROM modelos_documento WHERE tipo = :tipo AND padrao
                )
                """
            ).bindparams(tipo=tipo)
        )
        # Sem a linha de configuração ainda, cria a linha única para não perder o modelo.
        op.execute(
            sa.text(
                f"""
                INSERT INTO configuracao_venda (id, garantia_dias, {tipo}_modelo)
                SELECT 1, 90, texto FROM modelos_documento WHERE tipo = :tipo AND padrao
                ON CONFLICT (id) DO NOTHING
                """
            ).bindparams(tipo=tipo)
        )
    op.execute(
        """
        UPDATE configuracao_linha SET notificacao_modelo = (
            SELECT texto FROM modelos_documento WHERE tipo = 'notificacao' AND padrao
        )
        """
    )
    op.execute(
        """
        INSERT INTO configuracao_linha (id, notificacao_modelo)
        SELECT 1, texto FROM modelos_documento WHERE tipo = 'notificacao' AND padrao
        ON CONFLICT (id) DO NOTHING
        """
    )
    op.drop_index("uq_modelos_documento_padrao", table_name="modelos_documento")
    op.drop_index("ix_modelos_documento_tipo", table_name="modelos_documento")
    op.drop_table("modelos_documento")
