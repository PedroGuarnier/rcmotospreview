"""Renegociação das parcelas de um carnê (acordo), conforme a política do dono.

Serviços (também as tools do agente de cobrança no WhatsApp, quando ele existir):
- `simular_acordo`: calcula as parcelas novas de uma proposta e diz se está dentro da alçada.
- `criar_acordo`: proposta dentro da alçada (ou feita pelo dono) fica aguardando o aceite.
- `propor_ao_responsavel`: proposta vira card para o dono aprovar, contrapropor ou recusar.
- `registrar_acordo`: grava o aceite do cliente ("ACEITO") e efetiva o acordo no Asaas.

Regras:
- O desconto é só sobre juros e multa, nunca sobre o principal (regra dura, não de alçada).
- Juros e multa da parcela vêm do Asaas (`valor_encargos`). Se o Asaas ainda não informou,
  o simulador estima pelas regras do carnê (multa + juros pro rata) e diz que é estimativa.
- Efetivar: grava o aceite no banco (commit) e só então chama o Asaas: confere as parcelas
  originais (nenhuma pode ter sido paga), cancela as que entram no acordo e cria as novas
  (cada uma com externalReference `<referencia>-<n>`, procurada antes de criar: repetir não
  duplica). Só no fim grava as parcelas novas. Falha vira status "erro" com "tentar de novo".
- Enquanto negocia, a régua das parcelas que entram no acordo pausa (`regua.motivo_pausa`).
  Com o acordo ativo, as parcelas do acordo recebem só os lembretes até o vencimento; vencida
  há N dias (política), o acordo quebra e a régua volta sobre elas.

Todo passo vira linha em `eventos_cobranca`.
"""

from __future__ import annotations

import secrets
import unicodedata
from datetime import UTC, date, datetime, timedelta
from decimal import ROUND_DOWN, ROUND_HALF_UP, Decimal

from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from app import asaas, schemas
from app.asaas import ErroAsaas
from app.cobranca import (
    _moeda,
    aplicar_pagamento,
    encargos_do_carne,
    registrar,
    rotulo_parcela,
    situacao_do_asaas,
    somar_meses,
)
from app.models import (
    ACORDO_EFETIVADO,
    ACORDO_EM_NEGOCIACAO,
    Acordo,
    Cobranca,
    Configuracao,
    Parcela,
    SituacaoParcela,
    StatusAcordo,
    StatusCobranca,
    StatusVenda,
    Usuario,
    Venda,
)
from app.permissoes import P, pode
from app.tempo import agora

CENTAVO = Decimal("0.01")
ZERO = Decimal("0.00")
VALOR_MINIMO = Decimal("5.00")  # menor cobrança que o Asaas aceita
DIAS_MAX_ENTRADA = 10  # a entrada vence em até N dias
MAX_TENTATIVAS_AUTOMATICAS = 5

DIVISOES = {
    "mensal": "parcelas mensais a partir do mês seguinte à entrada",
    "fim_do_carne": "parcelas mensais depois da última parcela do carnê",
}
CANAIS_ACEITE = {
    "whatsapp": "WhatsApp",
    "telefone": "telefone",
    "presencial": "na loja",
    "outro": "outro canal",
}
STATUS_TEXTO = {
    StatusAcordo.aguardando_aprovacao: "aguardando aprovação do dono",
    StatusAcordo.aguardando_aceite: "aguardando o aceite do cliente",
    StatusAcordo.efetivando: "efetivando no Asaas",
    StatusAcordo.erro: "erro no Asaas",
    StatusAcordo.ativo: "ativo",
    StatusAcordo.quitado: "quitado",
    StatusAcordo.quebrado: "quebrado",
    StatusAcordo.recusado: "recusado pelo dono",
    StatusAcordo.contraproposta: "substituído por contraproposta do dono",
    StatusAcordo.cancelado: "cancelado",
}


class ErroAcordo(Exception):
    """Pedido recusado: `mensagem` pronta para a tela, `status` HTTP para a rota."""

    def __init__(self, mensagem: str, status: int = 422):
        super().__init__(mensagem)
        self.mensagem = mensagem
        self.status = status


def _data(dia: date) -> str:
    return dia.strftime("%d/%m/%Y")


def _pct(valor: Decimal) -> str:
    return f"{valor.normalize():f}".replace(".", ",") + "%"


def _arredondar(valor: Decimal) -> Decimal:
    return valor.quantize(CENTAVO, rounding=ROUND_HALF_UP)


# ---------- política


def configuracao(db: Session) -> Configuracao:
    cfg = db.get(Configuracao, 1)
    if cfg is None:
        cfg = Configuracao(id=1)
        db.add(cfg)
        db.flush()
    return cfg


def politica(db: Session) -> schemas.PoliticaAcordo:
    cfg = configuracao(db)
    return schemas.PoliticaAcordo(
        max_parcelas=cfg.acordo_max_parcelas,
        divisao=cfg.acordo_divisao,
        desconto_max_encargos=cfg.acordo_desconto_max_encargos,
        entrada_minima=cfg.acordo_entrada_minima,
        intervalo_meses=cfg.acordo_intervalo_meses,
        dias_quebra=cfg.acordo_dias_quebra,
    )


# ---------- simulação


def encargos_da_parcela(parcela: Parcela, dia: date) -> tuple[Decimal, str]:
    """(juros + multa, origem). Origem "asaas" quando o Asaas informou o valor; "estimado"
    quando o simulador calculou pelas regras do carnê (multa + juros pro rata dia); "sem"
    quando não há atraso ou o carnê não tem encargos."""
    atraso = (dia - parcela.vencimento).days
    if atraso <= 0:
        return ZERO, "sem"
    if parcela.valor_encargos:
        return parcela.valor_encargos, "asaas"
    cobranca = parcela.cobranca
    multa = cobranca.multa_percentual or ZERO
    juros = cobranca.juros_mes_percentual or ZERO
    if not multa and not juros:
        return ZERO, "sem"
    estimado = parcela.valor * multa / 100 + parcela.valor * juros / 100 * atraso / 30
    return _arredondar(estimado), "estimado"


