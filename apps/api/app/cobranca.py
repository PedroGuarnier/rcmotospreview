"""Cobrança das vendas parceladas na loja: carnê no Asaas, baixa e conciliação.

Fluxo:
1. `preparar_cobranca` (dentro de `servicos.registrar_venda`, mesma transação da venda): grava
   o carnê e as parcelas aqui, sem rede. A venda nunca depende do Asaas.
2. `criar_carne` (depois do commit da venda): cria o cliente e o parcelamento no Asaas.
   Falha vira status "erro" com evento e botão de tentar de novo; sem CPF/CNPJ fica
   "pendente_dados". Repetir não duplica: a referência do carnê vai como externalReference
   e é procurada no Asaas antes de criar.
3. Webhook (`processar_webhook`) e conciliação (`conciliar`) dão baixa: o Asaas é a fonte da
   verdade sobre o que foi pago. A conciliação consulta o Asaas e corrige o que um webhook
   perdido deixou para trás.

Todo passo vira uma linha em `eventos_cobranca` (quem, quando, o quê).
"""

from __future__ import annotations

import secrets
from calendar import monthrange
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from typing import Any

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, selectinload

from app import asaas
from app.asaas import ClienteAsaas, ErroAsaas
from app.config import obter_config
from app.models import (
    PARCELA_EM_ABERTO,
    Cliente,
    Cobranca,
    Configuracao,
    EventoCobranca,
    FormaPagamento,
    Parcela,
    SituacaoParcela,
    StatusCobranca,
    StatusVenda,
    Usuario,
    Venda,
)
from app.tempo import agora, hoje

# Status de cobrança do Asaas → situação da parcela aqui.
PAGOS = {"RECEIVED", "CONFIRMED", "RECEIVED_IN_CASH", "DUNNING_RECEIVED"}
# Estorno pedido ou chargeback em andamento: o dinheiro entrou e continua contando como pago
# até o Asaas dizer REFUNDED.
PAGOS_EM_DISPUTA = {
    "REFUND_REQUESTED",
    "REFUND_IN_PROGRESS",
    "CHARGEBACK_REQUESTED",
    "CHARGEBACK_DISPUTE",
    "AWAITING_CHARGEBACK_REVERSAL",
}
VENCIDOS = {"OVERDUE", "DUNNING_REQUESTED"}
# Eventos que podem tirar uma parcela de "paga" (o resto chega fora de ordem e é ignorado).
EVENTOS_QUE_DESFAZEM = {
    "PAYMENT_RECEIVED_IN_CASH_UNDONE",
    "PAYMENT_REFUNDED",
    "PAYMENT_DELETED",
    "PAYMENT_RESTORED",
}

STATUS_ASAAS = {
    "PENDING": "Aguardando pagamento",
    "RECEIVED": "Recebida",
    "CONFIRMED": "Confirmada (saldo a liberar)",
    "OVERDUE": "Vencida",
    "REFUNDED": "Estornada",
    "RECEIVED_IN_CASH": "Recebida em dinheiro",
    "REFUND_REQUESTED": "Estorno solicitado",
    "REFUND_IN_PROGRESS": "Estorno em andamento",
    "CHARGEBACK_REQUESTED": "Chargeback",
    "CHARGEBACK_DISPUTE": "Chargeback em disputa",
    "AWAITING_CHARGEBACK_REVERSAL": "Aguardando repasse do chargeback",
    "DUNNING_REQUESTED": "Negativação solicitada",
    "DUNNING_RECEIVED": "Recebida (negativação)",
    "AWAITING_RISK_ANALYSIS": "Em análise",
}

DESCRICAO_SITUACAO = {
    SituacaoParcela.aberta: "a vencer",
    SituacaoParcela.vencida: "vencida",
    SituacaoParcela.paga: "paga",
    SituacaoParcela.estornada: "estornada",
    SituacaoParcela.cancelada: "cancelada",
}

# A conciliação continua conferindo parcelas pagas há até N dias (estorno).
DIAS_CONFERIR_PAGAS = 40

# Depois de quantas falhas seguidas o agendador para de tentar sozinho (o botão continua).
MAX_TENTATIVAS_AUTOMATICAS = 5


def _moeda(valor: Decimal) -> str:
    texto = f"{valor:,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")
    return f"R$ {texto}"


def _data(dia: date) -> str:
    return dia.strftime("%d/%m/%Y")


# ---------- eventos


