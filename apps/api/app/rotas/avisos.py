"""Avisos do sistema (sino) e o resumo da semana ("Sua semana", ao abrir o sistema).

Tudo é calculado na hora a partir do banco, já filtrado pelo que o perfil vê nas telas: nada
aqui é gravado nem vai para o audit log. A tela guarda no navegador o que a pessoa já viu.
"""

from datetime import date, datetime, time, timedelta
from decimal import Decimal
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends
from sqlalchemy import Select, func, select
from sqlalchemy.orm import Session, selectinload

from app import interessados, linha, schemas
from app.config import obter_config
from app.db import obter_db
from app.models import (
    INTERESSADO_ATIVO,
    PARCELA_EM_ABERTO,
    SITUACOES_EM_ESTOQUE,
    Cobranca,
    Comissao,
    ContagemSite,
    DebitoVeiculo,
    Despesa,
    Interessado,
    Parcela,
    Situacao,
    SituacaoDebito,
    SituacaoParcela,
    StatusComissao,
    StatusVenda,
    Usuario,
    Veiculo,
    Venda,
)
from app.permissoes import P, acompanha_proprias, filtro_importadas, pode, usuario_atual
from app.rotas import comissoes as rotas_comissoes
from app.tempo import hoje
from app.venda_pagamentos import moeda

router = APIRouter(prefix="/avisos", tags=["avisos"])

ZERO = Decimal("0.00")
DIAS = 7
_valor_recebido = func.coalesce(Parcela.valor_pago, Parcela.valor)


def _plural(n: int, um: str, varios: str) -> str:
    return f"{n} {um if n == 1 else varios}"


def _inicio_do_dia(dia: date) -> datetime:
    return datetime.combine(dia, time.min, tzinfo=ZoneInfo(obter_config().fuso_horario))


def _vendas(usuario: Usuario) -> Select:
    consulta = select(Venda)
    if not pode(usuario, P.vendas_ver_todas):
        consulta = consulta.where(Venda.vendedor_id == usuario.id)
    return consulta


# ---------- avisos


def _aviso_comissoes_acerto(db: Session, usuario: Usuario) -> list[schemas.AvisoSistema]:
    if not pode(usuario, P.comissoes_pagar):
        return []
    saida = []
    for c in rotas_comissoes.pendentes_de_acerto(db, None):
        saida.append(
            schemas.AvisoSistema(
                chave=f"comissao-acerto-{c.id}",
                gravidade="vermelho",
                titulo="Comissão paga de venda cancelada",
                texto=(
                    f"A comissão de {moeda(c.valor)} de {c.vendedor.nome} "
                    f"({c.venda.veiculo.descricao}) já foi paga, mas a venda foi cancelada"
                    f"{f' em {c.venda.cancelada_em:%d/%m/%Y}' if c.venda.cancelada_em else ''}. "
                    "Registre o acerto: devolvida, descontada da próxima ou mantida."
                ),
                link=f"/comissoes?mes={c.venda.data_venda:%Y-%m}",
            )
        )
    return saida