def _negociaveis(cobranca: Cobranca) -> list[Parcela]:
    """Parcelas em aberto que podem entrar num acordo: as do carnê e as de acordo quebrado."""
    return [
        p
        for p in cobranca.parcelas
        if p.em_aberto
        and (p.acordo_id is None or (p.acordo and p.acordo.status == StatusAcordo.quebrado))
    ]


def _acordo_em_andamento(cobranca: Cobranca, ignorar: int | None = None) -> Acordo | None:
    return next(
        (
            a
            for a in cobranca.acordos
            if a.id != ignorar and (a.status in ACORDO_EM_NEGOCIACAO or a.status == "ativo")
        ),
        None,
    )


def pode_negociar(cobranca: Cobranca, dia: date) -> bool:
    if cobranca.status != StatusCobranca.criada or cobranca.venda.status != StatusVenda.ativa:
        return False
    if _acordo_em_andamento(cobranca):
        return False
    return any(p.vencimento < dia for p in _negociaveis(cobranca))


def _primeiro_vencimento_padrao(
    pol: schemas.PoliticaAcordo, cobranca: Cobranca, escolhidas: set[int], base: date
) -> date:
    if pol.divisao == "fim_do_carne":
        restantes = [
            p.vencimento
            for p in cobranca.parcelas
            if p.em_aberto and p.id not in escolhidas and p.acordo_id is None
        ]
        if restantes:
            return max(somar_meses(max(restantes), 1), somar_meses(base, 1))
    return somar_meses(base, 1)


def simular_acordo(
    db: Session,
    cobranca: Cobranca,
    proposta: schemas.PropostaAcordo,
    dia: date,
    *,
    ignorar_acordo_id: int | None = None,
) -> schemas.SimulacaoAcordo:
    """Calcula o acordo e diz se está dentro da alçada (política do dono), com os motivos.
    Levanta ErroAcordo para o que nem o dono pode aprovar (desconto no principal, valores
    abaixo do mínimo do Asaas, datas impossíveis)."""
    if cobranca.status != StatusCobranca.criada:
        raise ErroAcordo("O carnê desta venda ainda não está no Asaas.", 409)
    if cobranca.venda.status != StatusVenda.ativa:
        raise ErroAcordo("Venda cancelada: não há o que negociar.", 409)
    pol = politica(db)
    negociaveis = {p.id: p for p in _negociaveis(cobranca)}
    if proposta.parcela_ids:
        ids = list(dict.fromkeys(proposta.parcela_ids))
        fora = [i for i in ids if i not in negociaveis]
        if fora:
            raise ErroAcordo(
                "Parcela que não pode entrar no acordo (paga, cancelada ou já em acordo ativo).",
                409,
            )
        escolhidas = [negociaveis[i] for i in ids]
    else:
        escolhidas = [p for p in negociaveis.values() if p.vencimento < dia]
        if not escolhidas:
            raise ErroAcordo("Nenhuma parcela em atraso. Escolha as parcelas do acordo.")
    escolhidas.sort(key=lambda p: (p.vencimento, p.numero))

    itens = []
    origens = set()
    for p in escolhidas:
        valor_enc, origem = encargos_da_parcela(p, dia)
        origens.add(origem)
        itens.append(
            schemas.ParcelaNoAcordo(
                id=p.id,
                rotulo=rotulo_parcela(p),
                vencimento=p.vencimento,
                valor=p.valor,
                dias_atraso=max((dia - p.vencimento).days, 0),
                encargos=valor_enc,
                encargos_origem=origem,
            )
        )
    principal = sum((i.valor for i in itens), ZERO)
    encargos = sum((i.encargos for i in itens), ZERO)
    origem_encargos = (
        "estimado" if "estimado" in origens else "asaas" if "asaas" in origens else "sem"
    )
    desconto = proposta.desconto
    if desconto > encargos:
        raise ErroAcordo(
            "O desconto só pode ser sobre juros e multa (nunca sobre o valor das parcelas): "
            f"no máximo {_moeda(encargos)}."
        )
    total = principal + encargos - desconto
    n = proposta.parcelas
    entrada = total if n == 0 else proposta.entrada
    if entrada > total:
        raise ErroAcordo("A entrada é maior que o total do acordo.")
    if n > 0 and entrada == total:
        raise ErroAcordo("A entrada já paga tudo: use 0 parcelas (acordo à vista).")
    if 0 < entrada < VALOR_MINIMO:
        raise ErroAcordo(f"Entrada abaixo de {_moeda(VALOR_MINIMO)}, o mínimo do Asaas.")

    vencimento_entrada = None
    if entrada > 0:
        vencimento_entrada = proposta.vencimento_entrada or dia + timedelta(days=2)
        if not dia <= vencimento_entrada <= dia + timedelta(days=DIAS_MAX_ENTRADA):
            raise ErroAcordo(
                f"A entrada vence entre hoje e daqui a {DIAS_MAX_ENTRADA} dias "
                f"(até {_data(dia + timedelta(days=DIAS_MAX_ENTRADA))})."
            )
    base = vencimento_entrada or dia
    padrao = _primeiro_vencimento_padrao(pol, cobranca, {p.id for p in escolhidas}, base)
    primeiro = None
    pagamentos: list[schemas.PagamentoAcordo] = []
    if entrada > 0:
        pagamentos.append(
            schemas.PagamentoAcordo(
                numero=1, vencimento=vencimento_entrada, valor=entrada, entrada=True
            )
        )
    if n > 0:
        primeiro = proposta.primeiro_vencimento or padrao
        if primeiro <= base or primeiro > dia + timedelta(days=400):
            raise ErroAcordo(
                "A primeira parcela vence depois da entrada (ou de hoje) e em até 400 dias."
            )
        resto = total - entrada
        valor_base = (resto / n).quantize(CENTAVO, rounding=ROUND_DOWN)
        if valor_base < VALOR_MINIMO:
            raise ErroAcordo(
                f"Parcela abaixo de {_moeda(VALOR_MINIMO)}, o mínimo do Asaas: use menos parcelas."
            )
        sobra = resto - valor_base * n  # centavos que não dividem: na primeira parcela
        for k in range(n):
            pagamentos.append(
                schemas.PagamentoAcordo(
                    numero=len(pagamentos) + 1,
                    vencimento=somar_meses(primeiro, k),
                    valor=valor_base + (sobra if k == 0 else ZERO),
                    entrada=False,
                )
            )

    # Alçada
    desconto_max = _arredondar(encargos * pol.desconto_max_encargos / 100)
    entrada_min = _arredondar(total * pol.entrada_minima / 100) if n > 0 else total
    motivos = []
    if n > pol.max_parcelas:
        motivos.append(f"{n} parcelas: a política permite até {pol.max_parcelas}.")
    if desconto > desconto_max:
        motivos.append(
            f"Desconto de {_moeda(desconto)}: a política permite até {_moeda(desconto_max)} "
            f"({_pct(pol.desconto_max_encargos)} dos juros e multa)."
        )
    if entrada < entrada_min:
        motivos.append(
            f"Entrada de {_moeda(entrada)}: a política pede no mínimo {_moeda(entrada_min)} "
            f"({_pct(pol.entrada_minima)} do total)."
        )
    if primeiro is not None and primeiro > padrao:
        motivos.append(
            f"Primeira parcela em {_data(primeiro)}: pela política, até {_data(padrao)}."
        )
    limite = somar_meses(dia, -pol.intervalo_meses)
    recente = next(
        (
            a
            for a in sorted(cobranca.acordos, key=lambda a: a.id, reverse=True)
            if a.id != ignorar_acordo_id
            and a.status in ACORDO_EFETIVADO
            and a.efetivado_em is not None
            and a.efetivado_em.astimezone(agora().tzinfo).date() > limite
        ),
        None,
    )
    if recente is not None:
        motivos.append(
            f"Já houve o acordo nº {recente.id} neste contrato, em "
            f"{_data(recente.efetivado_em.astimezone(agora().tzinfo).date())}: a política "
            f"permite 1 a cada {pol.intervalo_meses} "
            f"{'mês' if pol.intervalo_meses == 1 else 'meses'}."
        )
    return schemas.SimulacaoAcordo(
        parcelas=itens,
        principal=principal,
        encargos=encargos,
        encargos_origem=origem_encargos,
        desconto=desconto,
        total=total,
        entrada=entrada,
        vencimento_entrada=vencimento_entrada,
        numero_parcelas=n,
        primeiro_vencimento=primeiro,
        pagamentos=pagamentos,
        dentro_alcada=not motivos,
        motivos=motivos,
        limites=schemas.LimitesAcordo(
            desconto_maximo=desconto_max,
            entrada_minima=entrada_min,
            max_parcelas=pol.max_parcelas,
            primeiro_vencimento_padrao=padrao,
        ),
        politica=pol,
    )


