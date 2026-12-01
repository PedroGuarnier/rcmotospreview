"""Rota sem login do site: "Me avise quando chegar".

A pessoa deixa nome, WhatsApp e o que procura, com consentimento explícito (LGPD); vira um
interessado com origem "site", sem responsável e com retorno marcado para hoje. A resposta é só
"recebido": nada do estoque, de outros interessados ou se o número já existia sai daqui.

Contra abuso: limite por conexão (em memória, sem gravar IP, como o resto de /publico) e um
campo-armadilha (`site`) escondido no formulário — preenchido, a resposta é a mesma, mas nada é
gravado. O mesmo WhatsApp com pedido em aberto não duplica: o pedido novo vira anotação.
"""

import time
from collections import deque
from datetime import UTC, datetime

from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app import interessados, schemas
from app.db import obter_db
from app.models import (
    INTERESSADO_ATIVO,
    Interessado,
    OrigemInteressado,
    Situacao,
    SituacaoInteressado,
    Veiculo,
)
from app.rotas.publico import _limitar
from app.tempo import hoje

router = APIRouter(prefix="/publico", tags=["site público"])

LIMITE_POR_MINUTO = 5
# Teto da loja inteira (todas as conexões somadas): o limite por conexão confia no endereço
# repassado pelo proxy, e quem troca esse cabeçalho a cada pedido não pode encher o cadastro.
LIMITE_GERAL_POR_MINUTO = 30
_JANELA_SEGUNDOS = 60.0
_pedidos_recentes: deque[float] = deque()


def _limitar_geral() -> None:
    agora = time.monotonic()
    while _pedidos_recentes and agora - _pedidos_recentes[0] > _JANELA_SEGUNDOS:
        _pedidos_recentes.popleft()
    if len(_pedidos_recentes) >= LIMITE_GERAL_POR_MINUTO:
        raise HTTPException(
            status.HTTP_429_TOO_MANY_REQUESTS,
            "Muitos pedidos agora. Tente de novo em um minuto.",
        )
    _pedidos_recentes.append(agora)


# O texto que a pessoa marcou no site (guardado com o pedido, como prova do consentimento).
TEXTO_CONSENTIMENTO = (
    "Concordo que a RC Motos guarde meu nome, meu WhatsApp e o que procuro para me avisar "
    "quando chegar um veículo assim, como explica a política de privacidade."
)


def _interesse(db: Session, dados: schemas.AviseMe) -> tuple[dict, str]:
    """Critérios tirados do texto e, no anúncio, do veículo que a pessoa via."""
    campos = interessados.interpretar_procura(dados.procura)
    origem = ""
    if dados.veiculo_id is not None:
        veiculo = db.scalar(
            select(Veiculo).where(
                Veiculo.id == dados.veiculo_id, Veiculo.situacao == Situacao.a_venda
            )
        )
        if veiculo is not None:
            nome = f"{veiculo.marca} {veiculo.modelo}" + (
                f" {veiculo.ano_modelo}" if veiculo.ano_modelo else ""
            )
            origem = f" (pediu no anúncio: {nome})"
            # "quero algo parecido": mesmo tipo, marca e família do modelo, se o texto não disse
            campos.setdefault("tipo", veiculo.tipo)
            if "marcas" not in campos and "modelos" not in campos:
                campos["marcas"] = [veiculo.marca]
                familia = veiculo.modelo.split()[0] if veiculo.modelo.split() else ""
                if familia:
                    campos["modelos"] = [familia]
    if dados.tipo is not None:
        campos["tipo"] = dados.tipo
    return campos, f"Pelo site: “{dados.procura}”{origem}"


@router.post("/avise-me", response_model=schemas.AviseMeOut)
def avise_me(dados: schemas.AviseMe, request: Request, db: Session = Depends(obter_db)):
    _limitar(
        request,
        "avise-me",
        LIMITE_POR_MINUTO,
        "Muitos pedidos seguidos. Tente de novo em um minuto.",
    )
    _limitar_geral()
    if dados.site.strip():
        return schemas.AviseMeOut()  # robô: a mesma resposta, nada gravado
    db.info["usuario"] = None  # quem cria é o site (no histórico, sem usuário)
    agora = datetime.now(UTC)
    campos, texto = _interesse(db, dados)
    existente = db.scalar(
        select(Interessado)
        .where(
            Interessado.telefone == dados.whatsapp,
            Interessado.situacao.in_(INTERESSADO_ATIVO),
        )
        .order_by(Interessado.id.desc())
        .limit(1)
    )
    if existente is not None:
        interessados.anotar(db, existente, f"Pediu de novo. {texto}")
        existente.consentimento_em = agora
        existente.consentimento_texto = TEXTO_CONSENTIMENTO
        if existente.proximo_contato is None or existente.proximo_contato > hoje():
            existente.proximo_contato = hoje()
    else:
        novo = Interessado(
            nome=dados.nome,
            telefone=dados.whatsapp,
            origem=OrigemInteressado.site,
            situacao=SituacaoInteressado.novo,
            responsavel_id=None,
            proximo_contato=hoje(),
            observacao=texto,
            consentimento_em=agora,
            consentimento_texto=TEXTO_CONSENTIMENTO,
            **campos,
        )
        db.add(novo)
    db.commit()
    return schemas.AviseMeOut()
