"""Venda nova: configuração da venda (taxa do crediário, garantia) e os documentos de cada
venda (contrato, recibo, termo de garantia, termo de responsabilidade e, na venda cancelada,
termo de devolução). Regras em `app/documentos_venda.py` e `app/venda_pagamentos.py`; os
textos vêm da biblioteca de modelos (`app/modelos_documento.py`)."""

from decimal import Decimal

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session

from app import documentos_venda as docs
from app import modelos_documento as biblioteca
from app import schemas, venda_pagamentos
from app.db import obter_db
from app.models import StatusVenda, TipoPagamento, Usuario
from app.permissoes import P, exigir, usuario_atual
from app.rotas.vendas import _obter as obter_venda
from app.tempo import hoje

router = APIRouter(tags=["vendas"])

CENTAVO = Decimal("0.01")


def _config_out(db: Session) -> schemas.ConfigVendaOut:
    cfg = docs.configuracao(db)
    return schemas.ConfigVendaOut(
        crediario_taxa_mes=cfg.crediario_taxa_mes if cfg else Decimal("0.00"),
        garantia_dias=cfg.garantia_dias if cfg else docs.GARANTIA_DIAS_PADRAO,
        garantia_km=cfg.garantia_km if cfg else None,
        garantia_cobertura=cfg.garantia_cobertura if cfg else None,
        garantia_texto=docs.texto_garantia(cfg),
    )


@router.get("/configuracoes/venda", response_model=schemas.ConfigVendaOut)
def ver_configuracao(
    _: Usuario = Depends(exigir(P.vendas_registrar)),
    db: Session = Depends(obter_db),
):
    """Taxa do crediário e garantia: a tela de venda calcula a parcela com a mesma taxa."""
    return _config_out(db)


@router.put("/configuracoes/venda", response_model=schemas.ConfigVendaOut)
def editar_configuracao(
    dados: schemas.ConfigVendaEditar,
    _: Usuario = Depends(exigir(P.configuracoes_editar)),
    db: Session = Depends(obter_db),
):
    """Vale para as vendas registradas daqui em diante (cada parcelado guarda a sua taxa)."""
    cfg = venda_pagamentos.configuracao(db)
    cfg.crediario_taxa_mes = dados.crediario_taxa_mes.quantize(CENTAVO)
    cfg.garantia_dias = dados.garantia_dias
    cfg.garantia_km = dados.garantia_km
    cfg.garantia_cobertura = dados.garantia_cobertura
    db.commit()
    return _config_out(db)


def opcoes_out(db: Session, tipo: str) -> list[schemas.OpcaoModeloOut]:
    return [
        schemas.OpcaoModeloOut(id=o.id, nome=o.nome, padrao=o.padrao, provisorio=o.provisorio)
        for o in biblioteca.opcoes(db, tipo)
    ]


@router.get("/vendas/{venda_id}/documentos/{tipo}", response_model=schemas.DocumentoVendaOut)
def documento(
    venda_id: int,
    tipo: docs.TipoDocumento,
    parte: int | None = None,
    modelo_id: int | None = Query(None, description="outro modelo ativo do tipo"),
    provisorio: bool = Query(False, description="usar o provisório do sistema"),
    usuario: Usuario = Depends(usuario_atual),
    db: Session = Depends(obter_db),
):
    """Documento da venda pronto para imprimir: modelo + valores da venda. Quem vê a venda
    imprime (o vendedor, só as dele); nada de custo ou lucro sai nos documentos. Sem
    `modelo_id`, vale o padrão do tipo (ou o provisório do sistema, se não houver padrão)."""
    venda = obter_venda(db, venda_id, usuario)
    if tipo in docs.SO_DA_CANCELADA and venda.status != StatusVenda.cancelada:
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            "O termo de devolução é da venda cancelada. Cancele a venda antes (Vendas → "
            "Cancelar venda), informando os dados da devolução.",
        )
    recebimento = None
    if parte is not None:
        if tipo != "recibo":
            raise HTTPException(422, "Só o recibo é feito por recebimento.")
        recebimento = next((p for p in venda.pagamentos if p.id == parte), None)
        if recebimento is None or recebimento.tipo != TipoPagamento.entrada:
            raise HTTPException(status.HTTP_404_NOT_FOUND, "Recebimento não encontrado.")
    no_ato = (TipoPagamento.entrada, TipoPagamento.troca)
    if (
        tipo == "recibo"
        and recebimento is None
        and not any(p.tipo in no_ato for p in venda.pagamentos)
    ):
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            "Nada foi pago no ato desta venda (é toda financiada ou no carnê): o recibo é do "
            "banco ou de cada parcela no Asaas.",
        )
    escolhido = biblioteca.escolher(db, tipo, modelo_id, usar_provisorio=provisorio)
    return schemas.DocumentoVendaOut(
        tipo=tipo,
        titulo=docs.TITULOS[tipo],
        venda_id=venda.id,
        veiculo_id=venda.veiculo_id,
        parte_id=recebimento.id if recebimento else None,
        cancelada=venda.status != StatusVenda.ativa,
        modelo=escolhido.texto,
        provisorio=escolhido.provisorio,
        modelo_id=escolhido.modelo_id,
        modelo_nome=escolhido.nome,
        opcoes=opcoes_out(db, tipo),
        valores=docs.valores(db, venda, hoje(), recebimento),
        variaveis=docs.variaveis(tipo),
    )