def registrar(
    db: Session,
    tipo: str,
    resumo: str,
    *,
    origem: str = "sistema",
    venda_id: int | None = None,
    parcela_id: int | None = None,
    cliente_id: int | None = None,
    usuario: Usuario | None = None,
    dados: dict | None = None,
    asaas_evento_id: str | None = None,
) -> EventoCobranca:
    """Acrescenta um evento em `eventos_cobranca`. Quem agiu vem de `usuario` ou da sessão."""
    usuario = usuario or db.info.get("usuario")
    evento = EventoCobranca(
        tipo=tipo,
        origem=origem,
        resumo=resumo[:500],
        venda_id=venda_id,
        parcela_id=parcela_id,
        cliente_id=cliente_id,
        usuario_id=usuario.id if usuario else None,
        usuario_nome=usuario.nome if usuario else None,
        dados=dados,
        asaas_evento_id=asaas_evento_id,
    )
    db.add(evento)
    return evento


# ---------- 1. na venda (sem rede)


def somar_meses(dia: date, meses: int) -> date:
    """Mesmo dia nos meses seguintes; dia 31 em mês curto vira o último dia do mês."""
    total = dia.month - 1 + meses
    ano, mes = dia.year + total // 12, total % 12 + 1
    return date(ano, mes, min(dia.day, monthrange(ano, mes)[1]))


def nova_referencia() -> str:
    return f"rc-{secrets.token_hex(8)}"


def fotografar_encargos(db: Session, cobranca: Cobranca, valor_parcela: Decimal) -> str | None:
    """Copia para o carnê a multa, os juros e o desconto configurados hoje. Mudar a
    configuração depois não altera este carnê. Devolve um aviso se algo ficou de fora."""
    with db.no_autoflush:  # o carnê ainda está sendo montado
        cfg = db.get(Configuracao, 1)
    if cfg is None:
        return None
    cobranca.multa_percentual = cfg.cobranca_multa_percentual or None
    cobranca.juros_mes_percentual = cfg.cobranca_juros_mes_percentual or None
    if cfg.cobranca_desconto_tipo and cfg.cobranca_desconto_valor:
        if cfg.cobranca_desconto_tipo == "fixo" and cfg.cobranca_desconto_valor >= valor_parcela:
            return "O desconto fixo configurado não é menor que a parcela: não entrou neste carnê."
        cobranca.desconto_tipo = cfg.cobranca_desconto_tipo
        cobranca.desconto_valor = cfg.cobranca_desconto_valor
        cobranca.desconto_dias = cfg.cobranca_desconto_dias or 0
    return None


def encargos_do_carne(cobranca: Cobranca, *, com_desconto: bool = True) -> dict:
    """Campos fine/interest/discount do carnê para o Asaas: a fotografia guardada no carnê,
    não a configuração de hoje."""
    return asaas.montar_encargos(
        multa=cobranca.multa_percentual,
        juros_mes=cobranca.juros_mes_percentual,
        desconto_tipo=cobranca.desconto_tipo if com_desconto else None,
        desconto_valor=cobranca.desconto_valor if com_desconto else None,
        desconto_dias=cobranca.desconto_dias,
    )


def percentual_texto(valor: Decimal) -> str:
    return f"{valor.normalize():f}".replace(".", ",") + "%"


def descrever_encargos(cobranca: Cobranca) -> str | None:
    """'multa de 2% e juros de 1% ao mês' (None se o carnê não tem encargos)."""
    partes = []
    if cobranca.multa_percentual:
        partes.append(f"multa de {percentual_texto(cobranca.multa_percentual)}")
    if cobranca.juros_mes_percentual:
        partes.append(f"juros de {percentual_texto(cobranca.juros_mes_percentual)} ao mês")
    return " e ".join(partes) or None


def preparar_cobranca(db: Session, venda: Venda) -> Cobranca | None:
    """Venda parcelada na loja: grava o carnê e as parcelas (o Asaas vem depois do commit)."""
    if venda.forma != FormaPagamento.parcelado_loja:
        return None
    assert venda.numero_parcelas and venda.valor_parcela and venda.primeiro_vencimento
    sem_documento = not venda.cliente.cpf_cnpj
    cobranca = Cobranca(
        venda=venda,
        referencia=nova_referencia(),
        status=StatusCobranca.pendente_dados if sem_documento else StatusCobranca.aguardando,
    )
    aviso_encargos = fotografar_encargos(db, cobranca, venda.valor_parcela)
    for numero in range(1, venda.numero_parcelas + 1):
        cobranca.parcelas.append(
            Parcela(
                venda=venda,
                numero=numero,
                vencimento=somar_meses(venda.primeiro_vencimento, numero - 1),
                valor=venda.valor_parcela,
                situacao=SituacaoParcela.aberta,
            )
        )
    db.add(cobranca)
    db.flush()
    resumo = (
        f"Venda parcelada: {venda.numero_parcelas}× {_moeda(venda.valor_parcela)}, "
        f"1º vencimento em {_data(venda.primeiro_vencimento)}."
    )
    encargos = descrever_encargos(cobranca)
    if encargos:
        resumo += f" Após o vencimento: {encargos}."
    if cobranca.desconto_tipo:
        resumo += " Com desconto por pagamento antecipado."
    if aviso_encargos:
        resumo += f" {aviso_encargos}"
    if sem_documento:
        resumo += " Falta o CPF/CNPJ do comprador para criar o carnê no Asaas."
    registrar(db, "venda_parcelada", resumo, venda_id=venda.id, cliente_id=venda.cliente_id)
    return cobranca


