"""Linha do veículo (contrato, cláusula 1, item 4): etapas, débitos da compra, transferência
pelo comprador, gravame e RENAVE.

- Etapas: cada mudança de `Veiculo.situacao` grava a entrada na etapa (`veiculo_etapas`), por
  um listener do SQLAlchemy (como o audit log): vale para tela, quadro, assistente e venda.
- Débitos da compra (IPVA, licenciamento, multas): alerta à equipe em 15, 7 e 0 dias do prazo;
  débito aberto impede "à venda" (`motivo_bloqueio_a_venda`, chamado pela regra da edição);
  pago, vira custo do veículo.
- Transferência: prazo de 30 dias da data da venda; lembretes ao comprador (etapas editáveis
  pelo dono, padrão nos dias 10, 20 e 25) pelo canal da cobrança (`app/canais.py`) e alerta
  interno no dia 30. Notificação extrajudicial: modelo editável, preenchido com a venda.
- Gravame: quando a última parcela do carnê da loja é quitada (webhook, conciliação ou
  qualquer outro caminho que grave a parcela pelo ORM), o gravame registrado passa a
  "baixa pendente" e sai o aviso "fazer a baixa na Tecnobank" (ou "na B3", quando foi
  registrado pela API da B3: `app/gravame_b3.py`), uma vez só. Ponto único: o listener deste
  módulo; a cobrança (`app/cobranca.py`) não sabe que isto existe.
- RENAVE: entrada (no veículo) e saída (na venda), só anotadas aqui; sem integração.

Os avisos (`avisos_linha`) têm chave única: o agendador (`app/tarefas.py`) pode rodar quantas
vezes for, com datas simuladas, que nada sai duas vezes. "Hoje" é sempre parâmetro.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from typing import Any

from sqlalchemy import event, func, insert, select
from sqlalchemy import inspect as sa_inspect
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, selectinload

from app import procedencia, regua
from app.canais import Canal, Mensagem, obter_canal
from app.config import obter_config
from app.models import (
    PARCELA_EM_ABERTO,
    SITUACOES_EM_ESTOQUE,
    AcaoEtapa,
    AvisoLinha,
    Cobranca,
    ConfiguracaoLinha,
    DebitoVeiculo,
    EtapaTransferencia,
    EtapaVeiculo,
    FormaPagamento,
    Parcela,
    PosVenda,
    Situacao,
    SituacaoDebito,
    SituacaoGravame,
    SituacaoParcela,
    StatusVenda,
    TipoDebito,
    Veiculo,
    Venda,
)
from app.tempo import hoje

PRAZO_TRANSFERENCIA = 30  # dias da data da venda (contrato)
MARCOS_DEBITO = (15, 7, 0)  # dias antes do prazo do débito
ONDE_BAIXAR_GRAVAME = "Tecnobank"
ONDE_REGISTRAR_GRAVAME = "B3"


def onde_baixar(pos: PosVenda) -> str:
    """Gravame registrado pela API da B3 (com número de apontamento): a baixa sai pelo sistema,
    na B3. Senão, como sempre, na Tecnobank."""
    return "B3" if pos.gravame_b3_apontamento is not None else ONDE_BAIXAR_GRAVAME


TIPO_DEBITO = {
    TipoDebito.ipva: "IPVA",
    TipoDebito.licenciamento: "Licenciamento",
    TipoDebito.multa: "Multa",
    TipoDebito.outro: "Outro débito",
}


def _moeda(valor: Decimal) -> str:
    texto = f"{valor:,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")
    return f"R$ {texto}"


def _data(dia: date | None) -> str:
    return dia.strftime("%d/%m/%Y") if dia else "—"


def _dias(n: int) -> str:
    return f"{n} dia" if n == 1 else f"{n} dias"


def quando(falta: int, *, verbo: str = "vence") -> str:
    """falta = prazo − hoje → "vence em 3 dias", "vence hoje", "venceu há 2 dias"."""
    if falta > 1:
        return f"{verbo} em {falta} dias"
    if falta == 1:
        return f"{verbo} amanhã"
    if falta == 0:
        return f"{verbo} hoje"
    passado = "venceu" if verbo == "vence" else verbo
    return f"{passado} há {_dias(-falta)}"


# ---------- etapas e quitação do carnê (listeners do SQLAlchemy)


def _ao_flush(session: Session, _contexto: Any) -> None:
    """Depois de cada flush: grava a entrada na etapa dos veículos que mudaram de situação e
    anota as vendas que tiveram parcela paga agora (conferidas logo depois do flush)."""
    usuario = session.info.get("usuario")
    linhas = []
    for obj in list(session.new) + list(session.dirty):
        if not isinstance(obj, Veiculo):
            continue
        if obj not in session.new and not sa_inspect(obj).attrs.situacao.history.has_changes():
            continue
        desde = obj.__dict__.get("situacao_desde")
        linhas.append(
            {
                "veiculo_id": obj.id,
                "situacao": Situacao(obj.situacao).value,
                "entrou_em": desde if isinstance(desde, datetime) else datetime.now(UTC),
                "usuario_id": usuario.id if usuario else None,
                "usuario_nome": usuario.nome if usuario else None,
            }
        )
    if linhas:
        session.connection().execute(insert(EtapaVeiculo.__table__), linhas)

    vendas = session.info.setdefault("linha_parcelas_pagas", set())
    for obj in list(session.new) + list(session.dirty):
        if isinstance(obj, Parcela) and obj.situacao == SituacaoParcela.paga:
            historico = sa_inspect(obj).attrs.situacao.history
            if obj in session.new or historico.added:
                vendas.add(obj.venda_id)


def _depois_do_flush(session: Session, _contexto: Any) -> None:
    vendas = session.info.pop("linha_parcelas_pagas", None)
    if not vendas:
        return
    with session.no_autoflush:
        for venda_id in sorted(v for v in vendas if v is not None):
            conferir_quitacao(session, venda_id)


def instalar(fabrica_sessao: Any) -> None:
    for nome, funcao in (("after_flush", _ao_flush), ("after_flush_postexec", _depois_do_flush)):
        if not event.contains(fabrica_sessao, nome, funcao):
            event.listen(fabrica_sessao, nome, funcao)


# ---------- avisos (idempotentes)


@dataclass
class Aviso:
    """Uma linha do resultado do agendador (gravada ou simulada)."""

    dia: date
    tipo: str  # debito | transferencia | gravame
    para: str  # equipe | comprador
    veiculo: str
    status: str  # alerta | registrado | enviado | falhou | sem_telefone | simulado
    texto: str
    venda_id: int | None = None
    detalhe: str | None = None


def _ja_avisado(db: Session, chave: str) -> bool:
    return db.scalar(select(AvisoLinha.id).where(AvisoLinha.chave == chave)) is not None


def _gravar_aviso(db: Session, **campos: Any) -> AvisoLinha | None:
    """Grava o aviso; None se a mesma chave já foi gravada (agora mesmo, por outra execução)."""
    aviso = AvisoLinha(**campos)
    try:
        with db.begin_nested():
            db.add(aviso)
            db.flush()
    except IntegrityError:
        return None
    return aviso


# ---------- gravame: baixa quando o carnê da loja é quitado


def carne_quitado(db: Session, venda_id: int) -> bool:
    """Todas as parcelas do carnê da loja pagas (nenhuma em aberto e ao menos uma paga)."""
    abertas = db.scalar(
        select(func.count(Parcela.id)).where(
            Parcela.venda_id == venda_id, Parcela.situacao.in_(PARCELA_EM_ABERTO)
        )
    )
    pagas = db.scalar(
        select(func.count(Parcela.id)).where(
            Parcela.venda_id == venda_id, Parcela.situacao == SituacaoParcela.paga
        )
    )
    return abertas == 0 and pagas > 0


def conferir_quitacao(db: Session, venda_id: int, dia: date | None = None) -> bool:
    """Carnê da loja quitado e gravame registrado: passa para "baixa pendente" e grava o aviso
    "fazer a baixa na Tecnobank" (uma vez só por venda). Chamada depois de toda parcela paga e
    quando alguém registra o gravame. Devolve True se avisou agora."""
    venda = db.get(Venda, venda_id)
    if venda is None or venda.status != StatusVenda.ativa:
        return False
    if db.scalar(select(Cobranca.id).where(Cobranca.venda_id == venda_id)) is None:
        return False  # só o carnê da loja: no financiamento, quem dá baixa é o banco
    pos = db.scalar(select(PosVenda).where(PosVenda.venda_id == venda_id))
    if (
        pos is None
        or pos.gravame_situacao != SituacaoGravame.registrado
        or pos.gravame_baixa_avisada_em is not None
        or not carne_quitado(db, venda_id)
    ):
        return False
    veiculo = venda.veiculo
    pos.gravame_situacao = SituacaoGravame.baixa_pendente
    pos.gravame_baixa_avisada_em = datetime.now(UTC)
    contrato = f", contrato {pos.gravame_contrato}" if pos.gravame_contrato else ""
    texto = (
        f"Carnê quitado: fazer a baixa do gravame na {onde_baixar(pos)} — "
        f"{veiculo.descricao}, venda nº {venda.id} para {venda.cliente.nome}{contrato}."
    )
    db.add(
        AvisoLinha(
            chave=f"gravame_baixa:{venda.id}",
            tipo="gravame",
            para="equipe",
            veiculo_id=veiculo.id,
            venda_id=venda.id,
            dia=dia or hoje(),
            canal="interno",
            status="alerta",
            texto=texto,
        )
    )
    return True


# ---------- débitos


def debitos_abertos(db: Session, veiculo_id: int) -> list[DebitoVeiculo]:
    return list(
        db.scalars(
            select(DebitoVeiculo)
            .where(
                DebitoVeiculo.veiculo_id == veiculo_id,
                DebitoVeiculo.situacao == SituacaoDebito.aberto,
            )
            .order_by(DebitoVeiculo.prazo, DebitoVeiculo.id)
        )
    )


def motivo_bloqueio_a_venda(db: Session | None, veiculo: Veiculo) -> str | None:
    """Por que o veículo não pode ir "à venda" por causa de débito em aberto (None: pode)."""
    if db is None or veiculo.id is None:
        return None  # veículo ainda não cadastrado não tem débito
    return frase_bloqueio(debitos_abertos(db, veiculo.id))


def frase_bloqueio(abertos: list[DebitoVeiculo]) -> str | None:
    if not abertos:
        return None
    lista = ", ".join(f"{d.descricao} (prazo {_data(d.prazo)})" for d in abertos[:3])
    if len(abertos) > 3:
        lista += f" e mais {len(abertos) - 3}"
    return (
        f"Veículo com débito em aberto não vai à venda: {lista}. "
        "Marque o débito como pago na linha do veículo antes de colocar à venda."
    )


def _texto_debito(debito: DebitoVeiculo, veiculo: Veiculo, falta: int) -> str:
    texto = (
        f"{debito.descricao} de {veiculo.descricao}: {quando(falta)} "
        f"({_data(debito.prazo)}), {_moeda(debito.valor)}."
    )
    if veiculo.situacao in SITUACOES_EM_ESTOQUE:
        texto += " Com débito em aberto o veículo não vai à venda."
    return texto


def _avisos_debitos(db: Session, dia: date) -> list[Aviso]:
    resultado: list[Aviso] = []
    abertos = db.scalars(
        select(DebitoVeiculo)
        .where(
            DebitoVeiculo.situacao == SituacaoDebito.aberto,
            DebitoVeiculo.prazo <= dia + timedelta(days=max(MARCOS_DEBITO)),
        )
        .options(selectinload(DebitoVeiculo.veiculo))
        .order_by(DebitoVeiculo.prazo, DebitoVeiculo.id)
    ).all()
    for debito in abertos:
        falta = (debito.prazo - dia).days
        marco = min(m for m in MARCOS_DEBITO if falta <= m)  # o último marco que já chegou
        chave = f"debito:{debito.id}:{debito.prazo.isoformat()}:{marco}"
        if _ja_avisado(db, chave):
            continue
        veiculo = debito.veiculo
        texto = _texto_debito(debito, veiculo, falta)
        if _gravar_aviso(
            db,
            chave=chave,
            tipo="debito",
            para="equipe",
            veiculo_id=veiculo.id,
            debito_id=debito.id,
            dia=dia,
            canal="interno",
            status="alerta",
            texto=texto,
        ):
            resultado.append(Aviso(dia, "debito", "equipe", veiculo.descricao, "alerta", texto))
    return resultado


# ---------- transferência pelo comprador

VARIAVEIS_TRANSFERENCIA: dict[str, str] = {
    "nome": "nome completo do comprador",
    "primeiro_nome": "primeiro nome do comprador",
    "veiculo": "veículo vendido (marca e modelo)",
    "placa": "placa do veículo",
    "data_venda": "data da venda (DD/MM/AAAA)",
    "prazo": "fim do prazo de 30 dias (DD/MM/AAAA)",
    "dias_restantes": "dias que faltam para o fim do prazo (0 se venceu)",
    "situacao_prazo": "“vence em 10 dias”, “vence hoje”, “venceu há 2 dias”",
}

ETAPAS_TRANSFERENCIA_PADRAO: list[tuple[int, str, AcaoEtapa, str]] = [
    (
        10,
        "Lembrete (dia 10)",
        AcaoEtapa.mensagem,
        "Olá, {primeiro_nome}! Aqui é da RC Motos. Obrigado pela compra do seu {veiculo}! "
        "Passando para lembrar que a transferência para o seu nome precisa ser feita até "
        "{prazo} (30 dias da compra, feita em {data_venda}). Se tiver dúvida sobre a "
        "documentação, é só responder esta mensagem.",
    ),
    (
        20,
        "Lembrete (dia 20)",
        AcaoEtapa.mensagem,
        "Olá, {primeiro_nome}! O prazo para transferir o {veiculo} (placa {placa}) para o seu "
        "nome {situacao_prazo} ({prazo}). Se já transferiu, por favor nos mande uma foto do "
        "documento novo.",
    ),
    (
        25,
        "Lembrete (dia 25)",
        AcaoEtapa.mensagem,
        "{primeiro_nome}, faltam {dias_restantes} dias para o fim do prazo de transferência do "
        "{veiculo} (placa {placa}): {prazo}. Precisamos que a transferência seja feita dentro "
        "do prazo. Se já transferiu, nos mande uma foto do documento. Qualquer dúvida, "
        "responda esta mensagem.",
    ),
    (
        30,
        "Prazo vencido (alerta interno)",
        AcaoEtapa.alerta_interno,
        "Prazo de transferência vencido: {nome} não transferiu o {veiculo} (placa {placa}), "
        "vendido em {data_venda}. Falar com o comprador e, se preciso, gerar a notificação "
        "extrajudicial.",
    ),
]


def configuracao_linha(db: Session) -> ConfiguracaoLinha:
    cfg = db.get(ConfiguracaoLinha, 1)
    if cfg is None:
        cfg = ConfiguracaoLinha(id=1)
        db.add(cfg)
        db.flush()
    return cfg


def garantir_etapas_padrao(db: Session) -> None:
    """Cria os lembretes padrão na primeira vez (se o dono desativar, continuam desativados)."""
    cfg = configuracao_linha(db)
    if cfg.transferencia_etapas_criadas:
        return
    if db.scalar(select(func.count(EtapaTransferencia.id))) == 0:
        for dias, nome, acao, texto in ETAPAS_TRANSFERENCIA_PADRAO:
            db.add(EtapaTransferencia(dias=dias, nome=nome, acao=acao, texto=texto))
    cfg.transferencia_etapas_criadas = True
    db.flush()


def prazo_transferencia(venda: Venda) -> date:
    return venda.data_venda + timedelta(days=PRAZO_TRANSFERENCIA)


def contexto_transferencia(venda: Venda, dia: date) -> dict[str, str]:
    nome = venda.cliente.nome.strip()
    prazo = prazo_transferencia(venda)
    falta = (prazo - dia).days
    return {
        "nome": nome,
        "primeiro_nome": nome.split()[0] if nome else nome,
        "veiculo": f"{venda.veiculo.marca} {venda.veiculo.modelo}",
        "placa": venda.veiculo.placa or "sem placa",
        "data_venda": _data(venda.data_venda),
        "prazo": _data(prazo),
        "dias_restantes": str(max(falta, 0)),
        "situacao_prazo": quando(falta),
    }


_VARIAVEL = re.compile(r"\{(\w+)\}")


def renderizar(texto: str, valores: dict[str, str]) -> str:
    return _VARIAVEL.sub(lambda m: valores.get(m.group(1), m.group(0)), texto)


def variaveis_desconhecidas(texto: str, conhecidas: dict[str, str]) -> list[str]:
    return sorted({v for v in _VARIAVEL.findall(texto) if v not in conhecidas})


def _vendas_sem_transferencia(db: Session, dia: date) -> list[Venda]:
    transferidas = select(PosVenda.venda_id).where(PosVenda.transferido_em.is_not(None))
    return list(
        db.scalars(
            select(Venda)
            .where(
                Venda.status == StatusVenda.ativa,
                Venda.importada.is_(False),  # venda de antes do sistema: fora da linha
                Venda.data_venda <= dia,
                Venda.id.not_in(transferidas),
            )
            .options(selectinload(Venda.cliente), selectinload(Venda.veiculo))
            .order_by(Venda.data_venda, Venda.id)
        )
    )


def _avisos_transferencia(
    db: Session, dia: date, canal: Canal, pode_mensagem: bool, gravar: bool
) -> list[Aviso]:
    garantir_etapas_padrao(db)
    etapas = list(
        db.scalars(
            select(EtapaTransferencia)
            .where(EtapaTransferencia.ativa.is_(True))
            .order_by(EtapaTransferencia.dias)
        )
    )
    if not etapas:
        return []
    resultado: list[Aviso] = []
    for venda in _vendas_sem_transferencia(db, dia):
        dias = (dia - venda.data_venda).days
        # A última etapa que já chegou: uma atropelada pela seguinte não sai mais (nada de
        # rajada de lembretes atrasados), como na régua de cobrança.
        etapa = next((e for e in reversed(etapas) if e.dias <= dias), None)
        if etapa is None:
            continue
        chave = f"transferencia:{venda.id}:{etapa.id}"
        if _ja_avisado(db, chave):
            continue
        mensagem = etapa.acao == AcaoEtapa.mensagem
        if mensagem and not pode_mensagem:
            continue  # fora do horário: fica para o próximo horário útil, se ainda for a vez
        texto = renderizar(etapa.texto, contexto_transferencia(venda, dia))
        cliente = venda.cliente
        detalhe = None
        if not mensagem:
            para, nome_canal, status = "equipe", "interno", "alerta"
        elif not cliente.telefone:
            para, nome_canal, status = "comprador", canal.nome, "sem_telefone"
            detalhe = "Comprador sem telefone cadastrado."
        else:
            para, nome_canal, status = "comprador", canal.nome, "pendente"
        aviso = _gravar_aviso(
            db,
            chave=chave,
            tipo="transferencia",
            para=para,
            veiculo_id=venda.veiculo_id,
            venda_id=venda.id,
            dia=dia,
            canal=nome_canal,
            status=status,
            texto=texto,
        )
        if aviso is None:
            continue
        if status == "pendente":
            if gravar:
                envio = canal.enviar(
                    Mensagem(cliente.telefone, texto, venda.id, assunto="transferencia")
                )
                status, detalhe = envio.status, envio.detalhe
            else:
                status = "simulado"
            aviso.status = status
            aviso.detalhe = detalhe[:300] if detalhe else None
        resultado.append(
            Aviso(
                dia,
                "transferencia",
                para,
                venda.veiculo.descricao,
                status,
                texto,
                venda_id=venda.id,
                detalhe=detalhe,
            )
        )
        if gravar:
            db.commit()
    return resultado


# ---------- agendador


def rodar_avisos(
    db: Session,
    dia: date,
    *,
    momento: datetime | None = None,
    canal: Canal | None = None,
    gravar: bool = True,
) -> list[Aviso]:
    """Avisos da linha do veículo para o dia `dia` (pode ser simulado).

    Alertas internos (débitos, prazo da transferência) saem em qualquer horário. Mensagens ao
    comprador seguem o horário comercial da régua de cobrança: com `momento`, só dentro dele;
    sem `momento` (simulação), só em dia útil. `gravar=False`: não chama o canal nem faz commit
    (quem chama desfaz a transação).
    """
    cfg = regua.configuracao(db)
    if momento is not None:
        pode_mensagem = regua.dentro_do_horario(cfg, momento)
    else:
        pode_mensagem = regua.dia_util(cfg, dia)
    canal = canal or obter_canal()
    resultado = _avisos_debitos(db, dia)
    if gravar:
        db.commit()
    resultado += _avisos_transferencia(db, dia, canal, pode_mensagem, gravar)
    if gravar:
        db.commit()
    return resultado


def simular(db: Session, desde: date, ate: date, *, gravar: bool = False) -> list[Aviso]:
    """Roda os avisos dia a dia de `desde` até `ate`. Sem `gravar`, tudo é desfeito no fim."""
    if ate < desde:
        raise ValueError("A data final da simulação é anterior à inicial.")
    if (ate - desde).days > 400:
        raise ValueError("Simule no máximo 400 dias de uma vez.")
    resultado: list[Aviso] = []
    try:
        dia = desde
        while dia <= ate:
            resultado += rodar_avisos(db, dia, gravar=gravar)
            dia += timedelta(days=1)
    finally:
        if not gravar:
            db.rollback()
    return resultado


# ---------- pendências (quadro, painel, página do veículo)

GRAVIDADES = ("vermelho", "laranja", "amarelo", "cinza")


@dataclass
class Pendencia:
    tipo: str  # debito | debito_a_venda | sem_laudo | transferencia | gravame | renave_entrada
    #            | renave_saida
    gravidade: str  # vermelho | laranja | amarelo | cinza
    titulo: str
    veiculo_id: int
    veiculo: str
    venda_id: int | None = None
    prazo: date | None = None
    detalhe: str | None = None
    ordem: tuple = field(default=(), repr=False)


def _gravidade_prazo(falta: int, laranja: int, amarelo: int) -> str:
    if falta <= 0:
        return "vermelho"
    if falta <= laranja:
        return "laranja"
    if falta <= amarelo:
        return "amarelo"
    return "cinza"


def pendencias_do_veiculo(
    veiculo: Veiculo,
    pos: PosVenda | None,
    dia: date,
    *,
    ver_pos_venda: bool,
    ver_valores: bool,
) -> list[Pendencia]:
    """O que falta na linha deste veículo. `veiculo` com débitos, laudos e vendas carregados."""
    if veiculo.importado:  # veículo de venda importada do Asaas: fora da linha
        return []
    itens: list[Pendencia] = []
    base = {"veiculo_id": veiculo.id, "veiculo": veiculo.descricao}

    abertos = [d for d in veiculo.debitos if d.situacao == SituacaoDebito.aberto]
    if abertos and veiculo.situacao == Situacao.a_venda:
        itens.append(
            Pendencia(
                "debito_a_venda",
                "vermelho",
                "À venda com débito em aberto",
                detalhe="Lançado depois de pôr à venda: pague o débito ou tire o veículo de "
                "“à venda”.",
                **base,
            )
        )
    for d in abertos:
        falta = (d.prazo - dia).days
        valor = f" · {_moeda(d.valor)}" if ver_valores else ""
        itens.append(
            Pendencia(
                "debito",
                _gravidade_prazo(falta, 7, 15),
                f"{d.descricao}: {quando(falta)}",
                prazo=d.prazo,
                detalhe=f"Prazo {_data(d.prazo)}{valor}",
                **base,
            )
        )

    if veiculo.situacao == Situacao.a_venda and procedencia.laudo_valido(veiculo) is None:
        itens.append(Pendencia("sem_laudo", "amarelo", "Sem laudo de procedência", **base))

    concluido = veiculo.situacao == Situacao.concluido
    if veiculo.renave_entrada_em is None and not concluido:
        itens.append(Pendencia("renave_entrada", "amarelo", "Entrada no RENAVE pendente", **base))

    venda = veiculo.venda_ativa
    if venda is not None:
        base["venda_id"] = venda.id
        if not concluido and (pos is None or pos.renave_saida_em is None):
            itens.append(Pendencia("renave_saida", "laranja", "Saída no RENAVE pendente", **base))
        if ver_pos_venda:
            if not concluido and (pos is None or pos.transferido_em is None):
                prazo = prazo_transferencia(venda)
                falta = (prazo - dia).days
                itens.append(
                    Pendencia(
                        "transferencia",
                        _gravidade_prazo(falta, 5, 10),
                        f"Transferência: {quando(falta, verbo='prazo vence')}"
                        if falta >= 0
                        else f"Transferência: prazo venceu há {_dias(-falta)}",
                        prazo=prazo,
                        detalhe=f"Comprador: {venda.cliente.nome} · venda em "
                        f"{_data(venda.data_venda)}",
                        **base,
                    )
                )
            if pos is not None and pos.gravame_situacao == SituacaoGravame.baixa_pendente:
                contrato = f"contrato {pos.gravame_contrato} · " if pos.gravame_contrato else ""
                itens.append(
                    Pendencia(
                        "gravame",
                        "vermelho",
                        f"Fazer a baixa do gravame na {onde_baixar(pos)}",
                        detalhe=f"{contrato}carnê quitado · comprador {venda.cliente.nome}",
                        **base,
                    )
                )
    for p in itens:
        p.ordem = (GRAVIDADES.index(p.gravidade), p.prazo or date.max, p.veiculo_id)
    return sorted(itens, key=lambda p: p.ordem)


CARGA_VEICULO = (
    selectinload(Veiculo.debitos),
    selectinload(Veiculo.laudos),
    selectinload(Veiculo.fotos),
    selectinload(Veiculo.vendas).selectinload(Venda.cliente),
)


def pos_vendas(db: Session, venda_ids: list[int]) -> dict[int, PosVenda]:
    if not venda_ids:
        return {}
    return {
        p.venda_id: p for p in db.scalars(select(PosVenda).where(PosVenda.venda_id.in_(venda_ids)))
    }


def obter_pos_venda(db: Session, venda: Venda) -> PosVenda:
    """A linha de pós-venda da venda (criada na primeira vez que alguém mexe)."""
    pos = db.scalar(select(PosVenda).where(PosVenda.venda_id == venda.id))
    if pos is None:
        pos = PosVenda(venda=venda, gravame_situacao=SituacaoGravame.sem_gravame)
        db.add(pos)
    return pos


def tem_gravame(venda: Venda) -> bool:
    """Gravame só existe na venda com alienação: financiada pelo banco ou parcelada na loja."""
    return venda.forma in (FormaPagamento.financiado_banco, FormaPagamento.parcelado_loja)


def parado(veiculo: Veiculo, agora: datetime | None = None) -> bool:
    """Parado há muito tempo na mesma etapa (limite DIAS_PARADO_ALERTA, o mesmo do painel)."""
    if veiculo.situacao == Situacao.concluido:
        return False
    agora = agora or datetime.now(UTC)
    return (agora - veiculo.situacao_desde).days >= obter_config().dias_parado_alerta


# ---------- notificação extrajudicial (transferência não feita)

AVISO_MODELO_PROVISORIO = "MODELO PROVISÓRIO — substituir pelo modelo do advogado"

# Variáveis da notificação. As da loja (razão social, CNPJ, endereço, cidade) vêm do ambiente
# do site (LOJA_*) e são preenchidas na página de impressão; as outras vêm da venda.
VARIAVEIS_NOTIFICACAO: dict[str, str] = {
    "loja": "razão social da loja (LOJA_RAZAO_SOCIAL)",
    "cnpj": "CNPJ da loja (LOJA_CNPJ)",
    "endereco_loja": "endereço da loja (LOJA_ENDERECO)",
    "cidade_loja": "cidade da loja (LOJA_CIDADE)",
    "data_hoje": "data de hoje (DD/MM/AAAA)",
    "comprador": "nome do comprador",
    "cpf": "CPF/CNPJ do comprador",
    "endereco_comprador": "endereço do comprador",
    "veiculo": "veículo (marca, modelo e ano)",
    "cor": "cor do veículo",
    "placa": "placa",
    "chassi": "chassi",
    "renavam": "RENAVAM",
    "data_venda": "data da venda (DD/MM/AAAA)",
    "prazo": "fim do prazo de 30 dias para a transferência (DD/MM/AAAA)",
    "dias_vencido": "dias desde o fim do prazo",
}

MODELO_NOTIFICACAO_PROVISORIO = f"""{AVISO_MODELO_PROVISORIO}
(Rascunho do sistema, só para testar o preenchimento. Não envie antes da revisão do advogado \
da loja.)

