"""Importação das planilhas do BNDV e a conferência do estoque de lá (app/importacao_bndv.py).

Importar: quem tem `bndv.importar` (o dono). Conferir o estoque: quem edita o estoque (dono e
gerente). As planilhas não ficam guardadas no servidor: a prévia e a importação recebem os
arquivos de novo.
"""

from datetime import UTC, datetime

from fastapi import APIRouter, Depends, File, HTTPException, UploadFile, status
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app import importacao_bndv as bndv
from app import schemas
from app.db import obter_db
from app.models import SITUACOES_EM_ESTOQUE, DecisaoEstoqueBndv, EstoqueBndv, Situacao, Usuario
from app.permissoes import P, exigir
from app.rotas.veiculos import _obter, atualizar_veiculo, criar_veiculo

router = APIRouter(prefix="/bndv", tags=["bndv"])

MAX_ARQUIVOS = 4


async def _ler(arquivos: list[UploadFile]) -> bndv.Planilhas:
    if not arquivos:
        raise HTTPException(422, "Envie a planilha do BNDV.")
    if len(arquivos) > MAX_ARQUIVOS:
        raise HTTPException(422, f"Envie no máximo {MAX_ARQUIVOS} planilhas de uma vez.")
    lidos = []
    for arquivo in arquivos:
        conteudo = await arquivo.read(bndv.LIMITE_ARQUIVO + 1)
        nome = (arquivo.filename or "planilha")[:120]
        if len(conteudo) > bndv.LIMITE_ARQUIVO:
            raise HTTPException(
                status.HTTP_413_CONTENT_TOO_LARGE,
                f"{nome}: arquivo grande demais (máximo de 10 MB).",
            )
        lidos.append((nome, conteudo))
    try:
        return bndv.ler(lidos)
    except bndv.ErroPlanilha as erro:
        raise HTTPException(422, str(erro)) from erro


@router.post("/previa", response_model=schemas.BndvResumo)
async def previa(
    arquivos: list[UploadFile] = File(...),
    usuario: Usuario = Depends(exigir(P.bndv_importar)),
    db: Session = Depends(obter_db),
):
    planilhas = await _ler(arquivos)
    resumo = bndv.importar(db, planilhas, usuario, gravar=False)
    db.rollback()
    return resumo


@router.post("/importar", response_model=schemas.BndvResumo)
async def importar(
    arquivos: list[UploadFile] = File(...),
    usuario: Usuario = Depends(exigir(P.bndv_importar)),
    db: Session = Depends(obter_db),
):
    planilhas = await _ler(arquivos)
    return bndv.importar(db, planilhas, usuario, gravar=True)


# ---------- Conferência do estoque do BNDV


def _item(item: EstoqueBndv, sugestao: int | None) -> schemas.ItemEstoqueBndv:
    tipo, marca, modelo = bndv.separar_descricao(item.veiculo)
    return schemas.ItemEstoqueBndv(
        id=item.id,
        placa=item.placa,
        veiculo=item.veiculo,
        em_compra=item.em_compra,
        data_entrada=item.data_entrada,
        decisao=item.decisao,
        veiculo_id=item.veiculo_id,
        veiculo_descricao=item.veiculo_ref.descricao if item.veiculo_ref else None,
        sugestao_id=sugestao,
        tipo=tipo,
        marca=marca,
        modelo=modelo,
    )


@router.get("/estoque/pendentes", response_model=schemas.BndvPendentes)
def pendentes(
    _: Usuario = Depends(exigir(P.estoque_editar)),
    db: Session = Depends(obter_db),
):
    """Quantos veículos do BNDV esperam conferência (o aviso na tela do Estoque)."""
    total = db.scalar(
        select(func.count(EstoqueBndv.id)).where(EstoqueBndv.decisao == DecisaoEstoqueBndv.pendente)
    )
    return schemas.BndvPendentes(pendentes=total or 0)


@router.get("/estoque", response_model=schemas.EstoqueBndvOut)
def estoque(
    _: Usuario = Depends(exigir(P.estoque_editar)),
    db: Session = Depends(obter_db),
):
    candidatos = bndv.candidatos(db)
    itens = db.scalars(select(EstoqueBndv).order_by(EstoqueBndv.data_entrada, EstoqueBndv.id))
    return schemas.EstoqueBndvOut(
        itens=[
            _item(
                i, bndv.sugerir(i, candidatos) if i.decisao == DecisaoEstoqueBndv.pendente else None
            )
            for i in itens
        ],
        candidatos=[
            schemas.CandidatoBndv(id=v.id, descricao=v.descricao, situacao=v.situacao)
            for v in candidatos
        ],
    )