# ---------- propostas e decisões


def carregar_cobranca(db: Session, venda_id: int, *, travar: bool = False) -> Cobranca:
    consulta = (
        select(Cobranca)
        .where(Cobranca.venda_id == venda_id)
        .options(
            selectinload(Cobranca.parcelas).selectinload(Parcela.acordo),
            selectinload(Cobranca.acordos),
            selectinload(Cobranca.venda).selectinload(Venda.cliente),
            selectinload(Cobranca.venda).selectinload(Venda.veiculo),
        )
    )
    if travar:
        consulta = consulta.with_for_update(of=Cobranca)
    cobranca = db.scalar(consulta)
    if cobranca is None:
        raise ErroAcordo("Esta venda não tem parcelas na loja.", 404)
    return cobranca


def carregar(db: Session, acordo_id: int, *, travar: bool = False) -> Acordo:
    consulta = (
        select(Acordo)
        .where(Acordo.id == acordo_id)
        .options(
            selectinload(Acordo.cobranca).selectinload(Cobranca.parcelas),
            selectinload(Acordo.cobranca).selectinload(Cobranca.acordos),
            selectinload(Acordo.venda).selectinload(Venda.cliente),
            selectinload(Acordo.venda).selectinload(Venda.veiculo),
        )
    )
    if travar:
        consulta = consulta.with_for_update(of=Acordo)
    acordo = db.scalar(consulta)
    if acordo is None:
        raise ErroAcordo("Acordo não encontrado.", 404)
    return acordo


def _calculo(sim: schemas.SimulacaoAcordo) -> dict:
    return {
        "pagamentos": [p.model_dump(mode="json") for p in sim.pagamentos],
        "parcelas_originais": [p.model_dump(mode="json") for p in sim.parcelas],
        "limites": sim.limites.model_dump(mode="json"),
        "politica": sim.politica.model_dump(mode="json"),
    }


def _resumo_proposta(sim: schemas.SimulacaoAcordo) -> str:
    partes = [f"total {_moeda(sim.total)}"]
    if sim.desconto:
        partes.append(f"desconto de {_moeda(sim.desconto)} nos juros e multa")
    if sim.entrada and sim.numero_parcelas:
        partes.append(f"entrada de {_moeda(sim.entrada)}")
    if sim.numero_parcelas:
        parcelas = [p for p in sim.pagamentos if not p.entrada]
        partes.append(f"{sim.numero_parcelas}× de {_moeda(parcelas[-1].valor)}")
    else:
        partes.append("à vista")
    return ", ".join(partes)