# ---------- 2. carnê no Asaas


def _carregar(db: Session, venda_id: int, travar: bool = False) -> Cobranca | None:
    consulta = (
        select(Cobranca)
        .where(Cobranca.venda_id == venda_id)
        .options(
            selectinload(Cobranca.parcelas),
            selectinload(Cobranca.venda).selectinload(Venda.cliente),
            selectinload(Cobranca.venda).selectinload(Venda.veiculo),
        )
    )
    if travar:
        consulta = consulta.with_for_update(of=Cobranca)
    return db.scalar(consulta)


def endereco_asaas(cliente: Cliente) -> dict[str, str]:
    """Endereço do comprador nos campos do Asaas (só o que estiver preenchido)."""
    campos = {
        "postalCode": cliente.cep,
        "address": cliente.logradouro,
        "addressNumber": cliente.numero,
        "complement": cliente.complemento,
        "province": cliente.bairro,
    }
    return {chave: valor for chave, valor in campos.items() if valor}


def _atualizar_endereco(db: Session, cli: ClienteAsaas, cliente: Cliente, venda_id: int) -> None:
    """Cliente que já estava no Asaas: leva o endereço que a loja tem hoje (completado na venda).
    Falha aqui não impede o carnê: fica registrada e o carnê segue."""
    endereco = endereco_asaas(cliente)
    if not endereco or not cliente.asaas_id:
        return
    try:
        cli.atualizar_endereco(cliente.asaas_id, endereco)
    except ErroAsaas as exc:
        registrar(
            db,
            "cliente_asaas",
            f"Não foi possível atualizar o endereço no Asaas: {exc}",
            venda_id=venda_id,
            cliente_id=cliente.id,
        )


def _cliente_no_asaas(db: Session, cli: ClienteAsaas, cliente: Cliente, venda_id: int) -> str:
    if cliente.asaas_id:
        _atualizar_endereco(db, cli, cliente, venda_id)
        return cliente.asaas_id
    assert cliente.cpf_cnpj
    existente = cli.buscar_cliente_por_documento(cliente.cpf_cnpj)
    if existente:
        cliente.asaas_id = existente["id"]
        registrar(
            db,
            "cliente_asaas",
            f"Cliente já existia no Asaas ({existente['id']}): cadastro reaproveitado.",
            venda_id=venda_id,
            cliente_id=cliente.id,
        )
        _atualizar_endereco(db, cli, cliente, venda_id)
        return cliente.asaas_id
    novo = cli.criar_cliente(
        nome=cliente.nome,
        cpf_cnpj=cliente.cpf_cnpj,
        email=cliente.email,
        celular=cliente.telefone if cliente.telefone and len(cliente.telefone) == 11 else None,
        referencia=f"rcmotos-cliente-{cliente.id}",
        avisos_do_asaas=obter_config().asaas_avisos_do_asaas,
        endereco=endereco_asaas(cliente),
    )
    cliente.asaas_id = novo["id"]
    registrar(
        db,
        "cliente_asaas",
        f"Cliente criado no Asaas ({novo['id']}).",
        venda_id=venda_id,
        cliente_id=cliente.id,
    )
    return cliente.asaas_id


def _numero_da_cobranca(pagamento: dict, posicao: int) -> int:
    return int(pagamento.get("installmentNumber") or posicao)


def _ligar_parcelas(db: Session, cobranca: Cobranca, pagamentos: list[dict]) -> None:
    """Liga cada cobrança do Asaas à parcela de mesmo número e copia o que o Asaas diz."""
    ordenados = sorted(
        (p for p in pagamentos if not p.get("deleted")),
        key=lambda p: (p.get("installmentNumber") or 0, p.get("dueDate") or ""),
    )
    por_numero = {p.numero: p for p in cobranca.parcelas}
    for posicao, pagamento in enumerate(ordenados, start=1):
        numero = _numero_da_cobranca(pagamento, posicao)
        parcela = por_numero.get(numero)
        if parcela is None:
            parcela = Parcela(
                venda_id=cobranca.venda_id,
                numero=numero,
                vencimento=date.fromisoformat(pagamento["dueDate"]),
                valor=Decimal(str(pagamento["value"])),
            )
            cobranca.parcelas.append(parcela)
        aplicar_pagamento(parcela, pagamento)