def _pendente(db: Session, item_id: int) -> EstoqueBndv:
    item = db.scalar(
        select(EstoqueBndv).where(EstoqueBndv.id == item_id).with_for_update(of=EstoqueBndv)
    )
    if item is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Veículo do BNDV não encontrado.")
    if item.decisao != DecisaoEstoqueBndv.pendente:
        raise HTTPException(status.HTTP_409_CONFLICT, "Este veículo do BNDV já foi conferido.")
    return item


def _decidir(item: EstoqueBndv, decisao: DecisaoEstoqueBndv, usuario: Usuario) -> None:
    item.decisao = decisao
    item.decidido_por_id = usuario.id
    item.decidido_em = datetime.now(UTC)


@router.post("/estoque/{item_id}/ligar", response_model=schemas.ItemEstoqueBndv)
def ligar(
    item_id: int,
    dados: schemas.LigarBndv,
    usuario: Usuario = Depends(exigir(P.estoque_editar)),
    db: Session = Depends(obter_db),
):
    """É este veículo do sistema: ele ganha a placa do BNDV."""
    item = _pendente(db, item_id)
    veiculo = _obter(db, dados.veiculo_id, travar=True)
    if veiculo.importado or veiculo.situacao not in SITUACOES_EM_ESTOQUE:
        raise HTTPException(status.HTTP_409_CONFLICT, "Escolha um veículo do estoque.")
    if veiculo.placa and veiculo.placa != item.placa:
        raise HTTPException(status.HTTP_409_CONFLICT, "Este veículo já tem outra placa.")
    item.veiculo_id = veiculo.id
    _decidir(item, DecisaoEstoqueBndv.ligado, usuario)
    if veiculo.placa != item.placa:
        atualizar_veiculo(db, veiculo, schemas.VeiculoAtualizar(placa=item.placa), usuario)
    else:
        db.commit()
    db.refresh(item)
    return _item(item, None)


@router.post("/estoque/{item_id}/cadastrar", response_model=schemas.ItemEstoqueBndv)
def cadastrar(
    item_id: int,
    usuario: Usuario = Depends(exigir(P.estoque_editar)),
    db: Session = Depends(obter_db),
):
    """Não está no sistema: entra como veículo novo, em preparação (sem valores; não vai para
    o site até alguém mudar a situação)."""
    item = _pendente(db, item_id)
    tipo, marca, modelo = bndv.separar_descricao(item.veiculo)
    veiculo = criar_veiculo(
        db,
        schemas.VeiculoCriar(
            tipo=tipo,
            marca=marca,
            modelo=modelo,
            placa=item.placa,
            data_compra=item.data_entrada,
            situacao=Situacao.compra if item.em_compra else Situacao.preparacao,
            observacoes=f"Veio do BNDV: {item.veiculo}"[:500],
        ),
        usuario,
        commit=False,
    )
    item.veiculo_id = veiculo.id
    _decidir(item, DecisaoEstoqueBndv.cadastrado, usuario)
    db.commit()
    db.refresh(item)
    return _item(item, None)


@router.post("/estoque/{item_id}/ignorar", response_model=schemas.ItemEstoqueBndv)
def ignorar(
    item_id: int,
    usuario: Usuario = Depends(exigir(P.estoque_editar)),
    db: Session = Depends(obter_db),
):
    item = _pendente(db, item_id)
    db.info["usuario"] = usuario
    _decidir(item, DecisaoEstoqueBndv.ignorado, usuario)
    db.commit()
    db.refresh(item)
    return _item(item, None)


@router.post("/estoque/{item_id}/reabrir", response_model=schemas.ItemEstoqueBndv)
def reabrir(
    item_id: int,
    usuario: Usuario = Depends(exigir(P.estoque_editar)),
    db: Session = Depends(obter_db),
):
    """Volta para conferir o que foi ignorado (ligado ou cadastrado se corrige no veículo)."""
    item = db.scalar(
        select(EstoqueBndv).where(EstoqueBndv.id == item_id).with_for_update(of=EstoqueBndv)
    )
    if item is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Veículo do BNDV não encontrado.")
    if item.decisao != DecisaoEstoqueBndv.ignorado:
        raise HTTPException(status.HTTP_409_CONFLICT, "Só volta para conferir o que foi ignorado.")
    db.info["usuario"] = usuario
    item.decisao = DecisaoEstoqueBndv.pendente
    item.decidido_por_id = None
    item.decidido_em = None
    db.commit()
    db.refresh(item)
    return _item(item, None)