def _novo(
    db: Session,
    cobranca: Cobranca,
    sim: schemas.SimulacaoAcordo,
    status: StatusAcordo,
    usuario: Usuario | None,
    obs: str | None,
    origem_id: int | None = None,
) -> Acordo:
    acordo = Acordo(
        cobranca_id=cobranca.id,
        venda_id=cobranca.venda_id,
        status=status,
        referencia=f"rc-acordo-{secrets.token_hex(6)}",
        ilustrativo=cobranca.ilustrativa,
        parcela_ids=[p.id for p in sim.parcelas],
        principal=sim.principal,
        encargos=sim.encargos,
        encargos_origem=sim.encargos_origem,
        desconto=sim.desconto,
        total=sim.total,
        entrada=sim.entrada,
        vencimento_entrada=sim.vencimento_entrada,
        numero_parcelas=sim.numero_parcelas,
        primeiro_vencimento=sim.primeiro_vencimento,
        calculo=_calculo(sim),
        dentro_alcada=sim.dentro_alcada,
        motivos_fora=sim.motivos,
        observacao=obs,
        origem_id=origem_id,
        criado_por_id=usuario.id if usuario else None,
    )
    db.add(acordo)
    db.flush()
    return acordo


def _evento(
    db: Session,
    acordo: Acordo,
    tipo: str,
    resumo: str,
    *,
    origem: str,
    usuario: Usuario | None = None,
    dados: dict | None = None,
) -> None:
    registrar(
        db,
        tipo,
        resumo,
        origem=origem,
        usuario=usuario,
        venda_id=acordo.venda_id,
        cliente_id=acordo.venda.cliente_id if acordo.venda else None,
        dados={"acordo_id": acordo.id, **(dados or {})},
    )


def _sem_outro_em_andamento(cobranca: Cobranca, ignorar: int | None = None) -> None:
    outro = _acordo_em_andamento(cobranca, ignorar)
    if outro is not None:
        raise ErroAcordo(
            f"Já existe o acordo nº {outro.id} ({STATUS_TEXTO[outro.status]}) nesta venda.", 409
        )


def criar_acordo(
    db: Session,
    venda_id: int,
    proposta: schemas.PropostaAcordo,
    usuario: Usuario | None,
    *,
    obs: str | None = None,
    origem: str = "equipe",
    dia: date,
) -> Acordo:
    """Registra a proposta dentro da alçada: fica aguardando o aceite do cliente. O dono pode
    registrar fora da alçada (é ele quem aprova). Faz commit."""
    cobranca = carregar_cobranca(db, venda_id, travar=True)
    _sem_outro_em_andamento(cobranca)
    sim = simular_acordo(db, cobranca, proposta, dia)
    do_dono = usuario is not None and pode(usuario, P.cobranca_aprovar_acordo)
    if not sim.dentro_alcada and not do_dono:
        raise ErroAcordo(
            "Fora da alçada: " + " ".join(sim.motivos) + " Envie a proposta ao dono.", 409
        )
    acordo = _novo(db, cobranca, sim, StatusAcordo.aguardando_aceite, usuario, obs)
    acordo.venda = cobranca.venda
    if not sim.dentro_alcada:
        acordo.decidido_por_id = usuario.id
        acordo.decidido_em = datetime.now(UTC)
        acordo.decisao_obs = "Registrado pelo dono, fora da alçada da equipe."
    _evento(
        db,
        acordo,
        "acordo_proposto",
        f"Acordo nº {acordo.id} proposto ({_resumo_proposta(sim)}): aguardando o aceite do "
        "cliente." + ("" if sim.dentro_alcada else " Fora da alçada, registrado pelo dono."),
        origem=origem,
        usuario=usuario,
        dados={"calculo": acordo.calculo},
    )
    db.commit()
    return acordo


def propor_ao_responsavel(
    db: Session,
    venda_id: int,
    proposta: schemas.PropostaAcordo,
    usuario: Usuario | None,
    *,
    obs: str | None = None,
    origem: str = "equipe",
    dia: date,
) -> Acordo:
    """Envia a proposta ao dono (card com aprovar / contrapropor / recusar). Faz commit."""
    cobranca = carregar_cobranca(db, venda_id, travar=True)
    _sem_outro_em_andamento(cobranca)
    sim = simular_acordo(db, cobranca, proposta, dia)
    acordo = _novo(db, cobranca, sim, StatusAcordo.aguardando_aprovacao, usuario, obs)
    acordo.venda = cobranca.venda
    motivo = " ".join(sim.motivos) if sim.motivos else "dentro da alçada, mas enviado ao dono."
    _evento(
        db,
        acordo,
        "acordo_enviado_ao_dono",
        f"Acordo nº {acordo.id} enviado ao dono ({_resumo_proposta(sim)}). {motivo}",
        origem=origem,
        usuario=usuario,
        dados={"calculo": acordo.calculo},
    )
    db.commit()
    return acordo


def _exigir_status(acordo: Acordo, *permitidos: StatusAcordo) -> None:
    if acordo.status not in permitidos:
        raise ErroAcordo(f"O acordo nº {acordo.id} está {STATUS_TEXTO[acordo.status]}.", 409)


def aprovar(db: Session, acordo_id: int, dono: Usuario, obs: str | None = None) -> Acordo:
    acordo = carregar(db, acordo_id, travar=True)
    _exigir_status(acordo, StatusAcordo.aguardando_aprovacao)
    acordo.status = StatusAcordo.aguardando_aceite
    acordo.decidido_por_id = dono.id
    acordo.decidido_em = datetime.now(UTC)
    acordo.decisao_obs = obs
    _evento(
        db,
        acordo,
        "acordo_aprovado",
        f"Acordo nº {acordo.id} aprovado pelo dono"
        + (f": {obs}" if obs else ".")
        + " Aguardando o aceite do cliente.",
        origem="equipe",
        usuario=dono,
    )
    db.commit()
    return acordo