def criar_carne(
    db: Session,
    venda_id: int,
    *,
    usuario: Usuario | None = None,
    origem: str = "sistema",
) -> Cobranca | None:
    """Cria (ou encontra) o carnê da venda no Asaas. Nunca levanta erro do Asaas: grava o
    estado ("erro", "pendente_dados" ou "criada") e o evento, e faz commit."""
    cobranca = _carregar(db, venda_id, travar=True)
    if cobranca is None or cobranca.ilustrativa:
        db.rollback()
        return cobranca
    if cobranca.status in (StatusCobranca.criada, StatusCobranca.cancelada):
        db.rollback()  # já criada: repetir não faz nada (idempotente)
        return cobranca
    venda = cobranca.venda
    cliente = venda.cliente
    if venda.status != StatusVenda.ativa:
        db.rollback()
        return cobranca
    if not cliente.cpf_cnpj:
        cobranca.status = StatusCobranca.pendente_dados
        db.commit()
        return cobranca

    cobranca.tentativas += 1
    cobranca.tentou_em = datetime.now(UTC)
    try:
        with asaas.cliente() as cli:
            cobranca.asaas_cliente_id = _cliente_no_asaas(db, cli, cliente, venda.id)
            # Idempotência: uma tentativa anterior pode ter criado e não recebido a resposta.
            existentes = [
                p for p in cli.cobrancas_da_referencia(cobranca.referencia) if not p.get("deleted")
            ]
            reaproveitou = bool(existentes)
            if not existentes:
                descricao = f"RC Motos — venda nº {venda.id}: {venda.veiculo.descricao}"
                parcelas = sorted(cobranca.parcelas, key=lambda p: p.numero)
                if len(parcelas) == 1:
                    existentes = [
                        cli.criar_cobranca(
                            cliente=cobranca.asaas_cliente_id,
                            valor=parcelas[0].valor,
                            vencimento=parcelas[0].vencimento,
                            descricao=descricao,
                            referencia=cobranca.referencia,
                            encargos=encargos_do_carne(cobranca),
                        )
                    ]
                else:
                    parcelamento = cli.criar_parcelamento(
                        cliente=cobranca.asaas_cliente_id,
                        parcelas=len(parcelas),
                        valor_parcela=parcelas[0].valor,
                        primeiro_vencimento=parcelas[0].vencimento,
                        descricao=descricao,
                        referencia=cobranca.referencia,
                        encargos=encargos_do_carne(cobranca),
                    )
                    cobranca.asaas_parcelamento_id = parcelamento["id"]
                    existentes = cli.cobrancas_do_parcelamento(parcelamento["id"])
            if cobranca.asaas_parcelamento_id is None:
                cobranca.asaas_parcelamento_id = next(
                    (p["installment"] for p in existentes if p.get("installment")), None
                )
            if not existentes:
                raise ErroAsaas("O Asaas não devolveu as cobranças do carnê.")
            _ligar_parcelas(db, cobranca, existentes)
    except ErroAsaas as erro:
        cobranca.status = StatusCobranca.erro
        cobranca.ultimo_erro = erro.mensagem[:500]
        registrar(
            db,
            "erro_integracao",
            f"Erro ao criar o carnê no Asaas: {erro.mensagem}",
            origem=origem,
            usuario=usuario,
            venda_id=venda.id,
            cliente_id=cliente.id,
            dados={"status_http": erro.status, "resposta": erro.corpo},
        )
        db.commit()
        return cobranca

    cobranca.status = StatusCobranca.criada
    cobranca.ultimo_erro = None
    ids = [p.asaas_id for p in sorted(cobranca.parcelas, key=lambda p: p.numero)]
    registrar(
        db,
        "carne_criado",
        (
            f"Carnê {'encontrado' if reaproveitou else 'criado'} no Asaas: "
            f"{len(ids)} {'cobrança' if len(ids) == 1 else 'cobranças'}"
            + (
                f" (parcelamento {cobranca.asaas_parcelamento_id})."
                if cobranca.asaas_parcelamento_id
                else "."
            )
        ),
        origem=origem,
        usuario=usuario,
        venda_id=venda.id,
        cliente_id=cliente.id,
        dados={
            "parcelamento": cobranca.asaas_parcelamento_id,
            "cobrancas": ids,
            "encargos": encargos_do_carne(cobranca) or None,
        },
    )
    db.commit()
    return cobranca


