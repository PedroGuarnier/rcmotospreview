"""Régua de cobrança: o que dizer a cada cliente, em que dia, e quando ficar quieto.

As etapas ficam no banco (`regua_etapas`) e o dono edita na tela: dias em relação ao
vencimento, ação (mensagem, ligação, alerta interno) e texto com variáveis.

Regras:
- Cada parcela em aberto tem uma "etapa da vez": a última cujo dia (vencimento + N) já chegou.
  Ela dispara uma única vez (chave única parcela+etapa no banco). Se o dia caiu fora do
  expediente, dispara no próximo dia útil, desde que continue sendo a da vez; uma etapa
  atropelada pela seguinte não dispara mais (nada de rajada de mensagens atrasadas).
- Só roda em dia útil (dias da semana e feriados configurados), dentro do horário.
- Pausa: parcela paga, promessa de pagamento ativa, régua pausada na venda (alguém da equipe
  assumiu), parcela contestada ou cliente que pediu para não receber cobrança (opt-out).
  O alerta interno só respeita pagamento, promessa e renegociação: é para a equipe.
- Renegociação: parcela que está entrando num acordo pausa até ele ser efetivado ou desfeito;
  parcela de acordo ativo só recebe os lembretes até o vencimento (vencida, quem decide é a
  quebra do acordo, em `acordos.verificar_acordos`); acordo quebrado: a régua volta.
- "Hoje" é parâmetro: `simular()` roda dia a dia sem gravar nada (datas simuladas).
"""

from __future__ import annotations

import re
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import date, datetime, timedelta

from sqlalchemy import func, select, text, true
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, selectinload

from app import acordos
from app import cobranca as cob
from app.asaas import ErroAsaas
from app.canais import Canal, Mensagem, obter_canal
from app.db import engine
from app.models import (
    ACORDO_EM_NEGOCIACAO,
    PARCELA_EM_ABERTO,
    AcaoEtapa,
    Cobranca,
    Configuracao,
    DisparoRegua,
    EtapaRegua,
    Parcela,
    StatusAcordo,
    StatusCobranca,
    StatusVenda,
    Venda,
)

VARIAVEIS: dict[str, str] = {
    "nome": "nome completo do cliente",
    "primeiro_nome": "primeiro nome do cliente",
    "valor": "valor da parcela (R$ 1.500,00)",
    "valor_atualizado": "valor com multa e juros, como o Asaas calcula (ou o valor da parcela)",
    "vencimento": "data de vencimento (DD/MM/AAAA)",
    "situacao_vencimento": "“vence em 3 dias”, “vence hoje”, “venceu há 2 dias”",
    "dias_atraso": "dias em atraso (0 antes do vencimento)",
    "numero": "número da parcela",
    "total_parcelas": "quantidade de parcelas",
    "veiculo": "veículo comprado",
    "pix": "Pix copia e cola da parcela",
    "link": "link da fatura no Asaas (boleto e Pix)",
}

ETAPAS_PADRAO: list[tuple[int, str, AcaoEtapa, str]] = [
    (
        -3,
        "Lembrete",
        AcaoEtapa.mensagem,
        "Olá, {primeiro_nome}! Aqui é da RC Motos. Passando para lembrar que a parcela "
        "{numero}/{total_parcelas} do seu {veiculo}, de {valor}, {situacao_vencimento} "
        "({vencimento}).\n\nPix copia e cola:\n{pix}\n\nBoleto e outras formas: {link}",
    ),
    (
        0,
        "Vence hoje",
        AcaoEtapa.mensagem,
        "Olá, {primeiro_nome}! A parcela {numero}/{total_parcelas} de {valor} "
        "{situacao_vencimento} ({vencimento}). Para pagar pelo Pix, copie o código:\n{pix}"
        "\n\nSe já pagou, desconsidere esta mensagem.",
    ),
    (
        2,
        "Atraso: mensagem educada",
        AcaoEtapa.mensagem,
        "Olá, {primeiro_nome}, tudo bem? Não identificamos o pagamento da parcela "
        "{numero}/{total_parcelas} de {valor_atualizado}, que {situacao_vencimento}. Para "
        "facilitar, segue o Pix:\n{pix}\n\nSe já pagou, por favor desconsidere.",
    ),
    (
        5,
        "Atraso: mensagem firme",
        AcaoEtapa.mensagem,
        "{primeiro_nome}, a parcela {numero}/{total_parcelas} de {valor_atualizado} está em "
        "aberto há "
        "{dias_atraso} dias. Pedimos que regularize o quanto antes. Pix:\n{pix}\n\nSe "
        "precisar conversar sobre o pagamento, responda esta mensagem.",
    ),
    (
        7,
        "Ligação (se não respondeu)",
        AcaoEtapa.ligacao,
        "Ligar para {nome}: parcela {numero}/{total_parcelas} de {valor} em atraso há "
        "{dias_atraso} dias ({veiculo}).",
    ),
    (
        15,
        "Alerta interno",
        AcaoEtapa.alerta_interno,
        "{nome} está há {dias_atraso} dias com a parcela {numero}/{total_parcelas} de {valor} "
        "em aberto ({veiculo}). Avaliar contato da equipe ou acordo.",
    ),
]