def recusar(db: Session, acordo_id: int, dono: Usuario, obs: str | None = None) -> Acordo:
    acordo = carregar(db, acordo_id, travar=True)
    _exigir_status(acordo, StatusAcordo.aguardando_aprovacao)
    acordo.status = StatusAcordo.recusado
    acordo.decidido_por_id = dono.id
    acordo.decidido_em = datetime.now(UTC)
    acordo.decisao_obs = obs
    acordo.encerrado_em = datetime.now(UTC)
    _evento(
        db,
        acordo,
        "acordo_recusado",
        f"Acordo nº {acordo.id} recusado pelo dono" + (f": {obs}" if obs else "."),
        origem="equipe",
        usuario=dono,
    )
    db.commit()
    return acordo


def contrapropor(
    db: Session,
    acordo_id: int,
    proposta: schemas.PropostaAcordo,
    dono: Usuario,
    *,
    obs: str | None = None,
    dia: date,
) -> Acordo:
    """O dono responde ao card com outra proposta: ela volta como nova proposta (já aprovada
    por ele), aguardando o aceite do cliente. A original fica como "contraproposta"."""
    original = carregar(db, acordo_id, travar=True)
    _exigir_status(original, StatusAcordo.aguardando_aprovacao)
    cobranca = carregar_cobranca(db, original.venda_id, travar=True)
    _sem_outro_em_andamento(cobranca, ignorar=original.id)
    if proposta.parcela_ids is None:
        proposta = proposta.model_copy(update={"parcela_ids": original.parcela_ids})
    sim = simular_acordo(db, cobranca, proposta, dia, ignorar_acordo_id=original.id)
    original.status = StatusAcordo.contraproposta
    original.decidido_por_id = dono.id
    original.decidido_em = datetime.now(UTC)
    original.decisao_obs = obs
    original.encerrado_em = datetime.now(UTC)
    novo = _novo(
        db, cobranca, sim, StatusAcordo.aguardando_aceite, dono, obs, origem_id=original.id
    )
    novo.venda = cobranca.venda
    novo.decidido_por_id = dono.id
    novo.decidido_em = datetime.now(UTC)
    novo.decisao_obs = "Contraproposta do dono."
    _evento(
        db,
        novo,
        "acordo_contraproposta",
        f"Contraproposta do dono ao acordo nº {original.id}: acordo nº {novo.id} "
        f"({_resumo_proposta(sim)}), aguardando o aceite do cliente." + (f" {obs}" if obs else ""),
        origem="equipe",
        usuario=dono,
        dados={"calculo": novo.calculo, "substitui": original.id},
    )
    db.commit()
    return novo


def cancelar(
    db: Session, acordo_id: int, usuario: Usuario | None, motivo: str | None = None
) -> Acordo:
    """Desiste de uma proposta antes do aceite. Faz commit."""
    acordo = carregar(db, acordo_id, travar=True)
    _exigir_status(acordo, StatusAcordo.aguardando_aprovacao, StatusAcordo.aguardando_aceite)
    acordo.status = StatusAcordo.cancelado
    acordo.encerrado_em = datetime.now(UTC)
    acordo.motivo_encerramento = motivo or "Proposta cancelada pela equipe."
    _evento(
        db,
        acordo,
        "acordo_cancelado",
        f"Proposta de acordo nº {acordo.id} cancelada" + (f": {motivo}" if motivo else "."),
        origem="equipe",
        usuario=usuario,
    )
    db.commit()
    return acordo


# ---------- aceite e efetivação


def resposta_e_aceite(texto: str) -> bool:
    """O cliente respondeu ACEITO? (sem acento, caixa ou pontuação: "aceito!", "Aceito.")."""
    sem_acento = unicodedata.normalize("NFKD", texto).encode("ascii", "ignore").decode()
    limpo = "".join(c for c in sem_acento if c.isalnum()).upper()
    return limpo == "ACEITO"