def criar_carnes_pendentes(db: Session) -> int:
    """Agendador: tenta de novo os carnês que ficaram por criar (processo interrompido ou
    falha passageira do Asaas), com no máximo MAX_TENTATIVAS_AUTOMATICAS tentativas."""
    if not asaas.configurado():
        return 0
    ids = db.scalars(
        select(Cobranca.venda_id)
        .join(Cobranca.venda)
        .where(
            Venda.status == StatusVenda.ativa,
            Cobranca.ilustrativa.is_(False),
            Cobranca.status.in_([StatusCobranca.aguardando, StatusCobranca.erro]),
            Cobranca.tentativas < MAX_TENTATIVAS_AUTOMATICAS,
        )
    ).all()
    db.rollback()
    for venda_id in ids:
        criar_carne(db, venda_id, origem="sistema")
    return len(ids)


# ---------- 3. baixa: webhook e conciliação


def situacao_do_asaas(pagamento: dict) -> SituacaoParcela:
    if pagamento.get("deleted"):
        return SituacaoParcela.cancelada
    status = pagamento.get("status")
    if status in PAGOS or status in PAGOS_EM_DISPUTA:
        return SituacaoParcela.paga
    if status == "REFUNDED":
        return SituacaoParcela.estornada
    if status in VENCIDOS:
        return SituacaoParcela.vencida
    return SituacaoParcela.aberta


def _data_asaas(valor: Any) -> date | None:
    if not valor:
        return None
    try:
        return date.fromisoformat(str(valor)[:10])
    except ValueError:
        return None


def _dinheiro(valor: Any) -> Decimal | None:
    if valor is None:
        return None
    return Decimal(str(valor)).quantize(Decimal("0.01"))


def aplicar_pagamento(parcela: Parcela, pagamento: dict, evento: str | None = None) -> dict:
    """Copia para a parcela o que o Asaas diz da cobrança. Devolve o que mudou
    ({campo: {de, para}}). Vindo de webhook (`evento`), uma parcela paga só volta a ficar em
    aberto com um evento que desfaz o pagamento: eventos fora de ordem não a "despagam"."""
    nova = situacao_do_asaas(pagamento)
    if (
        evento is not None
        and parcela.situacao == SituacaoParcela.paga
        and nova in PARCELA_EM_ABERTO
        and evento not in EVENTOS_QUE_DESFAZEM
    ):
        nova = parcela.situacao
    valor_original = _dinheiro(pagamento.get("originalValue") or pagamento.get("value"))
    pago = nova == SituacaoParcela.paga
    campos = {
        "asaas_id": pagamento.get("id") or parcela.asaas_id,
        "asaas_status": pagamento.get("status") or parcela.asaas_status,
        "situacao": nova,
        "vencimento": _data_asaas(pagamento.get("dueDate")) or parcela.vencimento,
        "valor": valor_original or parcela.valor,
        "link_fatura": pagamento.get("invoiceUrl") or parcela.link_fatura,
        "link_boleto": pagamento.get("bankSlipUrl") or parcela.link_boleto,
        "valor_pago": _dinheiro(pagamento.get("value")) if pago else None,
        "pago_em": (
            _data_asaas(
                pagamento.get("paymentDate")
                or pagamento.get("clientPaymentDate")
                or pagamento.get("confirmedDate")
            )
            or (parcela.pago_em or hoje())
            if pago
            else None
        ),
    }
    mudou = {}
    for campo, valor in campos.items():
        antes = getattr(parcela, campo)
        if antes != valor:
            mudou[campo] = {"de": _texto(antes), "para": _texto(valor)}
            setattr(parcela, campo, valor)
    # Juros e multa calculados pelo Asaas (sobem todo dia na parcela vencida): guardados sem
    # virar "mudança" no histórico. Paga ou cancelada, deixam de valer.
    if nova not in PARCELA_EM_ABERTO:
        parcela.valor_encargos = None
    elif "interestValue" in pagamento:
        parcela.valor_encargos = _dinheiro(pagamento.get("interestValue")) or None
    if "vencimento" in mudou or "valor" in mudou:
        parcela.pix_copia_cola = None  # o Pix muda junto com valor/vencimento
        parcela.pix_atualizado_em = None
    return mudou


def _texto(valor: Any) -> Any:
    if isinstance(valor, Decimal):
        return str(valor)
    if isinstance(valor, date):
        return valor.isoformat()
    if isinstance(valor, SituacaoParcela):
        return valor.value
    return valor


def numero_e_total(parcela: Parcela) -> tuple[str, str]:
    """("2", "10") na parcela do carnê; ("1", "4 do acordo") na parcela de um acordo."""
    acordo = parcela.acordo if parcela.acordo_id else None
    if acordo is not None:
        return str(parcela.acordo_numero), f"{acordo.total_pagamentos} do acordo"
    cobranca = parcela.cobranca
    total = sum(1 for p in cobranca.parcelas if p.acordo_id is None) if cobranca else 0
    return str(parcela.numero), str(total or "?")