_VARIAVEL = re.compile(r"\{(\w+)\}")
TRAVA_COBRANCA = 74_101_2026  # chave do pg_advisory_lock do agendador e da régua


# ---------- configuração


def configuracao(db: Session) -> Configuracao:
    """A linha única de configuração (criada com os padrões se ainda não existir)."""
    cfg = db.get(Configuracao, 1)
    if cfg is None:
        cfg = Configuracao(id=1)
        db.add(cfg)
        db.flush()
    return cfg


def garantir_regua_padrao(db: Session) -> None:
    """Cria as etapas padrão na primeira vez. Se o dono apagar tudo depois, não voltam."""
    cfg = configuracao(db)
    if cfg.regua_criada:
        return
    if db.scalar(select(func.count(EtapaRegua.id))) == 0:
        for dias, nome, acao, texto_padrao in ETAPAS_PADRAO:
            db.add(EtapaRegua(dias=dias, nome=nome, acao=acao, texto=texto_padrao))
    cfg.regua_criada = True
    db.flush()


def variaveis_desconhecidas(texto_etapa: str) -> list[str]:
    return sorted({v for v in _VARIAVEL.findall(texto_etapa) if v not in VARIAVEIS})


def dia_util(cfg: Configuracao, dia: date) -> bool:
    return dia.weekday() in (cfg.cobranca_dias_semana or []) and dia.isoformat() not in (
        cfg.cobranca_feriados or []
    )


def dentro_do_horario(cfg: Configuracao, momento: datetime) -> bool:
    return dia_util(cfg, momento.date()) and (
        cfg.cobranca_hora_inicio <= momento.hour < cfg.cobranca_hora_fim
    )


# ---------- texto


def situacao_vencimento(dias: int) -> str:
    """dias = hoje − vencimento."""
    if dias < -1:
        return f"vence em {-dias} dias"
    if dias == -1:
        return "vence amanhã"
    if dias == 0:
        return "vence hoje"
    if dias == 1:
        return "venceu ontem"
    return f"venceu há {dias} dias"


def valor_atualizado(parcela: Parcela, dia: date) -> str:
    """Valor com juros e multa só como o Asaas informou; sem o número do Asaas, diz que os
    encargos são calculados no pagamento (o sistema não calcula juros para cobrar)."""
    if parcela.valor_atualizado:
        return f"{cob._moeda(parcela.valor_atualizado)} (com multa e juros)"
    encargos = cob.descrever_encargos(parcela.cobranca)
    if (dia - parcela.vencimento).days > 0 and encargos:
        return f"{cob._moeda(parcela.valor)} + {encargos} (calculados no pagamento)"
    return cob._moeda(parcela.valor)


def contexto(parcela: Parcela, dia: date, pix: str) -> dict[str, str]:
    venda = parcela.venda
    dias = (dia - parcela.vencimento).days
    nome = venda.cliente.nome.strip()
    numero, total = cob.numero_e_total(parcela)
    return {
        "nome": nome,
        "primeiro_nome": nome.split()[0] if nome else nome,
        "valor": cob._moeda(parcela.valor),
        "valor_atualizado": valor_atualizado(parcela, dia),
        "vencimento": parcela.vencimento.strftime("%d/%m/%Y"),
        "situacao_vencimento": situacao_vencimento(dias),
        "dias_atraso": str(max(dias, 0)),
        "numero": numero,
        "total_parcelas": total,
        "veiculo": f"{venda.veiculo.marca} {venda.veiculo.modelo}",
        "pix": pix,
        "link": parcela.link_fatura or "(link da fatura indisponível)",
    }


def renderizar(texto_etapa: str, valores: dict[str, str]) -> str:
    return _VARIAVEL.sub(lambda m: valores.get(m.group(1), m.group(0)), texto_etapa)


# ---------- quem recebe o quê


def etapa_da_vez(etapas: list[EtapaRegua], dias: int) -> EtapaRegua | None:
    """A última etapa cujo dia já chegou (etapas em ordem de `dias`)."""
    da_vez = None
    for etapa in etapas:
        if etapa.dias <= dias:
            da_vez = etapa
    return da_vez