def registrar_acordo(
    db: Session,
    aceite: schemas.AceiteAcordo,
    usuario: Usuario | None,
    *,
    dia: date,
    acordo_id: int | None = None,
    venda_id: int | None = None,
    proposta: schemas.PropostaAcordo | None = None,
    origem: str = "equipe",
) -> Acordo:
    """Grava o aceite do cliente e efetiva o acordo no Asaas.

    Com `acordo_id`: o acordo aguardando o aceite (dentro da alçada, aprovado ou contraproposta
    do dono). Com `venda_id` + `proposta`: cria e aceita na hora (só dentro da alçada) — o
    caminho do agente de WhatsApp quando o cliente responde "ACEITO" à proposta simulada.
    """
    if not resposta_e_aceite(aceite.resposta):
        raise ErroAcordo('O acordo só vale com a resposta "ACEITO" do cliente.')
    momento = aceite.em or datetime.now(UTC)
    if momento.tzinfo is None:
        momento = momento.replace(tzinfo=agora().tzinfo)
    if momento > datetime.now(UTC) + timedelta(minutes=5):
        raise ErroAcordo("A data do aceite não pode ser no futuro.")
    if acordo_id is None:
        if venda_id is None or proposta is None:
            raise ErroAcordo("Informe o acordo ou a proposta aceita.")
        cobranca = carregar_cobranca(db, venda_id, travar=True)
        _sem_outro_em_andamento(cobranca)
        sim = simular_acordo(db, cobranca, proposta, dia)
        if not sim.dentro_alcada:
            raise ErroAcordo(
                "Fora da alçada: " + " ".join(sim.motivos) + " Envie a proposta ao dono.", 409
            )
        acordo = _novo(db, cobranca, sim, StatusAcordo.aguardando_aceite, usuario, None)
        acordo.venda = cobranca.venda
        _evento(
            db,
            acordo,
            "acordo_proposto",
            f"Acordo nº {acordo.id} proposto ({_resumo_proposta(sim)}), dentro da alçada.",
            origem=origem,
            usuario=usuario,
            dados={"calculo": acordo.calculo},
        )
        db.flush()
        acordo_id = acordo.id
    acordo = carregar(db, acordo_id, travar=True)
    if acordo.status in (StatusAcordo.efetivando, StatusAcordo.erro, StatusAcordo.ativo):
        db.rollback()  # aceite já registrado: repetir não faz nada (só tenta efetivar)
        return efetivar(db, acordo_id, usuario=usuario, origem=origem)
    _exigir_status(acordo, StatusAcordo.aguardando_aceite)
    if acordo.vencimento_entrada is not None and acordo.vencimento_entrada < dia:
        raise ErroAcordo(
            f"A proposta venceu (a entrada era para {_data(acordo.vencimento_entrada)}). "
            "Cancele e simule de novo.",
            409,
        )
    originais = [p for p in acordo.cobranca.parcelas if p.id in acordo.parcela_ids]
    if any(not p.em_aberto for p in originais):
        raise ErroAcordo(
            "Alguma parcela do acordo foi paga ou cancelada depois da proposta. Cancele e "
            "simule de novo.",
            409,
        )
    acordo.status = StatusAcordo.efetivando
    acordo.aceite_em = momento
    acordo.aceite_canal = aceite.canal
    acordo.aceite_texto = (
        f"{aceite.resposta.strip()}" + (f" — {aceite.obs}" if aceite.obs else "")
    )[:1000]
    acordo.aceite_registrado_por_id = usuario.id if usuario else None
    _evento(
        db,
        acordo,
        "acordo_aceito",
        f"Cliente respondeu ACEITO ao acordo nº {acordo.id} "
        f"({CANAIS_ACEITE[aceite.canal]}, "
        f"{momento.astimezone(agora().tzinfo):%d/%m/%Y %H:%M})"
        + (f": {aceite.obs}" if aceite.obs else ".")
        + ("" if acordo.ilustrativo else " Efetivando no Asaas."),
        origem=origem,
        usuario=usuario,
        dados={"canal": aceite.canal, "resposta": aceite.resposta, "obs": aceite.obs},
    )
    db.commit()
    return efetivar(db, acordo_id, usuario=usuario, origem=origem)


class _PagaNoMeioTempo(Exception):
    def __init__(self, parcela: Parcela):
        self.parcela = parcela


def _descricao(acordo: Acordo, numero: int) -> str:
    venda = acordo.venda
    pagamento = next(p for p in acordo.calculo["pagamentos"] if p["numero"] == numero)
    nome = "entrada" if pagamento["entrada"] else f"parcela {numero}/{acordo.total_pagamentos}"
    return (
        f"RC Motos — acordo nº {acordo.id} (venda nº {venda.id}, {venda.veiculo.descricao}): {nome}"
    )


def efetivar(
    db: Session, acordo_id: int, *, usuario: Usuario | None = None, origem: str = "sistema"
) -> Acordo:
    """Troca as cobranças no Asaas: cancela as originais do acordo e cria as novas. Nunca
    levanta erro do Asaas: grava "ativo" ou "erro" (com o evento) e faz commit. Repetir não
    duplica nada (as originais já removidas ficam; as novas são procuradas pela referência)."""
    acordo = carregar(db, acordo_id, travar=True)
    if acordo.status not in (StatusAcordo.efetivando, StatusAcordo.erro):
        db.rollback()
        return acordo
    cobranca = acordo.cobranca
    originais = [p for p in cobranca.parcelas if p.id in acordo.parcela_ids]
    pagamentos = acordo.calculo["pagamentos"]
    criadas: dict[int, dict | None] = {p["numero"]: None for p in pagamentos}
    if not (acordo.ilustrativo or cobranca.ilustrativa):
        acordo.tentativas += 1
        try:
            with asaas.cliente() as cli:
                # 1. Confere tudo antes de mexer: parcela paga no meio do caminho para aqui.
                atuais = {}
                for parcela in originais:
                    if not parcela.asaas_id:
                        continue
                    atual = cli.obter_cobranca(parcela.asaas_id)
                    if situacao_do_asaas(atual) == SituacaoParcela.paga:
                        raise _PagaNoMeioTempo(parcela)
                    atuais[parcela.id] = atual
                # 2. Cancela as originais (as já removidas numa tentativa anterior ficam).
                for parcela in originais:
                    atual = atuais.get(parcela.id)
                    if atual is not None and not atual.get("deleted"):
                        cli.remover_cobranca(parcela.asaas_id)
                # 3. Cria as do acordo, cada uma com a sua referência (procurada antes).
                encargos = encargos_do_carne(cobranca, com_desconto=False)
                for pagamento in pagamentos:
                    numero = pagamento["numero"]
                    referencia = f"{acordo.referencia}-{numero}"
                    existentes = [
                        c for c in cli.cobrancas_da_referencia(referencia) if not c.get("deleted")
                    ]
                    criadas[numero] = (
                        existentes[0]
                        if existentes
                        else cli.criar_cobranca(
                            cliente=cobranca.asaas_cliente_id or acordo.venda.cliente.asaas_id,
                            valor=Decimal(pagamento["valor"]),
                            vencimento=date.fromisoformat(pagamento["vencimento"]),
                            descricao=_descricao(acordo, numero),
                            referencia=referencia,
                            encargos=encargos,
                        )
                    )
        except _PagaNoMeioTempo as paga:
            acordo.status = StatusAcordo.erro
            acordo.ultimo_erro = (
                f"{rotulo_parcela(paga.parcela)} foi paga no Asaas depois da proposta: "
                "nada foi alterado. Desfaça o acordo e simule de novo."
            )
            _evento(
                db,
                acordo,
                "erro_integracao",
                f"Acordo nº {acordo.id}: {acordo.ultimo_erro}",
                origem=origem,
                usuario=usuario,
            )
            db.commit()
            return acordo
        except ErroAsaas as erro:
            acordo.status = StatusAcordo.erro
            acordo.ultimo_erro = erro.mensagem[:500]
            _evento(
                db,
                acordo,
                "erro_integracao",
                f"Erro ao efetivar o acordo nº {acordo.id} no Asaas: {erro.mensagem}",
                origem=origem,
                usuario=usuario,
                dados={"status_http": erro.status, "resposta": erro.corpo},
            )
            db.commit()
            return acordo

    # 4. Só agora o banco: originais canceladas, parcelas do acordo criadas.
    for parcela in originais:
        if parcela.asaas_id and not acordo.ilustrativo:
            aplicar_pagamento(parcela, {"id": parcela.asaas_id, "deleted": True})
        else:
            parcela.situacao = SituacaoParcela.cancelada
        parcela.renegociada_acordo_id = acordo.id
    proximo = max((p.numero for p in cobranca.parcelas), default=0) + 1
    for i, pagamento in enumerate(pagamentos):
        nova = Parcela(
            cobranca_id=cobranca.id,
            venda_id=cobranca.venda_id,
            numero=proximo + i,
            vencimento=date.fromisoformat(pagamento["vencimento"]),
            valor=Decimal(pagamento["valor"]),
            situacao=SituacaoParcela.aberta,
            acordo_id=acordo.id,
            acordo_numero=pagamento["numero"],
        )
        nova.acordo = acordo
        asaas_dados = criadas[pagamento["numero"]]
        if asaas_dados is not None:
            aplicar_pagamento(nova, asaas_dados)
        else:
            nova.asaas_status = "PENDING"  # ilustrativo: não existe no Asaas
        db.add(nova)
    acordo.status = StatusAcordo.ativo
    acordo.efetivado_em = datetime.now(UTC)
    acordo.ultimo_erro = None
    ids = [c["id"] for c in criadas.values() if c]
    canceladas = "parcela cancelada" if len(originais) == 1 else "parcelas canceladas"
    novas = "cobrança nova" if len(pagamentos) == 1 else "cobranças novas"
    _evento(
        db,
        acordo,
        "acordo_efetivado",
        f"Acordo nº {acordo.id} efetivado"
        + (" (ilustrativo, sem Asaas)" if acordo.ilustrativo else " no Asaas")
        + f": {len(originais)} {canceladas} e {len(pagamentos)} {novas}"
        f" ({_resumo_proposta_acordo(acordo)}).",
        origem=origem,
        usuario=usuario,
        dados={
            "canceladas": [p.asaas_id for p in originais],
            "criadas": ids,
        },
    )
    db.commit()
    return acordo