def _avisos_cobranca(db: Session, usuario: Usuario, dia: date) -> list[schemas.AvisoSistema]:
    if not pode(usuario, P.cobranca_ver):
        return []
    saida = []
    base = (
        select(func.count(Parcela.id), func.coalesce(func.sum(Parcela.valor), 0))
        .join(Parcela.venda)
        .where(
            Parcela.situacao.in_(PARCELA_EM_ABERTO),
            Venda.status == StatusVenda.ativa,
            filtro_importadas(usuario),
        )
    )
    qtd, total = db.execute(base.where(Parcela.vencimento < dia)).one()
    if qtd:
        devedores = db.scalar(
            select(func.count(func.distinct(Parcela.venda_id)))
            .join(Parcela.venda)
            .where(
                Parcela.situacao.in_(PARCELA_EM_ABERTO),
                Venda.status == StatusVenda.ativa,
                Parcela.vencimento < dia,
                filtro_importadas(usuario),
            )
        )
        saida.append(
            schemas.AvisoSistema(
                chave=f"parcelas-atrasadas-{dia}",
                gravidade="vermelho",
                titulo="Parcelas em atraso",
                texto=(
                    f"{_plural(qtd, 'parcela atrasada', 'parcelas atrasadas')} "
                    f"({moeda(Decimal(total))}) de {_plural(devedores, 'cliente', 'clientes')}."
                ),
                link="/cobranca",
                pergunta="Quem está com parcela atrasada e há quantos dias?",
            )
        )
    qtd, total = db.execute(base.where(Parcela.vencimento == dia)).one()
    if qtd:
        saida.append(
            schemas.AvisoSistema(
                chave=f"parcelas-hoje-{dia}",
                gravidade="amarelo",
                titulo="Vence hoje",
                texto=f"{_plural(qtd, 'parcela vence', 'parcelas vencem')} hoje "
                f"({moeda(Decimal(total))}).",
                link="/financeiro",
            )
        )
    return saida


def _avisos_estoque(db: Session, usuario: Usuario, dia: date) -> list[schemas.AvisoSistema]:
    if not pode(usuario, P.estoque_ver):
        return []
    saida = []
    debitos = db.scalars(
        select(DebitoVeiculo)
        .join(DebitoVeiculo.veiculo)
        .where(
            DebitoVeiculo.situacao == SituacaoDebito.aberto,
            DebitoVeiculo.prazo <= dia + timedelta(days=DIAS),
        )
        .options(selectinload(DebitoVeiculo.veiculo))
        .order_by(DebitoVeiculo.prazo)
    ).all()
    for d in debitos:
        falta = (d.prazo - dia).days
        saida.append(
            schemas.AvisoSistema(
                chave=f"debito-{d.id}-{'vencido' if falta < 0 else d.prazo}",
                gravidade="vermelho" if falta <= 0 else "amarelo",
                titulo=f"{d.descricao}: {linha.quando(falta)}",
                texto=f"{d.veiculo.descricao}. Débito aberto não deixa o veículo ir à venda.",
                link=f"/estoque/{d.veiculo_id}",
            )
        )
    em_estoque = db.scalars(select(Veiculo).where(Veiculo.situacao.in_(SITUACOES_EM_ESTOQUE))).all()
    parados = [v for v in em_estoque if linha.parado(v)]
    if parados:
        dias = obter_config().dias_parado_alerta
        nomes = ", ".join(v.descricao for v in parados[:3])
        resto = f" e mais {len(parados) - 3}" if len(parados) > 3 else ""
        saida.append(
            schemas.AvisoSistema(
                chave=f"parados-{len(parados)}-{dia}",
                gravidade="amarelo",
                titulo=_plural(len(parados), "veículo parado", "veículos parados"),
                texto=f"Na mesma etapa há {dias} dias ou mais: {nomes}{resto}.",
                link="/quadro",
                pergunta="Quais veículos estão parados há mais tempo e em que etapa?",
            )
        )
    return saida


def _avisos_transferencia(db: Session, usuario: Usuario, dia: date) -> list[schemas.AvisoSistema]:
    if not pode(usuario, P.linha_pos_venda):
        return []
    vencidas = [
        v for v in linha._vendas_sem_transferencia(db, dia) if linha.prazo_transferencia(v) < dia
    ]
    if not vencidas:
        return []
    nomes = ", ".join(v.veiculo.descricao for v in vencidas[:3])
    resto = f" e mais {len(vencidas) - 3}" if len(vencidas) > 3 else ""
    return [
        schemas.AvisoSistema(
            chave=f"transferencia-{len(vencidas)}-{dia}",
            gravidade="vermelho",
            titulo="Transferência fora do prazo",
            texto=f"O comprador não transferiu no prazo de 30 dias: {nomes}{resto}.",
            link="/quadro",
        )
    ]


