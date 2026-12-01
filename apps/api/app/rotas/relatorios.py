"""Relatório mensal para o contador (.xlsx com todas as abas, ou .csv de uma aba).
Dono e financeiro. A aba de aportes só sai para quem tem acesso aos aportes."""

from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query, Response, status
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app import relatorio_contador as rel
from app.db import obter_db
from app.despesas import mes_de, primeiro_dia, texto_mes
from app.models import Usuario
from app.permissoes import P, exigir
from app.tempo import hoje

router = APIRouter(prefix="/relatorios", tags=["relatórios"])

TIPOS = {
    "xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    "csv": "text/csv; charset=utf-8",
}


class AbaResumo(BaseModel):
    slug: str
    nome: str
    linhas: int


class RelatorioResumo(BaseModel):
    mes: str
    arquivo: str  # nome do .xlsx
    abas: list[AbaResumo]


@router.get("/contador/abas", response_model=RelatorioResumo)
def abas(
    mes: str | None = Query(None, description="AAAA-MM (padrão: mês atual)"),
    usuario: Usuario = Depends(exigir(P.relatorio_contador)),
    db: Session = Depends(obter_db),
):
    """O que vai no relatório do mês (para a tela mostrar antes de baixar)."""
    alvo = mes_de(mes) if mes else primeiro_dia(hoje())
    return RelatorioResumo(
        mes=texto_mes(alvo),
        arquivo=rel.nome_arquivo(alvo),
        abas=[
            AbaResumo(slug=a.slug, nome=a.nome, linhas=len(a.linhas))
            for a in rel.montar(db, alvo, usuario)
        ],
    )


@router.get("/contador")
def contador(
    mes: str | None = Query(None, description="AAAA-MM (padrão: mês atual)"),
    formato: Literal["xlsx", "csv"] = "xlsx",
    aba: str | None = Query(None, description="no .csv: resumo, vendas, custos, despesas…"),
    usuario: Usuario = Depends(exigir(P.relatorio_contador)),
    db: Session = Depends(obter_db),
):
    alvo = mes_de(mes) if mes else primeiro_dia(hoje())
    todas = rel.montar(db, alvo, usuario)
    if formato == "xlsx":
        conteudo, nome = rel.xlsx(todas, alvo), rel.nome_arquivo(alvo)
    else:
        escolhida = next((a for a in todas if a.slug == (aba or "resumo")), None)
        if escolhida is None:
            raise HTTPException(status.HTTP_404_NOT_FOUND, "Aba não encontrada.")
        conteudo, nome = rel.csv_da_aba(escolhida), rel.nome_arquivo(alvo, escolhida.slug)
    return Response(
        conteudo,
        media_type=TIPOS[formato],
        headers={
            "Content-Disposition": f'attachment; filename="{nome}"',
            "Cache-Control": "private, no-store",
        },
    )
