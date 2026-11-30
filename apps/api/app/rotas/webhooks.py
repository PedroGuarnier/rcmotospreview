"""Webhooks de fora (sem login). Hoje só o do Asaas.

Cadastre no Asaas (Integrações > Webhooks) a URL https://<sistema>/api/webhooks/asaas, com o
mesmo token de ASAAS_WEBHOOK_TOKEN no campo "Token de autenticação" e os eventos de cobrança.
"""

import hmac
import json

from fastapi import APIRouter, Depends, HTTPException, Request, status
from fastapi.concurrency import run_in_threadpool
from sqlalchemy.orm import Session

from app import cobranca
from app.config import obter_config
from app.db import obter_db

router = APIRouter(prefix="/webhooks", tags=["webhooks"])

TAMANHO_MAXIMO = 256 * 1024


@router.post("/asaas")
async def asaas(request: Request, db: Session = Depends(obter_db)) -> dict:
    """Recebe o evento do Asaas, guarda o corpo bruto em `eventos_cobranca` e dá a baixa.

    Responde rápido (só banco local, sem chamar ninguém). O mesmo evento entregue de novo
    é reconhecido pelo id e ignorado. 401 com token ausente ou errado.
    """
    esperado = obter_config().asaas_webhook_token
    recebido = request.headers.get("asaas-access-token", "")
    # Comparação em tempo constante; sem token configurado, nada é aceito.
    if not esperado or not hmac.compare_digest(recebido.encode(), esperado.encode()):
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Token do webhook inválido.")
    corpo_bruto = await request.body()
    if len(corpo_bruto) > TAMANHO_MAXIMO:
        raise HTTPException(status.HTTP_413_REQUEST_ENTITY_TOO_LARGE, "Evento grande demais.")
    try:
        corpo = json.loads(corpo_bruto)
    except ValueError as exc:
        raise HTTPException(400, "Corpo do webhook não é JSON.") from exc
    if not isinstance(corpo, dict) or not corpo.get("id") or not corpo.get("event"):
        raise HTTPException(400, "Evento sem id ou sem tipo.")
    resultado = await run_in_threadpool(cobranca.processar_webhook, db, corpo)
    return {"recebido": True, "resultado": resultado}