def motivo_pausa(parcela: Parcela, dia: date, acao: AcaoEtapa) -> str | None:
    if not parcela.em_aberto:
        return "parcela paga"
    if parcela.promessa_ate is not None and parcela.promessa_ate >= dia:
        return f"promessa de pagamento até {parcela.promessa_ate.strftime('%d/%m/%Y')}"
    cobranca = parcela.cobranca
    for acordo in cobranca.acordos:
        if acordo.status in ACORDO_EM_NEGOCIACAO and parcela.id in (acordo.parcela_ids or []):
            return f"em negociação (acordo nº {acordo.id})"
    acordo = parcela.acordo if parcela.acordo_id else None
    if (
        acordo is not None
        and acordo.status == StatusAcordo.ativo
        and (dia - parcela.vencimento).days > 0
    ):
        return f"acordo nº {acordo.id} em dia: a régua só volta se o acordo quebrar"
    if acao == AcaoEtapa.alerta_interno:
        return None
    if cobranca.regua_pausada:
        return "régua pausada" + (
            f" ({cobranca.regua_pausada_motivo})" if cobranca.regua_pausada_motivo else ""
        )
    if parcela.contestada:
        return "parcela contestada"
    if parcela.venda.cliente.cobranca_optout:
        return "cliente pediu para não receber cobrança"
    return None


@dataclass
class Disparo:
    """Uma linha do resultado da régua (gravada ou simulada)."""

    dia: date
    venda_id: int
    parcela_id: int
    parcela: str  # "2/3"
    cliente: str
    telefone: str | None
    etapa: str
    etapa_dias: int
    acao: AcaoEtapa
    status: str  # registrado | enviado | falhou | sem_telefone | ligacao_pendente | alerta |
    #              simulado | pausada
    texto: str
    detalhe: str | None = None


def _candidatas(db: Session, dia: date, menor_dia: int) -> list[Parcela]:
    # Vendas importadas do Asaas: a régua só corre nelas depois que a TI libera para a equipe.
    liberadas = db.scalar(
        select(Configuracao.asaas_importadas_liberadas_em).where(Configuracao.id == 1)
    )
    importadas = true() if liberadas is not None else Venda.importada.is_(False)
    return list(
        db.scalars(
            select(Parcela)
            .join(Parcela.cobranca)
            .join(Cobranca.venda)
            .where(
                Parcela.situacao.in_(PARCELA_EM_ABERTO),
                Cobranca.status == StatusCobranca.criada,
                Venda.status == StatusVenda.ativa,
                Parcela.vencimento <= dia - timedelta(days=menor_dia),
                importadas,
            )
            .options(
                selectinload(Parcela.cobranca).selectinload(Cobranca.parcelas),
                selectinload(Parcela.cobranca).selectinload(Cobranca.acordos),
                selectinload(Parcela.acordo),
                selectinload(Parcela.venda).selectinload(Venda.cliente),
                selectinload(Parcela.venda).selectinload(Venda.veiculo),
            )
            .order_by(Parcela.vencimento, Parcela.id)
        )
    )


def _pix(db: Session, parcela: Parcela) -> tuple[str, str | None]:
    try:
        return cob.obter_pix(db, parcela), None
    except ErroAsaas as erro:
        return "(Pix indisponível agora: use o link da fatura)", f"Pix: {erro.mensagem}"