def rotulo_parcela(parcela: Parcela) -> str:
    numero, total = numero_e_total(parcela)
    return f"Parcela {numero}/{total}"


def _resumo_mudanca(parcela: Parcela, mudou: dict) -> tuple[str, str] | None:
    """(tipo, frase) do evento para uma mudança de situação; None se não mudou."""
    if "situacao" not in mudou:
        return None
    nova = parcela.situacao
    nome = rotulo_parcela(parcela)
    if nova == SituacaoParcela.paga:
        status = STATUS_ASAAS.get(parcela.asaas_status or "", parcela.asaas_status)
        return (
            "pagamento",
            f"{nome} paga: {_moeda(parcela.valor_pago or parcela.valor)} em "
            f"{_data(parcela.pago_em or hoje())} ({status}).",
        )
    if nova == SituacaoParcela.vencida:
        return "vencimento", f"{nome} venceu sem pagamento ({_data(parcela.vencimento)})."
    if nova == SituacaoParcela.estornada:
        return "estorno", f"{nome} estornada no Asaas."
    if nova == SituacaoParcela.cancelada:
        return "parcela_cancelada", f"{nome} removida no Asaas."
    return "parcela_reaberta", f"{nome} voltou a ficar em aberto no Asaas."


def _parcela_do_pagamento(db: Session, pagamento: dict) -> Parcela | None:
    if pagamento.get("id"):
        parcela = db.scalar(select(Parcela).where(Parcela.asaas_id == pagamento["id"]))
        if parcela is not None:
            return parcela
    referencia = pagamento.get("externalReference")
    if not referencia:
        return None
    cobranca = db.scalar(select(Cobranca).where(Cobranca.referencia == referencia))
    if cobranca is None:
        return None
    numero = int(pagamento.get("installmentNumber") or 1)
    return next((p for p in cobranca.parcelas if p.numero == numero), None)


def processar_webhook(db: Session, corpo: dict) -> str:
    """Guarda o evento bruto e dá a baixa. Devolve "ok", "duplicado" ou "ignorado".

    O evento é gravado primeiro (com o id do Asaas como chave única) e confirmado; o mesmo
    evento entregue de novo é reconhecido pela chave e não repete nada.
    """
    evento_id = str(corpo.get("id") or "")[:150]
    tipo_evento = str(corpo.get("event") or "")
    pagamento = corpo.get("payment") if isinstance(corpo.get("payment"), dict) else None
    try:
        with db.begin_nested():
            bruto = registrar(
                db,
                "webhook",
                f"Webhook do Asaas: {tipo_evento or 'sem tipo'}"
                + (f" (cobrança {pagamento.get('id')})" if pagamento else ""),
                origem="asaas",
                dados=corpo,
                asaas_evento_id=evento_id or None,
            )
            db.flush()
    except IntegrityError:
        db.rollback()
        return "duplicado"
    if not pagamento or not tipo_evento.startswith("PAYMENT_"):
        db.commit()
        return "ignorado"
    parcela = _parcela_do_pagamento(db, pagamento)
    if parcela is None:
        bruto.resumo = (bruto.resumo + " — cobrança não encontrada aqui (a conciliação confere).")[
            :500
        ]
        db.commit()
        return "ignorado"
    bruto.venda_id = parcela.venda_id
    bruto.parcela_id = parcela.id
    mudou = aplicar_pagamento(parcela, pagamento, evento=tipo_evento)
    mudanca = _resumo_mudanca(parcela, mudou)
    if mudanca:
        registrar(
            db,
            mudanca[0],
            mudanca[1],
            origem="asaas",
            venda_id=parcela.venda_id,
            parcela_id=parcela.id,
            dados={"evento": tipo_evento, "mudou": mudou},
        )
        if parcela.acordo_id:
            from app import acordos  # evita import circular

            db.flush()
            acordos.conferir_quitacao(db, parcela.acordo_id, origem="asaas")
    db.commit()
    return "ok"