def _aviso_vendas_sem_comissao(db: Session, usuario: Usuario, dia: date) -> list:
    if not pode(usuario, P.comissoes_definir):
        return []
    mes = dia.strftime("%Y-%m")
    inicio = dia.replace(day=1)
    sem = rotas_comissoes.vendas_sem_comissao(db, inicio, dia + timedelta(days=1), usuario)
    if not sem:
        return []
    return [
        schemas.AvisoSistema(
            chave=f"sem-comissao-{mes}-{len(sem)}",
            gravidade="info",
            titulo="Vendas sem comissão",
            texto=f"{_plural(len(sem), 'venda', 'vendas')} deste mês sem comissão lançada.",
            link=f"/comissoes?mes={mes}",
        )
    ]


def _aviso_retornos(db: Session, usuario: Usuario, dia: date) -> list[schemas.AvisoSistema]:
    if not pode(usuario, P.interessados_ver):
        return []
    qtd = db.scalar(
        select(func.count(Interessado.id)).where(
            interessados.filtro_visiveis(usuario),
            Interessado.situacao.in_(INTERESSADO_ATIVO),
            Interessado.proximo_contato <= dia,
        )
    )
    if not qtd:
        return []
    return [
        schemas.AvisoSistema(
            chave=f"retornos-{dia}-{qtd}",
            gravidade="amarelo",
            titulo="Retornos para hoje",
            texto=f"{_plural(qtd, 'interessado espera', 'interessados esperam')} retorno.",
            link="/interessados",
        )
    ]


def _aviso_despesas(db: Session, usuario: Usuario, dia: date) -> list[schemas.AvisoSistema]:
    if not pode(usuario, P.despesas_ver):
        return []
    qtd, total = db.execute(
        select(func.count(Despesa.id), func.coalesce(func.sum(Despesa.valor), 0)).where(
            Despesa.data_pagamento.is_(None), Despesa.vencimento <= dia
        )
    ).one()
    if not qtd:
        return []
    return [
        schemas.AvisoSistema(
            chave=f"despesas-{dia}-{qtd}",
            gravidade="amarelo",
            titulo="Contas da loja a pagar",
            texto=_plural(
                qtd, "despesa vencida ou vencendo hoje", "despesas vencidas ou vencendo hoje"
            )
            + f" ({moeda(Decimal(total))}).",
            link="/despesas",
        )
    ]


ORDEM = {"vermelho": 0, "amarelo": 1, "info": 2}


def calcular_avisos(db: Session, usuario: Usuario, dia: date) -> list[schemas.AvisoSistema]:
    avisos = [
        *_aviso_comissoes_acerto(db, usuario),
        *_avisos_cobranca(db, usuario, dia),
        *_avisos_transferencia(db, usuario, dia),
        *_avisos_estoque(db, usuario, dia),
        *_aviso_despesas(db, usuario, dia),
        *_aviso_retornos(db, usuario, dia),
        *_aviso_vendas_sem_comissao(db, usuario, dia),
    ]
    return sorted(avisos, key=lambda a: ORDEM[a.gravidade])


@router.get("", response_model=list[schemas.AvisoSistema])
def listar(usuario: Usuario = Depends(usuario_atual), db: Session = Depends(obter_db)):
    return calcular_avisos(db, usuario, hoje())


# ---------- resumo da semana


def _numeros_vendas(db: Session, usuario: Usuario, inicio: date, fim: date):
    """(quantidade, faturamento, lucro) das vendas ativas do período, como o perfil vê."""
    consulta = (
        _vendas(usuario)
        .where(
            Venda.status == StatusVenda.ativa,
            Venda.importada.is_(False),
            Venda.data_venda >= inicio,
            Venda.data_venda <= fim,
        )
        .options(selectinload(Venda.veiculo))
    )
    vendas = list(db.scalars(consulta))
    return vendas, sum((v.valor for v in vendas), ZERO), sum((v.lucro for v in vendas), ZERO)