def _resumo_proposta_acordo(acordo: Acordo) -> str:
    pagamentos = acordo.calculo["pagamentos"]
    partes = []
    com_entrada = acordo.entrada > 0
    for p in pagamentos:
        rotulo = (
            "entrada"
            if p["entrada"]
            else f"parcela {p['numero'] - com_entrada}/{acordo.numero_parcelas}"
        )
        partes.append(
            f"{rotulo} {_moeda(Decimal(p['valor']))} em "
            f"{_data(date.fromisoformat(p['vencimento']))}"
        )
    return "; ".join(partes[:4]) + ("; …" if len(partes) > 4 else "")


def desfazer(db: Session, acordo_id: int, usuario: Usuario | None, motivo: str | None) -> Acordo:
    """Acordo com erro na efetivação: desfaz o que chegou a ser feito no Asaas (restaura as
    cobranças originais removidas e remove as do acordo criadas) e cancela o acordo. Se o
    Asaas falhar, continua em "erro" para tentar de novo."""
    acordo = carregar(db, acordo_id, travar=True)
    _exigir_status(acordo, StatusAcordo.erro)
    cobranca = acordo.cobranca
    originais = [p for p in cobranca.parcelas if p.id in acordo.parcela_ids]
    if not (acordo.ilustrativo or cobranca.ilustrativa):
        try:
            with asaas.cliente() as cli:
                for pagamento in acordo.calculo["pagamentos"]:
                    referencia = f"{acordo.referencia}-{pagamento['numero']}"
                    for c in cli.cobrancas_da_referencia(referencia):
                        if not c.get("deleted"):
                            cli.remover_cobranca(c["id"])
                for parcela in originais:
                    if parcela.asaas_id and cli.obter_cobranca(parcela.asaas_id).get("deleted"):
                        cli.restaurar_cobranca(parcela.asaas_id)
        except ErroAsaas as erro:
            acordo.ultimo_erro = f"Não foi possível desfazer no Asaas: {erro.mensagem}"[:500]
            _evento(
                db,
                acordo,
                "erro_integracao",
                f"Acordo nº {acordo.id}: {acordo.ultimo_erro}",
                origem="equipe",
                usuario=usuario,
            )
            db.commit()
            raise ErroAcordo(acordo.ultimo_erro, 502) from erro
    acordo.status = StatusAcordo.cancelado
    acordo.encerrado_em = datetime.now(UTC)
    acordo.motivo_encerramento = motivo or "Desfeito pela equipe depois de erro no Asaas."
    _evento(
        db,
        acordo,
        "acordo_cancelado",
        f"Acordo nº {acordo.id} desfeito: as cobranças originais voltaram a valer no Asaas"
        + (f" ({motivo})." if motivo else "."),
        origem="equipe",
        usuario=usuario,
    )
    db.commit()
    return acordo


def efetivar_pendentes(db: Session) -> int:
    """Agendador: tenta de novo os acordos aceitos que não chegaram ao Asaas."""
    if not asaas.configurado():
        return 0
    ids = db.scalars(
        select(Acordo.id).where(
            Acordo.status.in_([StatusAcordo.efetivando, StatusAcordo.erro]),
            Acordo.ilustrativo.is_(False),
            Acordo.tentativas < MAX_TENTATIVAS_AUTOMATICAS,
        )
    ).all()
    db.rollback()
    for acordo_id in ids:
        efetivar(db, acordo_id, origem="sistema")
    return len(ids)