def rodar_regua(
    db: Session,
    dia: date,
    *,
    momento: datetime | None = None,
    canal: Canal | None = None,
    gravar: bool = True,
    incluir_pausadas: bool = False,
) -> list[Disparo]:
    """Roda a régua para o dia `dia`. Com `momento`, respeita o horário comercial (fora dele
    não faz nada); sem ele (simulação), só confere se é dia útil.

    `gravar=False`: não chama o canal nem faz commit (o chamador desfaz a transação).
    """
    cfg = configuracao(db)
    garantir_regua_padrao(db)
    if momento is not None and not dentro_do_horario(cfg, momento):
        return []
    if not dia_util(cfg, dia):
        return []
    etapas = list(
        db.scalars(select(EtapaRegua).where(EtapaRegua.ativa.is_(True)).order_by(EtapaRegua.dias))
    )
    if not etapas:
        return []
    canal = canal or obter_canal()
    ja = {(p, e) for p, e in db.execute(select(DisparoRegua.parcela_id, DisparoRegua.etapa_id))}
    resultado: list[Disparo] = []
    for parcela in _candidatas(db, dia, etapas[0].dias):
        dias = (dia - parcela.vencimento).days
        etapa = etapa_da_vez(etapas, dias)
        if etapa is None or (parcela.id, etapa.id) in ja:
            continue
        venda = parcela.venda
        cliente = venda.cliente
        base = dict(
            dia=dia,
            venda_id=venda.id,
            parcela_id=parcela.id,
            parcela="/".join(cob.numero_e_total(parcela)),
            cliente=cliente.nome,
            telefone=cliente.telefone,
            etapa=etapa.nome,
            etapa_dias=etapa.dias,
            acao=etapa.acao,
        )
        pausa = motivo_pausa(parcela, dia, etapa.acao)
        if pausa:
            if incluir_pausadas:
                resultado.append(Disparo(**base, status="pausada", texto="", detalhe=pausa))
            continue

        detalhe = None
        pix = ""
        if etapa.acao == AcaoEtapa.mensagem and "{pix}" in etapa.texto:
            pix, detalhe = _pix(db, parcela)
        texto_final = renderizar(etapa.texto, contexto(parcela, dia, pix))
        disparo = DisparoRegua(
            parcela_id=parcela.id,
            etapa_id=etapa.id,
            dia=dia,
            acao=etapa.acao,
            canal=canal.nome,
            status="pendente",
            texto=texto_final,
        )
        try:
            with db.begin_nested():
                db.add(disparo)
                db.flush()
        except IntegrityError:
            continue  # outra execução disparou esta etapa agora mesmo
        ja.add((parcela.id, etapa.id))

        if etapa.acao == AcaoEtapa.mensagem:
            if not cliente.telefone:
                status, detalhe = "sem_telefone", "Cliente sem telefone cadastrado."
            elif not gravar:
                status = "simulado"
            else:
                envio = canal.enviar(Mensagem(cliente.telefone, texto_final, venda.id, parcela.id))
                status = envio.status
                detalhe = "; ".join(filter(None, [envio.detalhe, detalhe]))
            frase = {
                "registrado": "Mensagem registrada (não enviada: WhatsApp ainda não ligado)",
                "enviado": "Mensagem enviada",
                "falhou": "Falha ao enviar a mensagem",
                "sem_telefone": "Mensagem não enviada: cliente sem telefone",
                "simulado": "Mensagem (simulação)",
            }[status]
        elif etapa.acao == AcaoEtapa.ligacao:
            parcela.ligacao_pendente = True
            status, frase = "ligacao_pendente", "Ligação pendente"
        else:
            status, frase = "alerta", "Alerta interno"
        disparo.status = status
        disparo.detalhe = detalhe[:300] if detalhe else None
        cob.registrar(
            db,
            f"regua_{etapa.acao.value}",
            f"{etapa.nome} (D{etapa.dias:+d}), {cob.rotulo_parcela(parcela).lower()}: {frase}.",
            origem="regua",
            venda_id=venda.id,
            parcela_id=parcela.id,
            cliente_id=cliente.id,
            dados={
                "etapa_id": etapa.id,
                "dia": dia.isoformat(),
                "canal": canal.nome,
                "status": status,
                "texto": texto_final,
            },
        )
        resultado.append(Disparo(**base, status=status, texto=texto_final, detalhe=detalhe))
        if gravar:
            db.commit()
    if gravar:
        db.commit()
    return resultado


def simular(db: Session, desde: date, ate: date, *, gravar: bool = False) -> list[Disparo]:
    """Roda a régua dia a dia de `desde` até `ate` (datas simuladas). Sem `gravar`, nada fica
    no banco: tudo é desfeito no fim. Recusada em produção por quem chama."""
    if ate < desde:
        raise ValueError("A data final da simulação é anterior à inicial.")
    if (ate - desde).days > 400:
        raise ValueError("Simule no máximo 400 dias de uma vez.")
    resultado: list[Disparo] = []
    pausas_vistas: set[tuple[int, str, str | None]] = set()
    try:
        dia = desde
        while dia <= ate:
            acordos.verificar_acordos(db, dia, gravar=gravar)  # quebra do acordo no dia
            for item in rodar_regua(db, dia, gravar=gravar, incluir_pausadas=True):
                if item.status == "pausada":  # a mesma pausa aparece uma vez só
                    chave = (item.parcela_id, item.etapa, item.detalhe)
                    if chave in pausas_vistas:
                        continue
                    pausas_vistas.add(chave)
                resultado.append(item)
            dia += timedelta(days=1)
    finally:
        if not gravar:
            db.rollback()
    return resultado


# ---------- trava (duas execuções ao mesmo tempo)


@contextmanager
def trava(chave: int = TRAVA_COBRANCA) -> Iterator[bool]:
    """Trava do Postgres (pg_try_advisory_lock) numa conexão própria: devolve False se outra
    execução (outro processo do agendador, ou "rodar agora" na tela) já está rodando."""
    with engine.connect() as conexao:
        obtida = bool(
            conexao.execute(text("SELECT pg_try_advisory_lock(:k)"), {"k": chave}).scalar()
        )
        try:
            yield obtida
        finally:
            if obtida:
                conexao.execute(text("SELECT pg_advisory_unlock(:k)"), {"k": chave})
            conexao.commit()