NOTIFICAÇÃO EXTRAJUDICIAL

{{cidade_loja}}, {{data_hoje}}.

**NOTIFICANTE:** {{loja}}, CNPJ {{cnpj}}, com endereço em {{endereco_loja}}.

**NOTIFICADO(A):** {{comprador}}, CPF/CNPJ {{cpf}}, com endereço em {{endereco_comprador}}.

**ASSUNTO:** transferência de propriedade do veículo {{veiculo}}, cor {{cor}}, placa {{placa}}, \
chassi {{chassi}}, RENAVAM {{renavam}}.

Em {{data_venda}}, o(a) Notificado(a) comprou da Notificante o veículo descrito acima. O prazo \
de 30 (trinta) dias para a transferência da propriedade para o nome do(a) Notificado(a) \
terminou em {{prazo}}, e até esta data a Notificante não recebeu a comprovação da transferência.

Pela presente, a Notificante pede que o(a) Notificado(a) faça a transferência do veículo no \
órgão de trânsito e apresente o comprovante à Notificante no prazo de ____ (________) dias, \
contados do recebimento desta notificação.

[Fundamentação legal, consequências e providências: a definir pelo advogado da loja.]

Atenciosamente,


______________________________________
{{loja}}
CNPJ {{cnpj}}


Recebi esta notificação em ____/____/________.