@router.get("/semana", response_model=schemas.ResumoSemana)
def semana(usuario: Usuario = Depends(usuario_atual), db: Session = Depends(obter_db)):
    """Os últimos 7 dias (hoje incluído), comparados com os 7 anteriores, e os avisos."""
    dia = hoje()
    inicio = dia - timedelta(days=DIAS - 1)
    antes_fim = inicio - timedelta(days=1)
    antes_inicio = antes_fim - timedelta(days=DIAS - 1)
    numeros: list[schemas.NumeroSemana] = []
    destaques: list[str] = []
    perguntas: list[str] = []
    ilustrativo = False
    propria = not pode(usuario, P.vendas_ver_todas)

    # O vendedor registra e não acompanha as vendas (07/12/2026): sem números de venda.
    acompanha = pode(usuario, P.vendas_ver_todas) or acompanha_proprias(usuario)
    if acompanha:
        vendas, faturamento, lucro = _numeros_vendas(db, usuario, inicio, dia)
        vendas_antes, fat_antes, lucro_antes = _numeros_vendas(db, usuario, antes_inicio, antes_fim)
        numeros.append(
            schemas.NumeroSemana(
                chave="vendas",
                rotulo="Suas vendas" if propria else "Vendas",
                valor=Decimal(len(vendas)),
                formato="numero",
                anterior=Decimal(len(vendas_antes)),
                link="/vendas",
            )
        )
        numeros.append(
            schemas.NumeroSemana(
                chave="faturamento",
                rotulo="Faturamento",
                valor=faturamento,
                formato="moeda",
                anterior=fat_antes,
                link="/vendas",
            )
        )
        if pode(usuario, P.custos_ver):
            numeros.append(
                schemas.NumeroSemana(
                    chave="lucro",
                    rotulo="Lucro bruto",
                    valor=lucro,
                    formato="moeda",
                    anterior=lucro_antes,
                    link="/painel" if pode(usuario, P.painel_ver) else None,
                )
            )
        if vendas:
            nomes = ", ".join(v.veiculo.descricao for v in vendas[:4])
            resto = f" e mais {len(vendas) - 4}" if len(vendas) > 4 else ""
            destaques.append(f"Vendido nesta semana: {nomes}{resto}.")
        canceladas = db.scalar(
            select(func.count()).select_from(
                _vendas(usuario)
                .where(
                    Venda.status == StatusVenda.cancelada,
                    Venda.cancelada_em >= _inicio_do_dia(inicio),
                )
                .subquery()
            )
        )
        if canceladas:
            destaques.append(f"{_plural(canceladas, 'venda cancelada', 'vendas canceladas')}.")

    if pode(usuario, P.estoque_ver):
        entraram = db.scalars(
            select(Veiculo).where(
                Veiculo.criado_em >= _inicio_do_dia(inicio),
                Veiculo.importado.is_(False),  # veículos de vendas importadas do Asaas
            )
        ).all()
        a_venda = db.scalar(
            select(func.count(Veiculo.id)).where(Veiculo.situacao == Situacao.a_venda)
        )
        numeros.append(
            schemas.NumeroSemana(
                chave="estoque",
                rotulo="À venda agora",
                valor=Decimal(a_venda or 0),
                formato="numero",
                link="/estoque",
                detalhe=f"{_plural(len(entraram), 'entrou', 'entraram')} na semana"
                if entraram
                else None,
            )
        )
        if entraram:
            nomes = ", ".join(v.descricao for v in entraram[:4])
            resto = f" e mais {len(entraram) - 4}" if len(entraram) > 4 else ""
            destaques.append(f"Entrou no estoque: {nomes}{resto}.")

    if pode(usuario, P.cobranca_ver):

        def recebido(de: date, ate: date) -> Decimal:
            return Decimal(
                db.scalar(
                    select(func.coalesce(func.sum(_valor_recebido), 0))
                    .join(Parcela.venda)
                    .where(
                        Parcela.situacao == SituacaoParcela.paga,
                        Parcela.pago_em >= de,
                        Parcela.pago_em <= ate,
                        filtro_importadas(usuario),
                    )
                )
            )

        numeros.append(
            schemas.NumeroSemana(
                chave="recebido",
                rotulo="Recebido (carnês)",
                valor=recebido(inicio, dia),
                formato="moeda",
                anterior=recebido(antes_inicio, antes_fim),
                link="/financeiro",
            )
        )
        a_receber = Decimal(
            db.scalar(
                select(func.coalesce(func.sum(Parcela.valor), 0))
                .join(Parcela.venda)
                .where(
                    Parcela.situacao.in_(PARCELA_EM_ABERTO),
                    Venda.status == StatusVenda.ativa,
                    Parcela.vencimento >= dia,
                    Parcela.vencimento <= dia + timedelta(days=DIAS),
                    filtro_importadas(usuario),
                )
            )
        )
        numeros.append(
            schemas.NumeroSemana(
                chave="a_receber",
                rotulo="A receber em 7 dias",
                valor=a_receber,
                formato="moeda",
                link="/financeiro",
            )
        )
        ilustrativo = bool(
            db.scalar(select(func.count(Cobranca.id)).where(Cobranca.ilustrativa.is_(True)))
        )
        perguntas.append("Quem está com parcela atrasada?")

    if pode(usuario, P.comissoes_ver_todas) or acompanha_proprias(usuario):
        consulta = select(func.coalesce(func.sum(Comissao.valor), 0)).where(
            Comissao.status == StatusComissao.pendente
        )
        if not pode(usuario, P.comissoes_ver_todas):
            consulta = consulta.where(Comissao.vendedor_id == usuario.id)
        numeros.append(
            schemas.NumeroSemana(
                chave="comissoes",
                rotulo="Comissões a pagar"
                if pode(usuario, P.comissoes_ver_todas)
                else "Sua comissão a receber",
                valor=Decimal(db.scalar(consulta)),
                formato="moeda",
                link="/comissoes",
            )
        )

    if pode(usuario, P.interessados_ver):
        novos = db.scalar(
            select(func.count(Interessado.id)).where(
                interessados.filtro_visiveis(usuario),
                Interessado.criado_em >= _inicio_do_dia(inicio),
            )
        )
        numeros.append(
            schemas.NumeroSemana(
                chave="interessados",
                rotulo="Interessados novos",
                valor=Decimal(novos or 0),
                formato="numero",
                link="/interessados",
            )
        )

    if pode(usuario, P.painel_ver):

        def visitas(de: date, ate: date) -> Decimal:
            return Decimal(
                db.scalar(
                    select(func.coalesce(func.sum(ContagemSite.visualizacoes), 0)).where(
                        ContagemSite.dia >= de, ContagemSite.dia <= ate
                    )
                )
            )

        numeros.append(
            schemas.NumeroSemana(
                chave="visitas",
                rotulo="Visitas no site",
                valor=visitas(inicio, dia),
                formato="numero",
                anterior=visitas(antes_inicio, antes_fim),
            )
        )

    if acompanha:
        perguntas.insert(
            0,
            "Como foram as vendas desta semana?" if not propria else "Quantas vendas fiz este mês?",
        )
    if pode(usuario, P.estoque_ver):
        perguntas.append("Quais veículos estão à venda há mais tempo?")
        if not acompanha:
            perguntas.append("Quais motos estão à venda e por quanto?")
    if pode(usuario, P.comissoes_ver_todas):
        perguntas.append("Quanto tenho de comissão a pagar este mês?")
    elif acompanha_proprias(usuario):
        perguntas.append("Quanto tenho de comissão este mês?")

    return schemas.ResumoSemana(
        inicio=inicio,
        fim=dia,
        nome=usuario.nome.split()[0] if usuario.nome else "",
        numeros=numeros,
        destaques=destaques,
        avisos=calcular_avisos(db, usuario, dia),
        perguntas=perguntas[:4],
        ilustrativo=ilustrativo,
    )
