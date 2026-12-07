"""Metas mensais por vendedor. O dono define; dono e gerente veem todas; cada um vê a própria."""

from datetime import date

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app import metas as svc
from app import schemas
from app.db import obter_db
from app.despesas import mes_de, primeiro_dia, somar_meses, texto_mes
from app.models import MetaVendedor, Perfil, Usuario
from app.permissoes import P, exigir, exigir_alguma, pode
from app.tempo import hoje

router = APIRouter(prefix="/metas", tags=["metas"])


def _mes(mes: str | None) -> date:
    return mes_de(mes) if mes else primeiro_dia(hoje())


def _do_mes(db: Session, alvo: date) -> schemas.MetasDoMes:
    dia = hoje()
    metas = svc.metas_do_mes(db, alvo)
    com_meta = {m.vendedor.id for m in metas}
    total, passados = svc.dias(alvo, dia)
    anteriores = db.scalars(
        select(MetaVendedor).where(MetaVendedor.mes == somar_meses(alvo, -1))
    ).all()
    livres = [u for u in svc.vendedores(db) if u.id not in com_meta]
    return schemas.MetasDoMes(
        mes=texto_mes(alvo),
        hoje=dia,
        dias_no_mes=total,
        dias_passados=passados,
        metas=metas,
        sem_meta=[
            schemas.PessoaRef.model_validate(u) for u in livres if u.perfil == Perfil.vendedor
        ],
        outros_sem_meta=[
            schemas.PessoaRef.model_validate(u) for u in livres if u.perfil != Perfil.vendedor
        ],
        pode_copiar=any(m.vendedor_id not in com_meta and m.vendedor.ativo for m in anteriores),
    )


@router.get("", response_model=schemas.MetasDoMes)
def do_mes(
    mes: str | None = Query(None, description="AAAA-MM (padrão: mês atual)"),
    _: Usuario = Depends(exigir(P.metas_ver_todas)),
    db: Session = Depends(obter_db),
):
    return _do_mes(db, _mes(mes))


@router.get("/minha", response_model=schemas.MinhaMeta)
def minha(
    mes: str | None = Query(None, description="AAAA-MM (padrão: mês atual)"),
    usuario: Usuario = Depends(exigir_alguma(P.metas_ver_todas, P.vendas_acompanhar)),
    db: Session = Depends(obter_db),
):
    """A meta de quem está logado (o vendedor só vê a própria)."""
    alvo = _mes(mes)
    total, passados = svc.dias(alvo, hoje())
    metas = svc.metas_do_mes(db, alvo, usuario.id)
    return schemas.MinhaMeta(
        mes=texto_mes(alvo),
        hoje=hoje(),
        dias_no_mes=total,
        dias_passados=passados,
        meta=metas[0] if metas else None,
    )


@router.get("/historico", response_model=schemas.HistoricoMetas)
def historico(
    vendedor_id: int | None = None,
    meses: int = Query(12, ge=1, le=36),
    usuario: Usuario = Depends(exigir_alguma(P.metas_ver_todas, P.vendas_acompanhar)),
    db: Session = Depends(obter_db),
):
    """Metas e resultado dos últimos meses. Sem `metas.ver_todas`, sempre o próprio."""
    if vendedor_id is None or not pode(usuario, P.metas_ver_todas):
        vendedor_id = usuario.id
    vendedor = db.get(Usuario, vendedor_id)
    if vendedor is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Vendedor não encontrado.")
    return schemas.HistoricoMetas(
        vendedor=schemas.PessoaRef.model_validate(vendedor),
        meses=svc.historico(db, vendedor.id, primeiro_dia(hoje()), meses),
    )


@router.post("/copiar", response_model=schemas.MetasDoMes)
def copiar(
    dados: schemas.CopiarMetas,
    usuario: Usuario = Depends(exigir(P.metas_definir)),
    db: Session = Depends(obter_db),
):
    """Copia as metas do mês anterior para quem ainda não tem meta no mês (não sobrescreve)."""
    alvo = mes_de(dados.mes)
    origem = db.scalars(select(MetaVendedor).where(MetaVendedor.mes == somar_meses(alvo, -1))).all()
    if not origem:
        raise HTTPException(422, "O mês anterior não tem metas para copiar.")
    ja_tem = set(db.scalars(select(MetaVendedor.vendedor_id).where(MetaVendedor.mes == alvo)))
    for meta in origem:
        if meta.vendedor_id in ja_tem or not meta.vendedor.ativo:
            continue
        db.add(
            MetaVendedor(
                vendedor_id=meta.vendedor_id,
                mes=alvo,
                definida_por_id=usuario.id,
                **{campo: getattr(meta, campo) for campo in svc.CAMPOS},
            )
        )
    db.commit()
    return _do_mes(db, alvo)


def _vendedor(db: Session, vendedor_id: int) -> Usuario:
    vendedor = db.get(Usuario, vendedor_id)
    if vendedor is None or not vendedor.ativo or not pode(vendedor, P.vendas_registrar):
        raise HTTPException(422, "Escolha um vendedor ativo.")
    return vendedor


def _meta(db: Session, vendedor_id: int, mes: date) -> MetaVendedor | None:
    return db.scalar(
        select(MetaVendedor).where(MetaVendedor.vendedor_id == vendedor_id, MetaVendedor.mes == mes)
    )


@router.put("/{vendedor_id}/{mes}", response_model=schemas.MetaOut)
def definir(
    vendedor_id: int,
    mes: str,
    dados: schemas.MetaValores,
    usuario: Usuario = Depends(exigir(P.metas_definir)),
    db: Session = Depends(obter_db),
):
    alvo = mes_de(mes)
    vendedor = _vendedor(db, vendedor_id)
    meta = _meta(db, vendedor.id, alvo)
    if meta is None:
        meta = MetaVendedor(vendedor_id=vendedor.id, mes=alvo)
        db.add(meta)
    for campo in svc.CAMPOS:
        setattr(meta, campo, getattr(dados, campo) or None)  # 0 = sem meta naquilo
    meta.definida_por_id = usuario.id
    db.commit()
    return svc.metas_do_mes(db, alvo, vendedor.id)[0]


@router.delete("/{vendedor_id}/{mes}", status_code=status.HTTP_204_NO_CONTENT)
def excluir(
    vendedor_id: int,
    mes: str,
    _: Usuario = Depends(exigir(P.metas_definir)),
    db: Session = Depends(obter_db),
):
    meta = _meta(db, vendedor_id, mes_de(mes))
    if meta is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Meta não encontrada.")
    db.delete(meta)
    db.commit()