def conciliar(
    db: Session, venda_ids: list[int] | None = None, *, usuario: Usuario | None = None
) -> dict:
    """Consulta o Asaas e corrige as parcelas daqui. Devolve um resumo
    {"carnes": n, "corrigidas": n, "erros": [frases]}.

    Confere os carnês criados com parcela em aberto ou paga há pouco. Uma chamada por carnê.
    """
    consulta = (
        select(Cobranca.venda_id)
        .where(Cobranca.status == StatusCobranca.criada, Cobranca.ilustrativa.is_(False))
        .order_by(Cobranca.venda_id)
    )
    if venda_ids is not None:
        consulta = consulta.where(Cobranca.venda_id.in_(venda_ids))
    else:
        # Em aberto, ou paga há pouco (pega estorno). Carnê quitado há tempo não gasta chamada.
        com_aberta = select(Parcela.cobranca_id).where(
            Parcela.situacao.in_(PARCELA_EM_ABERTO)
            | (Parcela.pago_em >= hoje() - timedelta(days=DIAS_CONFERIR_PAGAS))
        )
        consulta = consulta.where(Cobranca.id.in_(com_aberta))
    ids = db.scalars(consulta).all()
    db.rollback()
    resultado: dict = {"carnes": 0, "corrigidas": 0, "erros": []}
    if not ids:
        return resultado
    try:
        cli = asaas.cliente()
    except ErroAsaas as erro:
        resultado["erros"].append(erro.mensagem)
        return resultado
    with cli:
        for venda_id in ids:
            cobranca = _carregar(db, venda_id, travar=True)
            if cobranca is None:
                continue
            # Cobranças avulsas importadas do Asaas não têm parcelamento nem a referência do
            # sistema: confere uma a uma (só as que importam), e o resto fica como está.
            avulsas_importadas = cobranca.venda.importada and not cobranca.asaas_parcelamento_id
            try:
                if cobranca.asaas_parcelamento_id:
                    pagamentos = cli.cobrancas_do_parcelamento(cobranca.asaas_parcelamento_id)
                elif avulsas_importadas:
                    pagamentos = _avulsas_importadas(cli, cobranca)
                else:
                    pagamentos = cli.cobrancas_da_referencia(cobranca.referencia)
            except ErroAsaas as erro:
                db.rollback()
                resultado["erros"].append(f"Venda nº {venda_id}: {erro.mensagem}")
                registrar(
                    db,
                    "erro_integracao",
                    f"Conciliação: {erro.mensagem}",
                    origem="conciliacao",
                    venda_id=venda_id,
                    usuario=usuario,
                )
                db.commit()
                continue
            resultado["carnes"] += 1
            por_id = {p.get("id"): p for p in pagamentos}
            acordos_mexidos: set[int] = set()
            for parcela in cobranca.parcelas:
                pagamento = por_id.get(parcela.asaas_id)
                if pagamento is None and avulsas_importadas:
                    continue  # não conferida agora (quitada há tempo ou cancelada)
                if pagamento is None and parcela.acordo_id and parcela.asaas_id:
                    # Cobrança de acordo: avulsa, fora do parcelamento do carnê.
                    if parcela.situacao == SituacaoParcela.cancelada:
                        continue
                    try:
                        pagamento = cli.obter_cobranca(parcela.asaas_id)
                    except ErroAsaas as erro:
                        if erro.status != 404:
                            resultado["erros"].append(f"Venda nº {venda_id}: {erro.mensagem}")
                            continue
                        pagamento = {"id": parcela.asaas_id, "deleted": True}
                if pagamento is None:
                    # Some da listagem quando é removida no Asaas.
                    if parcela.asaas_id and parcela.situacao != SituacaoParcela.cancelada:
                        pagamento = {"id": parcela.asaas_id, "deleted": True}
                    else:
                        continue
                mudou = aplicar_pagamento(parcela, pagamento)
                if not mudou:
                    continue
                resultado["corrigidas"] += 1
                if parcela.acordo_id:
                    acordos_mexidos.add(parcela.acordo_id)
                mudanca = _resumo_mudanca(parcela, mudou)
                registrar(
                    db,
                    mudanca[0] if mudanca else "conciliacao",
                    "Conciliação com o Asaas: "
                    + (mudanca[1] if mudanca else f"parcela {parcela.numero} atualizada."),
                    origem="conciliacao",
                    venda_id=venda_id,
                    parcela_id=parcela.id,
                    usuario=usuario,
                    dados={"mudou": mudou},
                )
            if acordos_mexidos:
                from app import acordos  # evita import circular

                db.flush()
                for acordo_id in sorted(acordos_mexidos):
                    acordos.conferir_quitacao(db, acordo_id, origem="conciliacao")
            db.commit()
    return resultado


