from datetime import datetime, time
from decimal import Decimal
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from app import schemas
from app.config import obter_config
from app.db import obter_db
from app.models import Comissao, StatusComissao, StatusVenda, Usuario, Venda
from app.permissoes import P, exigir, pode, usuario_atual
from app.rotas.vendas import intervalo_do_mes
from app.tempo import agora, hoje

router = APIRouter(prefix="/comissoes", tags=["comissões"])

ZERO = Decimal("0.00")


def _serializar(c: Comissao, usuario: Usuario | None) -> schemas.ComissaoOut:
    return schemas.ComissaoOut(
        id=c.id,
        valor=c.valor,
        status=c.status,
        regra=c.regra,
        regra_valor=c.regra_valor,
        paga_em=c.paga_em,
        vendedor=schemas.PessoaRef.model_validate(c.vendedor),
        venda_id=c.venda_id,
        data_venda=c.venda.data_venda,
        valor_venda=c.venda.valor,
        veiculo=c.venda.veiculo.descricao,
        veiculo_id=c.venda.veiculo_id,
        lucro=c.venda.lucro if usuario and pode(usuario, P.custos_ver) else None,
    )


def agrupar_por_vendedor(itens: list[schemas.ComissaoOut]) -> list[schemas.ComissaoPorVendedor]:
    grupos: dict[int, schemas.ComissaoPorVendedor] = {}
    for item in itens:
        g = grupos.setdefault(
            item.vendedor.id,
            schemas.ComissaoPorVendedor(
                vendedor=item.vendedor, vendas=0, total=ZERO, pago=ZERO, pendente=ZERO
            ),
        )
        g.vendas += 1
        g.total += item.valor
        if item.status == StatusComissao.paga:
            g.pago += item.valor
        else:
            g.pendente += item.valor
    return sorted(grupos.values(), key=lambda g: g.total, reverse=True)


def vendas_sem_comissao(
    db: Session, inicio, fim, usuario: Usuario
) -> list[schemas.VendaSemComissao]:
    """Vendas ativas do mês que ficaram sem comissão (vendedor sem regra ou comissão tirada)."""
    vendas = db.scalars(
        select(Venda)
        .outerjoin(Venda.comissao)
        .where(
            Venda.data_venda >= inicio,
            Venda.data_venda < fim,
            Venda.status == StatusVenda.ativa,
            Comissao.id.is_(None),
        )
        .options(selectinload(Venda.vendedor), selectinload(Venda.veiculo))
        .order_by(Venda.data_venda.desc(), Venda.id.desc())
    )
    ve_lucro = pode(usuario, P.custos_ver)
    return [
        schemas.VendaSemComissao(
            venda_id=v.id,
            data_venda=v.data_venda,
            valor_venda=v.valor,
            lucro=v.lucro if ve_lucro else None,
            veiculo=v.veiculo.descricao,
            veiculo_id=v.veiculo_id,
            vendedor=schemas.PessoaRef.model_validate(v.vendedor),
        )
        for v in vendas
    ]


def relatorio(
    db: Session, mes: str, vendedor_id: int | None, usuario: Usuario | None = None
) -> schemas.RelatorioComissoes:
    """`usuario` = quem abriu a tela de Comissões (lucro e vendas sem comissão, conforme o
    perfil). Painel e assistente chamam sem ele."""
    inicio, fim = intervalo_do_mes(mes)
    consulta = (
        select(Comissao)
        .join(Comissao.venda)
        .where(
            Venda.data_venda >= inicio,
            Venda.data_venda < fim,
            Comissao.status != StatusComissao.cancelada,
        )
        .options(
            selectinload(Comissao.vendedor),
            selectinload(Comissao.venda).selectinload(Venda.veiculo),
        )
        .order_by(Venda.data_venda.desc(), Comissao.id.desc())
    )
    if vendedor_id is not None:
        consulta = consulta.where(Comissao.vendedor_id == vendedor_id)
    itens = [_serializar(c, usuario) for c in db.scalars(consulta)]
    por_vendedor = agrupar_por_vendedor(itens)
    return schemas.RelatorioComissoes(
        mes=mes,
        itens=itens,
        por_vendedor=por_vendedor,
        total=sum((g.total for g in por_vendedor), ZERO),
        pendente=sum((g.pendente for g in por_vendedor), ZERO),
        vendas_sem_comissao=vendas_sem_comissao(db, inicio, fim, usuario)
        if usuario is not None and pode(usuario, P.comissoes_definir)
        else [],
    )


@router.get("", response_model=schemas.RelatorioComissoes)
def listar(
    mes: str | None = Query(None, description="AAAA-MM (padrão: mês atual)"),
    vendedor_id: int | None = None,
    usuario: Usuario = Depends(usuario_atual),
    db: Session = Depends(obter_db),
):
    """Relatório de comissões do mês. O vendedor vê só as próprias."""
    if not pode(usuario, P.comissoes_ver_todas):
        vendedor_id = usuario.id
    return relatorio(db, mes or hoje().strftime("%Y-%m"), vendedor_id, usuario)


def _obter(db: Session, comissao_id: int) -> Comissao:
    comissao = db.scalar(
        select(Comissao)
        .where(Comissao.id == comissao_id)
        .options(
            selectinload(Comissao.vendedor),
            selectinload(Comissao.venda).selectinload(Venda.veiculo),
        )
        .with_for_update(of=Comissao)
    )
    if comissao is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Comissão não encontrada.")
    return comissao


@router.post("/{comissao_id}/pagar", response_model=schemas.ComissaoOut)
def pagar(
    comissao_id: int,
    dados: schemas.ComissaoPagar | None = None,
    usuario: Usuario = Depends(exigir(P.comissoes_pagar)),
    db: Session = Depends(obter_db),
):
    """Marca a comissão como paga, na data informada (padrão: agora)."""
    comissao = _obter(db, comissao_id)
    if comissao.status != StatusComissao.pendente:
        raise HTTPException(status.HTTP_409_CONFLICT, "Esta comissão não está pendente.")
    data = dados.data if dados and dados.data else None
    if data is not None and data > hoje():
        raise HTTPException(422, "A data do pagamento não pode ser futura.")
    if data is not None and data < comissao.venda.data_venda:
        raise HTTPException(
            422,
            "A data do pagamento não pode ser antes da venda "
            f"({comissao.venda.data_venda:%d/%m/%Y}).",
        )
    comissao.status = StatusComissao.paga
    comissao.paga_em = (
        agora()
        if data is None or data == hoje()
        else datetime.combine(data, time(12), tzinfo=ZoneInfo(obter_config().fuso_horario))
    )
    db.commit()
    return _serializar(comissao, usuario)


@router.post("/{comissao_id}/desfazer-pagamento", response_model=schemas.ComissaoOut)
def desfazer_pagamento(
    comissao_id: int,
    usuario: Usuario = Depends(exigir(P.comissoes_pagar)),
    db: Session = Depends(obter_db),
):
    comissao = _obter(db, comissao_id)
    if comissao.status != StatusComissao.paga:
        raise HTTPException(status.HTTP_409_CONFLICT, "Esta comissão não está paga.")
    comissao.status = StatusComissao.pendente
    comissao.paga_em = None
    db.commit()
    return _serializar(comissao, usuario)
