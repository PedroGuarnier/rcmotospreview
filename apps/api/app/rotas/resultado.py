"""Resultado (lucro real) do mês, para o painel e o financeiro. Só para quem vê custos e
despesas (dono e gerente)."""

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app import resultado as svc
from app import schemas
from app.db import obter_db
from app.despesas import mes_de, primeiro_dia
from app.models import Usuario
from app.permissoes import P, exigir
from app.tempo import hoje

router = APIRouter(prefix="/resultado", tags=["resultado"])


@router.get("", response_model=schemas.ResultadoOut)
def resultado(
    mes: str | None = Query(None, description="AAAA-MM (padrão: mês atual)"),
    meses: int = Query(6, ge=2, le=24, description="meses na evolução"),
    _: Usuario = Depends(exigir(P.custos_ver, P.despesas_ver)),
    db: Session = Depends(obter_db),
):
    dia = hoje()
    return svc.resultado(db, mes_de(mes) if mes else primeiro_dia(dia), dia, meses)