______________________________________
{{comprador}}
"""


# O texto da notificação vem da biblioteca de modelos (`app/modelos_documento.py`, tipo
# "notificacao"); sem padrão, vale o provisório acima.


def valores_exemplo_notificacao(dia: date) -> dict[str, str | None]:
    """Valores ILUSTRATIVOS para a prévia do modelo sem venda escolhida."""
    venda = dia - timedelta(days=PRAZO_TRANSFERENCIA + 5)
    return {
        "data_hoje": _data(dia),
        "comprador": "Cliente Ilustrativo da Silva",
        "cpf": "000.000.000-00",
        "endereco_comprador": "Rua Exemplo, 100, Centro, Teresina/PI",
        "veiculo": "Honda CG 160 Fan 2022/2022",
        "cor": "Vermelha",
        "placa": "ABC-1D23",
        "chassi": "9C2KC0000NR000000",
        "renavam": "00000000000",
        "data_venda": _data(venda),
        "prazo": _data(venda + timedelta(days=PRAZO_TRANSFERENCIA)),
        "dias_vencido": "5",
    }


def _documento(valor: str | None) -> str | None:
    if not valor:
        return None
    if len(valor) == 11:
        return f"{valor[:3]}.{valor[3:6]}.{valor[6:9]}-{valor[9:]}"
    if len(valor) == 14:
        return f"{valor[:2]}.{valor[2:5]}.{valor[5:8]}/{valor[8:12]}-{valor[12:]}"
    return valor


def valores_notificacao(venda: Venda, dia: date) -> dict[str, str | None]:
    """Valores da venda para a notificação (None = não cadastrado: a página marca para
    preencher). Os da loja ficam de fora: vêm do ambiente do site (LOJA_*)."""
    veiculo = venda.veiculo
    cliente = venda.cliente
    prazo = prazo_transferencia(venda)
    ano = (
        f"{veiculo.ano_fabricacao}/{veiculo.ano_modelo}"
        if veiculo.ano_fabricacao and veiculo.ano_modelo
        else str(veiculo.ano_modelo or veiculo.ano_fabricacao or "")
    )
    return {
        "data_hoje": _data(dia),
        "comprador": cliente.nome,
        "cpf": _documento(cliente.cpf_cnpj),
        "endereco_comprador": cliente.endereco_completo,
        "veiculo": " ".join(filter(None, [veiculo.marca, veiculo.modelo, ano])),
        "cor": veiculo.cor,
        "placa": f"{veiculo.placa[:3]}-{veiculo.placa[3:]}" if veiculo.placa else None,
        "chassi": veiculo.chassi,
        "renavam": veiculo.renavam,
        "data_venda": _data(venda.data_venda),
        "prazo": _data(prazo),
        "dias_vencido": str(max((dia - prazo).days, 0)),
    }
