"""Configuração de segurança da loja (só o dono): exigir as duas etapas por perfil."""

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app import schemas
from app.db import obter_db
from app.models import ConfiguracaoSeguranca, Perfil, Usuario
from app.permissoes import P, exigir

router = APIRouter(prefix="/seguranca", tags=["segurança"])


def _saida(db: Session, config: ConfiguracaoSeguranca | None) -> schemas.ConfiguracaoSegurancaOut:
    ativos = db.scalars(select(Usuario).where(Usuario.ativo)).all()
    return schemas.ConfiguracaoSegurancaOut(
        dois_fatores_perfis=[Perfil(p) for p in (config.dois_fatores_perfis if config else [])],
        perfis=[
            schemas.PerfilSegurancaOut(
                perfil=perfil,
                pessoas=sum(1 for u in ativos if u.perfil == perfil),
                sem_dois_fatores=sum(
                    1 for u in ativos if u.perfil == perfil and not u.dois_fatores_ativo
                ),
            )
            for perfil in Perfil
        ],
    )


@router.get("/configuracao", response_model=schemas.ConfiguracaoSegurancaOut)
def ver(_: Usuario = Depends(exigir(P.configuracoes_editar)), db: Session = Depends(obter_db)):
    return _saida(db, db.get(ConfiguracaoSeguranca, 1))


@router.put("/configuracao", response_model=schemas.ConfiguracaoSegurancaOut)
def editar(
    dados: schemas.ConfiguracaoSegurancaEditar,
    eu: Usuario = Depends(exigir(P.configuracoes_editar)),
    db: Session = Depends(obter_db),
):
    """Quem é do perfil exigido e ainda não ativou passa a ver só "Minha conta" até ativar
    (as sessões continuam abertas; não perde nada do que estava fazendo)."""
    perfis = sorted({p.value for p in dados.dois_fatores_perfis}, key=list(Perfil).index)
    if eu.perfil.value in perfis and not eu.dois_fatores_ativo:
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            "Ative a sua verificação em duas etapas (em Minha conta) antes de exigir para o "
            "seu próprio perfil.",
        )
    config = db.get(ConfiguracaoSeguranca, 1)
    if config is None:
        config = ConfiguracaoSeguranca(id=1, dois_fatores_perfis=[])
        db.add(config)
    config.dois_fatores_perfis = perfis
    db.commit()
    return _saida(db, config)