def _avulsas_importadas(cli: ClienteAsaas, cobranca: Cobranca) -> list[dict]:
    """As cobranças avulsas de uma venda importada que valem conferir (em aberto ou pagas há
    pouco), uma chamada cada. A que sumiu do Asaas (404) volta como excluída."""
    recente = hoje() - timedelta(days=DIAS_CONFERIR_PAGAS)
    pagamentos = []
    for parcela in cobranca.parcelas:
        if not parcela.asaas_id or parcela.situacao == SituacaoParcela.cancelada:
            continue
        if parcela.situacao not in PARCELA_EM_ABERTO and not (
            parcela.pago_em and parcela.pago_em >= recente
        ):
            continue
        try:
            pagamentos.append(cli.obter_cobranca(parcela.asaas_id))
        except ErroAsaas as erro:
            if erro.status != 404:
                raise
            pagamentos.append({"id": parcela.asaas_id, "deleted": True})
    return pagamentos


# ---------- Pix e boleto


def obter_pix(db: Session, parcela: Parcela, cli: ClienteAsaas | None = None) -> str:
    """Pix copia e cola da parcela. Guardado por um dia (o QR code do Asaas é dinâmico e pode
    expirar no mesmo dia em conta sem chave Pix). Levanta ErroAsaas."""
    cobranca = parcela.cobranca
    if cobranca.ilustrativa:
        return "PIX-ILUSTRATIVO-SEED-DEMO"
    if not parcela.asaas_id:
        raise ErroAsaas("Esta parcela ainda não tem cobrança no Asaas.")
    if (
        parcela.pix_copia_cola
        and parcela.pix_atualizado_em
        and parcela.pix_atualizado_em.astimezone(agora().tzinfo).date() == hoje()
    ):
        return parcela.pix_copia_cola
    if cli is None:
        with asaas.cliente() as novo:
            pix = novo.pix(parcela.asaas_id)
    else:
        pix = cli.pix(parcela.asaas_id)
    parcela.pix_copia_cola = pix.copia_e_cola
    parcela.pix_atualizado_em = datetime.now(UTC)
    return pix.copia_e_cola


# ---------- cancelamento da venda


def cancelar_cobranca(db: Session, venda: Venda) -> None:
    """Na mesma transação do cancelamento da venda: encerra o carnê e as parcelas em aberto.
    Recusa se já houver parcela paga (o estorno é feito no Asaas antes)."""
    cobranca = venda.cobranca
    if cobranca is None or cobranca.status == StatusCobranca.cancelada:
        return
    if any(p.situacao == SituacaoParcela.paga for p in cobranca.parcelas):
        from app.servicos import erro  # evita import circular

        raise erro(
            409,
            "Esta venda tem parcela paga no Asaas. Estorne no Asaas antes de cancelar a venda.",
        )
    precisa_asaas = cobranca.status == StatusCobranca.criada and not cobranca.ilustrativa
    cobranca.status = StatusCobranca.cancelada
    for parcela in cobranca.parcelas:
        if parcela.em_aberto:
            parcela.situacao = SituacaoParcela.cancelada
    from app import acordos  # evita import circular

    acordos.encerrar_por_cancelamento_da_venda(db, cobranca)
    registrar(
        db,
        "cobranca_cancelada",
        "Venda cancelada: carnê encerrado"
        + (" (cancelando as cobranças no Asaas)." if precisa_asaas else "."),
        venda_id=venda.id,
        cliente_id=venda.cliente_id,
    )


def cancelar_no_asaas(db: Session, venda_id: int) -> str | None:
    """Depois do commit do cancelamento: cancela no Asaas as cobranças em aberto. Devolve uma
    frase de aviso se não conseguiu (a equipe cancela no Asaas pela tela de lá)."""
    cobranca = _carregar(db, venda_id)
    if cobranca is None or cobranca.ilustrativa or not any(p.asaas_id for p in cobranca.parcelas):
        return None
    try:
        with asaas.cliente() as cli:
            if cobranca.asaas_parcelamento_id:
                cli.cancelar_parcelas_do_parcelamento(cobranca.asaas_parcelamento_id)
            for parcela in cobranca.parcelas:
                # Cobrança avulsa (carnê de 1x) e as cobranças de acordo, fora do parcelamento
                avulsa = parcela.acordo_id or not cobranca.asaas_parcelamento_id
                if (
                    avulsa
                    and parcela.asaas_id
                    and parcela.situacao == SituacaoParcela.cancelada
                    and not parcela.renegociada_acordo_id  # já removida ao fechar o acordo
                ):
                    cli.remover_cobranca(parcela.asaas_id)
    except ErroAsaas as erro:
        aviso = (
            f"A venda foi cancelada, mas as cobranças continuam no Asaas ({erro.mensagem}). "
            "Cancele por lá."
        )
        registrar(db, "erro_integracao", aviso, venda_id=venda_id, dados={"resposta": erro.corpo})
        db.commit()
        return aviso
    registrar(
        db, "cobranca_cancelada", "Cobranças em aberto canceladas no Asaas.", venda_id=venda_id
    )
    db.commit()
    return None