# ---------- acompanhamento: quitação e quebra


def conferir_quitacao(db: Session, acordo_id: int, *, origem: str = "sistema") -> bool:
    """Todas as cobranças do acordo pagas: acordo quitado (não faz commit)."""
    acordo = db.get(Acordo, acordo_id)
    if acordo is None or acordo.status not in (StatusAcordo.ativo, StatusAcordo.quebrado):
        return False
    parcelas = [
        p
        for p in db.scalars(select(Parcela).where(Parcela.acordo_id == acordo.id))
        if p.situacao != SituacaoParcela.cancelada
    ]
    if not parcelas or any(p.situacao != SituacaoParcela.paga for p in parcelas):
        return False
    acordo.status = StatusAcordo.quitado
    acordo.encerrado_em = datetime.now(UTC)
    _evento(db, acordo, "acordo_quitado", f"Acordo nº {acordo.id} quitado.", origem=origem)
    return True


def verificar_acordos(db: Session, dia: date, *, gravar: bool = True) -> dict:
    """Agendador (antes da régua): acordo ativo com cobrança vencida há N dias (política)
    quebra — a régua volta sobre as parcelas do acordo e a equipe é avisada. Faz commit
    (sem `gravar`, na simulação de datas, quem chama desfaz)."""
    resultado = {"quebrados": 0, "quitados": 0}
    dias_quebra = configuracao(db).acordo_dias_quebra
    acordos = db.scalars(
        select(Acordo)
        .where(Acordo.status.in_([StatusAcordo.ativo, StatusAcordo.quebrado]))
        .options(selectinload(Acordo.venda).selectinload(Venda.cliente))
        .with_for_update(of=Acordo, skip_locked=True)
    ).all()
    for acordo in acordos:
        if conferir_quitacao(db, acordo.id):
            resultado["quitados"] += 1
            continue
        if acordo.status != StatusAcordo.ativo:
            continue
        vencidas = [
            p
            for p in db.scalars(
                select(Parcela)
                .where(Parcela.acordo_id == acordo.id)
                .order_by(Parcela.vencimento, Parcela.id)
            )
            if p.em_aberto and (dia - p.vencimento).days >= dias_quebra
        ]
        if not vencidas:
            continue
        p = vencidas[0]
        acordo.status = StatusAcordo.quebrado
        acordo.encerrado_em = datetime.now(UTC)
        acordo.motivo_encerramento = (
            f"{'Entrada' if p.acordo_numero == 1 and acordo.entrada > 0 else 'Parcela'} de "
            f"{_moeda(p.valor)} vencida em {_data(p.vencimento)} sem pagamento "
            f"({(dia - p.vencimento).days} dias)."
        )
        _evento(
            db,
            acordo,
            "acordo_quebrado",
            f"Acordo nº {acordo.id} quebrado: {acordo.motivo_encerramento} A régua volta a "
            "cobrar as parcelas do acordo.",
            origem="sistema",
            dados={"dia": dia.isoformat(), "parcela_id": p.id},
        )
        resultado["quebrados"] += 1
    if gravar:
        db.commit()
    else:
        db.flush()
    return resultado


def encerrar_por_cancelamento_da_venda(db: Session, cobranca: Cobranca) -> None:
    """Na transação do cancelamento da venda: encerra os acordos em andamento."""
    for acordo in cobranca.acordos:
        if acordo.status in ACORDO_EM_NEGOCIACAO or acordo.status in (
            StatusAcordo.ativo,
            StatusAcordo.quebrado,
        ):
            acordo.status = StatusAcordo.cancelado
            acordo.encerrado_em = datetime.now(UTC)
            acordo.motivo_encerramento = "Venda cancelada."


# ---------- leitura


def acordo_out(acordo: Acordo) -> schemas.AcordoOut:
    parcelas = [p for p in acordo.parcelas if p.situacao != SituacaoParcela.cancelada]
    venda = acordo.venda
    return schemas.AcordoOut(
        id=acordo.id,
        venda_id=acordo.venda_id,
        veiculo_id=venda.veiculo_id,
        veiculo=venda.veiculo.descricao,
        cliente=venda.cliente.nome,
        status=acordo.status,
        ilustrativo=acordo.ilustrativo,
        principal=acordo.principal,
        encargos=acordo.encargos,
        encargos_origem=acordo.encargos_origem,
        desconto=acordo.desconto,
        total=acordo.total,
        entrada=acordo.entrada,
        vencimento_entrada=acordo.vencimento_entrada,
        numero_parcelas=acordo.numero_parcelas,
        primeiro_vencimento=acordo.primeiro_vencimento,
        pagamentos=acordo.calculo.get("pagamentos", []),
        parcelas_originais=acordo.calculo.get("parcelas_originais", []),
        dentro_alcada=acordo.dentro_alcada,
        motivos_fora=acordo.motivos_fora or [],
        observacao=acordo.observacao,
        origem_id=acordo.origem_id,
        criado_por=acordo.criado_por.nome if acordo.criado_por else None,
        criado_em=acordo.criado_em,
        decidido_por=acordo.decidido_por.nome if acordo.decidido_por else None,
        decidido_em=acordo.decidido_em,
        decisao_obs=acordo.decisao_obs,
        aceite_em=acordo.aceite_em,
        aceite_canal=acordo.aceite_canal,
        aceite_texto=acordo.aceite_texto,
        tentativas=acordo.tentativas,
        ultimo_erro=acordo.ultimo_erro,
        efetivado_em=acordo.efetivado_em,
        encerrado_em=acordo.encerrado_em,
        motivo_encerramento=acordo.motivo_encerramento,
        pagos=sum(1 for p in parcelas if p.situacao == SituacaoParcela.paga),
        em_aberto=sum((p.valor for p in parcelas if p.em_aberto), ZERO),
    )
