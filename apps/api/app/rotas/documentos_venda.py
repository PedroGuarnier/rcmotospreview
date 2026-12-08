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
from app.models import (
    DocumentoEmitido,
    StatusVenda,
    TipoPagamento,
    Usuario,
    Venda,
    VendaPagamento,
)
from app.permissoes import P, exigir, pode, usuario_atual
from app.rotas.vendas import _obter as obter_venda
from app.rotas.vendas import conferir_nao_importada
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


def opcoes_out(
    db: Session, tipo: str, usuario: Usuario | None = None, incluir: int | None = None
) -> list[schemas.OpcaoModeloOut]:
    """As opções do seletor "Modelo". Só quem gerencia os modelos (dono e gerente) escolhe:
    para os outros perfis, a lista vem vazia e o documento sai com o modelo em uso."""
    if usuario is not None and not pode(usuario, P.documentos_modelos):
        return []
    return [
        schemas.OpcaoModeloOut(
            id=o.id, nome=o.nome, padrao=o.padrao, provisorio=o.provisorio, arquivado=o.arquivado
        )
        for o in biblioteca.opcoes(db, tipo, incluir=incluir)
    ]


def emissao_out(registro: DocumentoEmitido | None) -> schemas.EmissaoOut | None:
    if registro is None:
        return None
    return schemas.EmissaoOut(
        modelo_id=registro.modelo_id,
        modelo_nome=registro.modelo_nome,
        emitido_em=registro.emitido_em,
        emitido_por=registro.emitido_por.nome if registro.emitido_por else None,
    )


def campos_da_emissao(
    db: Session, tipo: str, escolhido: biblioteca.Escolhido, registro: DocumentoEmitido | None
) -> dict:
    """O que a tela mostra sobre o modelo: a última via, o modelo em uso hoje e se o texto
    mostrado é outro ("emitido com X; o modelo em uso hoje é Y")."""
    nome_em_uso, texto_em_uso = biblioteca.texto_em_uso(db, tipo)
    return {
        "emitido": emissao_out(registro),
        "usa_emitido": escolhido.emitido,
        "em_uso_nome": nome_em_uso,
        "difere_do_em_uso": escolhido.texto != texto_em_uso,
    }


def _tipos(db: Session, venda: Venda) -> list[str]:
    """Os documentos que esta venda tem."""
    no_ato = (TipoPagamento.entrada, TipoPagamento.troca)
    tipos = ["contrato"]
    if any(p.tipo in no_ato for p in venda.pagamentos):
        tipos.append("recibo")
    if docs.tem_garantia(docs.configuracao(db)):
        tipos.append("garantia")
    tipos.append("responsabilidade")
    if venda.status == StatusVenda.cancelada:
        tipos.append("devolucao")
    return tipos


def _venda_do_documento(
    db: Session, venda_id: int, tipo: str, parte: int | None, usuario: Usuario
) -> tuple[Venda, VendaPagamento | None]:
    """A venda (que o usuário vê) e, no recibo de uma entrada, a entrada; recusa o documento
    que a venda não tem."""
    venda = obter_venda(db, venda_id, usuario)
    conferir_nao_importada(venda, "emitir documentos (contrato, recibo e termos)")
    if tipo in docs.SO_DA_CANCELADA and venda.status != StatusVenda.cancelada:
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            "O termo de devolução é da venda cancelada. Cancele a venda antes (Vendas → "
            "Cancelar venda), informando os dados da devolução.",
        )
    if tipo == "garantia" and not docs.tem_garantia(docs.configuracao(db)):
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            "A loja não dá garantia contratual (Configurações → Venda): não há termo de "
            "garantia. O contrato diz que vale a garantia legal do Código de Defesa do "
            "Consumidor.",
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
    return venda, recebimento


@router.get("/vendas/{venda_id}/documentos/{tipo}", response_model=schemas.DocumentoVendaOut)
def documento(
    venda_id: int,
    tipo: docs.TipoDocumento,
    parte: int | None = None,
    modelo_id: int | None = Query(None, description="outro modelo do tipo (dono e gerente)"),
    provisorio: bool = Query(False, description="usar o provisório do sistema"),
    usuario: Usuario = Depends(usuario_atual),
    db: Session = Depends(obter_db),
):
    """Documento da venda pronto para imprimir: modelo + valores da venda. Quem vê a venda
    imprime (o vendedor, só as dele); nada de custo ou lucro sai nos documentos. Sem
    `modelo_id`, sai com o texto da última via emitida (a 2ª via igual à 1ª) ou, se ainda não
    saiu nenhuma, com o modelo em uso (o provisório do sistema, se não houver)."""
    venda, recebimento = _venda_do_documento(db, venda_id, tipo, parte, usuario)
    escolhido, registro = biblioteca.escolher_da_venda(
        db, usuario, venda.id, tipo, modelo_id, provisorio
    )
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
        opcoes=opcoes_out(db, tipo, usuario, registro.modelo_id if registro else None),
        **campos_da_emissao(db, tipo, escolhido, registro),
        tipos=_tipos(db, venda),
        valores=docs.valores(db, venda, hoje(), recebimento),
        variaveis=docs.variaveis(tipo),
    )


@router.post("/vendas/{venda_id}/documentos/{tipo}/emissao", status_code=status.HTTP_204_NO_CONTENT)
def registrar_emissao(
    venda_id: int,
    tipo: docs.TipoDocumento,
    parte: int | None = None,
    modelo_id: int | None = Query(None, description="o modelo escolhido na tela"),
    provisorio: bool = Query(False, description="o provisório do sistema"),
    usuario: Usuario = Depends(usuario_atual),
    db: Session = Depends(obter_db),
):
    """A tela imprimiu ou baixou o Word: guarda com que modelo o documento saiu, para a 2ª
    via sair igual (mesmo que o modelo em uso mude depois)."""
    venda, _ = _venda_do_documento(db, venda_id, tipo, parte, usuario)
    escolhido, _ = biblioteca.escolher_da_venda(db, usuario, venda.id, tipo, modelo_id, provisorio)
    biblioteca.registrar_emissao(db, usuario, venda.id, tipo, escolhido)
    db.commit()
