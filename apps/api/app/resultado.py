"""Resultado (lucro real) do mês: lucro bruto das vendas − imposto estimado − comissões −
despesas da loja.

- Vendas: as ativas com data de venda no mês. Lucro bruto = venda − compra − custos do veículo
  (`Venda.lucro`, retrato do dia da venda); imposto = estimativa sobre a margem (`Venda.imposto`).
- Comissões: as das vendas do mês (pendentes ou pagas; canceladas não contam), como no
  relatório de comissões.
- Despesas: pela competência (o mês a que se referem), pagas ou a pagar.
Aportes (dinheiro do dono) não entram: não são receita nem despesa da loja.
"""

from datetime import date
from decimal import Decimal

from sqlalchemy import Date, cast, func, select
from sqlalchemy.orm import Session

from app import schemas
from app.despesas import somar_meses, texto_mes
from app.models import (
    CategoriaDespesa,
    Comissao,
    Despesa,
    StatusComissao,
    StatusVenda,
    Usuario,
    Venda,
)

ZERO = Decimal("0.00")


def _dinheiro(valor) -> Decimal:
    return Decimal(valor or 0).quantize(Decimal("0.01"))


def meses_ate(mes: date, quantidade: int) -> list[date]:
    """Os `quantidade` meses terminando em `mes` (dia 1), do mais antigo ao mais recente."""
    return [somar_meses(mes, -i) for i in range(quantidade - 1, -1, -1)]


def calcular(db: Session, meses: list[date]) -> list[schemas.ResultadoMes]:
    """Resultado de cada mês da lista (dia 1 de cada), na mesma ordem."""
    if not meses:
        return []
    inicio, fim = min(meses), somar_meses(max(meses), 1)
    mes_venda = cast(func.date_trunc("month", Venda.data_venda), Date)

    vendas = {
        m: (qtd, fat, lucro, imposto)
        for m, qtd, fat, lucro, imposto in db.execute(
            select(
                mes_venda,
                func.count(Venda.id),
                func.sum(Venda.valor),
                func.sum(Venda.lucro),
                func.sum(Venda.imposto),
            )
            .where(
                Venda.status == StatusVenda.ativa,
                Venda.importada.is_(False),  # importadas do Asaas: só na cobrança
                Venda.data_venda >= inicio,
                Venda.data_venda < fim,
            )
            .group_by(mes_venda)
        )
    }
    comissoes = {
        m: total
        for m, total in db.execute(
            select(mes_venda, func.sum(Comissao.valor))
            .join(Comissao.venda)
            .where(
                Comissao.status != StatusComissao.cancelada,
                Venda.status == StatusVenda.ativa,
                Venda.data_venda >= inicio,
                Venda.data_venda < fim,
            )
            .group_by(mes_venda)
        )
    }
    despesas = dict(
        db.execute(
            select(Despesa.competencia, func.sum(Despesa.valor))
            .where(Despesa.competencia >= inicio, Despesa.competencia < fim)
            .group_by(Despesa.competencia)
        ).all()
    )

    saida = []
    for mes in meses:
        qtd, fat, lucro, imposto = vendas.get(mes, (0, 0, 0, 0))
        lucro, imposto = _dinheiro(lucro), _dinheiro(imposto)
        comissao, despesa = _dinheiro(comissoes.get(mes)), _dinheiro(despesas.get(mes))
        saida.append(
            schemas.ResultadoMes(
                mes=texto_mes(mes),
                vendas=qtd,
                faturamento=_dinheiro(fat),
                lucro_bruto=lucro,
                imposto=imposto,
                comissoes=comissao,
                despesas=despesa,
                resultado=lucro - imposto - comissao - despesa,
            )
        )
    return saida


def resultado(db: Session, mes: date, hoje: date, quantidade: int = 6) -> schemas.ResultadoOut:
    serie = calcular(db, meses_ate(mes, max(quantidade, 2)))
    fim = somar_meses(mes, 1)
    por_categoria = db.execute(
        select(CategoriaDespesa.nome, func.sum(Despesa.valor))
        .join(Despesa.categoria)
        .where(Despesa.competencia == mes)
        .group_by(CategoriaDespesa.nome)
        .order_by(func.sum(Despesa.valor).desc(), CategoriaDespesa.nome)
    ).all()
    a_pagar = db.scalar(
        select(func.sum(Despesa.valor)).where(
            Despesa.competencia == mes, Despesa.data_pagamento.is_(None)
        )
    )
    por_vendedor = db.execute(
        select(Usuario.id, Usuario.nome, func.sum(Comissao.valor))
        .join(Comissao.venda)
        .join(Comissao.vendedor)
        .where(
            Comissao.status != StatusComissao.cancelada,
            Venda.status == StatusVenda.ativa,
            Venda.data_venda >= mes,
            Venda.data_venda < fim,
        )
        .group_by(Usuario.id, Usuario.nome)  # pelo id: dois vendedores com o mesmo nome
        .order_by(func.sum(Comissao.valor).desc(), Usuario.nome)
    ).all()
    return schemas.ResultadoOut(
        hoje=hoje,
        atual=serie[-1],
        anterior=serie[-2],
        serie=serie[-quantidade:],
        despesas_por_categoria=[
            schemas.LinhaResultado(nome=nome, valor=_dinheiro(v)) for nome, v in por_categoria
        ],
        despesas_a_pagar=_dinheiro(a_pagar),
        comissoes_por_vendedor=[
            schemas.LinhaResultado(nome=nome, valor=_dinheiro(v)) for _id, nome, v in por_vendedor
        ],
    )
