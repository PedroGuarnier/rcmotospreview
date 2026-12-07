"""Consulta à tabela FIPE (para a equipe): marca → modelo → ano → valor do mês.

As respostas vêm do cache do mês quando há (`app/fipe.py`). Falha ou limite da API gratuita
respondem 503 com a frase para a tela: a consulta é só uma referência e nunca impede nada.
"""

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session

from app import fipe, schemas
from app.db import obter_db
from app.models import TipoVeiculo, Usuario
from app.permissoes import VALORES_ALEM_DA_VITRINE, exigir_alguma

router = APIRouter(prefix="/fipe", tags=["FIPE"])


def _erro(exc: Exception) -> HTTPException:
    if isinstance(exc, fipe.FipeNaoEncontrado):
        return HTTPException(status.HTTP_404_NOT_FOUND, str(exc))
    return HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, str(exc))


def _lista(itens: list[dict[str, str]], r: fipe.Resposta) -> schemas.ListaFipe:
    return schemas.ListaFipe(
        itens=[schemas.ItemFipe(**i) for i in itens], mes=r.mes, desatualizado=r.desatualizado
    )


@router.get("/{tipo}/marcas", response_model=schemas.ListaFipe)
def marcas(
    tipo: TipoVeiculo,
    _: Usuario = Depends(exigir_alguma(*VALORES_ALEM_DA_VITRINE)),
    db: Session = Depends(obter_db),
):
    try:
        return _lista(*fipe.marcas(db, tipo))
    except (fipe.FipeIndisponivel, fipe.FipeNaoEncontrado) as exc:
        raise _erro(exc) from exc


@router.get("/{tipo}/marcas/{marca}/modelos", response_model=schemas.ListaFipe)
def modelos(
    tipo: TipoVeiculo,
    marca: str,
    _: Usuario = Depends(exigir_alguma(*VALORES_ALEM_DA_VITRINE)),
    db: Session = Depends(obter_db),
):
    try:
        return _lista(*fipe.modelos(db, tipo, marca))
    except (fipe.FipeIndisponivel, fipe.FipeNaoEncontrado) as exc:
        raise _erro(exc) from exc


@router.get("/{tipo}/marcas/{marca}/modelos/{modelo}/anos", response_model=schemas.ListaFipe)
def anos(
    tipo: TipoVeiculo,
    marca: str,
    modelo: str,
    _: Usuario = Depends(exigir_alguma(*VALORES_ALEM_DA_VITRINE)),
    db: Session = Depends(obter_db),
):
    try:
        return _lista(*fipe.anos(db, tipo, marca, modelo))
    except (fipe.FipeIndisponivel, fipe.FipeNaoEncontrado) as exc:
        raise _erro(exc) from exc


@router.get("/{tipo}/marcas/{marca}/modelos/{modelo}/anos/{ano}", response_model=schemas.ValorFipe)
def valor(
    tipo: TipoVeiculo,
    marca: str,
    modelo: str,
    ano: str,
    _: Usuario = Depends(exigir_alguma(*VALORES_ALEM_DA_VITRINE)),
    db: Session = Depends(obter_db),
):
    try:
        return fipe.valor(db, tipo, marca, modelo, ano)
    except (fipe.FipeIndisponivel, fipe.FipeNaoEncontrado) as exc:
        raise _erro(exc) from exc


@router.get("/valor", response_model=schemas.ValorFipe)
def valor_pela_chave(
    chave: str = Query(..., max_length=60),
    _: Usuario = Depends(exigir_alguma(*VALORES_ALEM_DA_VITRINE)),
    db: Session = Depends(obter_db),
):
    """Refaz a consulta guardada no veículo (`fipe_chave`): o valor do mês atual."""
    try:
        return fipe.valor(db, *fipe.ler_chave(chave))
    except (fipe.FipeIndisponivel, fipe.FipeNaoEncontrado) as exc:
        raise _erro(exc) from exc
