"""Cobrança das vendas parceladas: parcelas, inadimplência, recebimentos e régua."""

from collections import defaultdict
from datetime import date, timedelta
from decimal import Decimal

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import func, select
from sqlalchemy.orm import Session, selectinload

from app import acordos, regua, schemas
from app import cobranca as cob
from app.asaas import ErroAsaas, configurado
from app.canais import Mensagem, obter_canal
from app.config import obter_config
from app.db import obter_db
from app.models import (
    ACORDO_EM_NEGOCIACAO,
    PARCELA_EM_ABERTO,
    AcaoEtapa,
    Acordo,
    Cliente,
    Cobranca,
    DisparoRegua,
    EtapaRegua,
    EventoCobranca,
    Parcela,
    SituacaoParcela,
    StatusAcordo,
    StatusCobranca,
    StatusVenda,
    Usuario,
    Venda,
)
from app.permissoes import P, conferir_importada, exigir, filtro_importadas
from app.rotas.vendas import intervalo_do_mes
from app.tempo import hoje

router = APIRouter(prefix="/cobranca", tags=["cobrança"])

ZERO = Decimal("0.00")
SEGUNDA_VIA = (
    "Olá, {primeiro_nome}! Segue a 2ª via da parcela {numero}/{total_parcelas} de "
    "{valor_atualizado}, "
    "que {situacao_vencimento} ({vencimento}).\n\nPix copia e cola:\n{pix}\n\n"
    "Boleto e outras formas: {link}"
)


# ---------- leitura


def _dias_atraso(parcela: Parcela, dia: date) -> int:
    if not parcela.em_aberto:
        return 0
    return max((dia - parcela.vencimento).days, 0)


def _parcela_out(parcela: Parcela, dia: date) -> schemas.ParcelaOut:
    return schemas.ParcelaOut(
        id=parcela.id,
        numero=parcela.numero,
        vencimento=parcela.vencimento,
        valor=parcela.valor,
        situacao=parcela.situacao,
        dias_atraso=_dias_atraso(parcela, dia),
        asaas_id=parcela.asaas_id,
        asaas_status=parcela.asaas_status,
        asaas_status_texto=cob.STATUS_ASAAS.get(parcela.asaas_status or "", parcela.asaas_status),
        valor_pago=parcela.valor_pago,
        pago_em=parcela.pago_em,
        link_fatura=parcela.link_fatura,
        link_boleto=parcela.link_boleto,
        tem_pix=parcela.em_aberto and (bool(parcela.asaas_id) or parcela.cobranca.ilustrativa),
        promessa_ate=parcela.promessa_ate,
        promessa_obs=parcela.promessa_obs,
        contestada=parcela.contestada,
        contestacao_motivo=parcela.contestacao_motivo,
        ligacao_pendente=parcela.ligacao_pendente,
        rotulo="/".join(cob.numero_e_total(parcela)),
        valor_encargos=parcela.valor_encargos if parcela.em_aberto else None,
        valor_atualizado=parcela.valor_atualizado,
        acordo_id=parcela.acordo_id,
        renegociada_acordo_id=parcela.renegociada_acordo_id,
    )


def _cliente_out(cliente: Cliente) -> schemas.ClienteCobranca:
    return schemas.ClienteCobranca(
        id=cliente.id,
        nome=cliente.nome,
        telefone=cliente.telefone,
        cpf_cnpj=cliente.cpf_cnpj,
        cobranca_optout=cliente.cobranca_optout,
    )


def _carregar(db: Session, venda_id: int) -> Cobranca:
    cobranca = db.scalar(
        select(Cobranca)
        .where(Cobranca.venda_id == venda_id)
        .options(
            selectinload(Cobranca.parcelas).selectinload(Parcela.acordo),
            selectinload(Cobranca.acordos),
            selectinload(Cobranca.venda).selectinload(Venda.cliente),
            selectinload(Cobranca.venda).selectinload(Venda.veiculo),
        )
    )
    if cobranca is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Esta venda não tem parcelas na loja.")
    return cobranca


def detalhe(db: Session, venda_id: int) -> schemas.CobrancaDetalhe:
    cobranca = _carregar(db, venda_id)
    venda = cobranca.venda
    dia = hoje()
    parcelas = sorted(
        cobranca.parcelas,
        key=lambda p: (p.acordo_id is not None, p.acordo_id or 0, p.numero),
    )
    numeros = {p.id: p.numero for p in parcelas}
    rotulos = {p.id: "/".join(cob.numero_e_total(p)) for p in parcelas}
    disparos = db.execute(
        select(DisparoRegua, EtapaRegua)
        .join(DisparoRegua.etapa)
        .where(DisparoRegua.parcela_id.in_(numeros))
        .order_by(DisparoRegua.criado_em.desc(), DisparoRegua.id.desc())
        .limit(100)
    ).all()
    eventos = db.scalars(
        select(EventoCobranca)
        .where(EventoCobranca.venda_id == venda_id)
        .order_by(EventoCobranca.criado_em.desc(), EventoCobranca.id.desc())
        .limit(200)
    ).all()
    validas = [p for p in parcelas if p.situacao != SituacaoParcela.cancelada]
    return schemas.CobrancaDetalhe(
        venda_id=venda.id,
        veiculo=schemas.VeiculoRef(
            id=venda.veiculo.id,
            descricao=venda.veiculo.descricao,
            tipo=venda.veiculo.tipo,
            placa=venda.veiculo.placa,
        ),
        cliente=_cliente_out(venda.cliente),
        status=cobranca.status,
        ilustrativa=cobranca.ilustrativa,
        ultimo_erro=cobranca.ultimo_erro,
        tentativas=cobranca.tentativas,
        asaas_parcelamento_id=cobranca.asaas_parcelamento_id,
        regua_pausada=cobranca.regua_pausada,
        regua_pausada_motivo=cobranca.regua_pausada_motivo,
        total=sum((p.valor for p in validas), ZERO),
        pago=sum((p.valor_pago or p.valor for p in validas if p.situacao == "paga"), ZERO),
        em_aberto=sum((p.valor for p in validas if p.em_aberto), ZERO),
        em_atraso=sum((p.valor for p in validas if _dias_atraso(p, dia) > 0), ZERO),
        parcelas=[_parcela_out(p, dia) for p in parcelas],
        disparos=[
            schemas.DisparoOut(
                id=d.id,
                dia=d.dia,
                parcela_numero=numeros[d.parcela_id],
                parcela_rotulo=rotulos[d.parcela_id],
                etapa=e.nome,
                etapa_dias=e.dias,
                acao=d.acao,
                canal=d.canal,
                status=d.status,
                texto=d.texto,
                detalhe=d.detalhe,
                criado_em=d.criado_em,
            )
            for d, e in disparos
        ],
        eventos=[schemas.EventoCobrancaOut.model_validate(e) for e in eventos],
        encargos=schemas.EncargosCarne(
            multa_percentual=cobranca.multa_percentual,
            juros_mes_percentual=cobranca.juros_mes_percentual,
            desconto_tipo=cobranca.desconto_tipo,
            desconto_valor=cobranca.desconto_valor,
            desconto_dias=cobranca.desconto_dias,
            descricao=cob.descrever_encargos(cobranca),
        ),
        acordos=[acordos.acordo_out(a) for a in sorted(cobranca.acordos, key=lambda a: -a.id)],
        pode_negociar=acordos.pode_negociar(cobranca, dia),
    )


@router.get("/vendas/{venda_id}", response_model=schemas.CobrancaDetalhe)
def ver_venda(
    venda_id: int,
    usuario: Usuario = Depends(exigir(P.cobranca_ver)),
    db: Session = Depends(obter_db),
):
    conferir_importada(usuario, db.get(Venda, venda_id))
    return detalhe(db, venda_id)


def _abertas(db: Session, usuario: Usuario):
    """Parcelas em aberto de vendas ativas com carnê não cancelado (as vendas importadas do
    Asaas só para quem as vê)."""
    return (
        select(Parcela)
        .join(Parcela.cobranca)
        .join(Cobranca.venda)
        .where(
            Parcela.situacao.in_(PARCELA_EM_ABERTO),
            Cobranca.status != StatusCobranca.cancelada,
            Venda.status == StatusVenda.ativa,
            filtro_importadas(usuario),
        )
        .options(
            selectinload(Parcela.cobranca).selectinload(Cobranca.parcelas),
            selectinload(Parcela.cobranca).selectinload(Cobranca.acordos),
            selectinload(Parcela.acordo),
            selectinload(Parcela.venda).selectinload(Venda.cliente),
            selectinload(Parcela.venda).selectinload(Venda.veiculo),
        )
    )


def _acordo_da_venda(cobranca: Cobranca) -> Acordo | None:
    """O acordo que importa para a lista: em negociação, ativo ou quebrado (o mais novo)."""
    importantes = (*ACORDO_EM_NEGOCIACAO, StatusAcordo.ativo, StatusAcordo.quebrado)
    return next(
        (a for a in sorted(cobranca.acordos, key=lambda a: -a.id) if a.status in importantes),
        None,
    )


@router.get("/inadimplencia", response_model=schemas.Inadimplencia)
def inadimplencia(
    usuario: Usuario = Depends(exigir(P.cobranca_ver)),
    db: Session = Depends(obter_db),
):
    """Quem deve, quanto, há quantos dias, promessa, última mensagem — por venda."""
    dia = hoje()
    atrasadas = db.scalars(
        _abertas(db, usuario).where(Parcela.vencimento < dia).order_by(Parcela.vencimento)
    ).all()
    por_venda: dict[int, list[Parcela]] = defaultdict(list)
    for parcela in atrasadas:
        por_venda[parcela.venda_id].append(parcela)

    ultimas: dict[int, schemas.UltimaMensagem] = {}
    if por_venda:
        linhas = db.execute(
            select(Parcela.venda_id, DisparoRegua.dia, EtapaRegua.nome, DisparoRegua.status)
            .join(DisparoRegua.parcela)
            .join(DisparoRegua.etapa)
            .where(
                Parcela.venda_id.in_(por_venda),
                DisparoRegua.acao == AcaoEtapa.mensagem,
            )
            .order_by(DisparoRegua.criado_em, DisparoRegua.id)
        ).all()
        for venda_id, dia_disparo, etapa, situacao in linhas:
            ultimas[venda_id] = schemas.UltimaMensagem(
                dia=dia_disparo, etapa=etapa, status=situacao
            )

    devedores = []
    for venda_id, parcelas in por_venda.items():
        venda = parcelas[0].venda
        cobranca = parcelas[0].cobranca
        promessas = [p.promessa_ate for p in parcelas if p.promessa_ate and p.promessa_ate >= dia]
        acordo = _acordo_da_venda(cobranca)
        devedores.append(
            schemas.Devedor(
                venda_id=venda_id,
                veiculo_id=venda.veiculo_id,
                veiculo=venda.veiculo.descricao,
                cliente=_cliente_out(venda.cliente),
                parcelas_atrasadas=len(parcelas),
                valor_atrasado=sum((p.valor for p in parcelas), ZERO),
                dias_atraso=(dia - parcelas[0].vencimento).days,
                primeira_vencida=parcelas[0].vencimento,
                promessa_ate=max(promessas) if promessas else None,
                regua_pausada=cobranca.regua_pausada,
                contestada=any(p.contestada for p in parcelas),
                ligacao_pendente=any(p.ligacao_pendente for p in parcelas),
                ultima_mensagem=ultimas.get(venda_id),
                ilustrativa=cobranca.ilustrativa,
                acordo_id=acordo.id if acordo else None,
                acordo_status=acordo.status if acordo else None,
                importada=venda.importada,
            )
        )
    devedores.sort(key=lambda d: (-d.dias_atraso, -d.valor_atrasado))
    return schemas.Inadimplencia(
        hoje=dia,
        devedores=devedores,
        total_atrasado=sum((d.valor_atrasado for d in devedores), ZERO),
        ilustrativo=any(d.ilustrativa for d in devedores),
    )


def quitados(db: Session, usuario: Usuario, ano: int | None) -> schemas.Quitados:
    """Carnês quitados: todas as parcelas pagas (as canceladas por acordo não contam), venda
    ativa. Quitado em = pagamento da última parcela; `ano` filtra por essa data."""
    paga = Parcela.situacao == SituacaoParcela.paga
    quitado_em = func.max(func.coalesce(Parcela.pago_em, Parcela.vencimento)).filter(paga)
    por_venda = (
        select(
            Parcela.venda_id.label("venda_id"),
            quitado_em.label("quitado_em"),
            func.count(Parcela.id).filter(paga).label("pagas"),
            func.coalesce(
                func.sum(func.coalesce(Parcela.valor_pago, Parcela.valor)).filter(paga), 0
            ).label("valor_pago"),
        )
        .group_by(Parcela.venda_id)
        .having(func.count(Parcela.id).filter(Parcela.situacao.in_(PARCELA_EM_ABERTO)) == 0)
        .having(func.count(Parcela.id).filter(paga) > 0)
        .subquery()
    )
    linhas = db.execute(
        select(Venda, Cobranca, por_venda.c.quitado_em, por_venda.c.pagas, por_venda.c.valor_pago)
        .join(por_venda, por_venda.c.venda_id == Venda.id)
        .join(Cobranca, Cobranca.venda_id == Venda.id)
        .where(
            Venda.status == StatusVenda.ativa,
            Cobranca.status != StatusCobranca.cancelada,
            filtro_importadas(usuario),
        )
        .options(selectinload(Venda.cliente), selectinload(Venda.veiculo))
        .order_by(por_venda.c.quitado_em.desc(), Venda.id.desc())
    ).all()
    anos = sorted({linha.quitado_em.year for linha in linhas}, reverse=True)
    itens = [
        schemas.CarneQuitado(
            venda_id=venda.id,
            veiculo_id=venda.veiculo_id,
            veiculo=venda.veiculo.descricao,
            cliente=_cliente_out(venda.cliente),
            data_venda=venda.data_venda,
            parcelas_pagas=pagas,
            valor_pago=Decimal(valor_pago).quantize(Decimal("0.01")),
            quitado_em=dia,
            ilustrativa=cobranca.ilustrativa,
            importada=venda.importada,
        )
        for venda, cobranca, dia, pagas, valor_pago in linhas
        if ano is None or dia.year == ano
    ]
    return schemas.Quitados(
        ano=ano,
        anos=anos,
        quantidade=len(itens),
        total_pago=sum((i.valor_pago for i in itens), ZERO),
        itens=itens,
        ilustrativo=any(i.ilustrativa for i in itens),
    )


@router.get("/quitados", response_model=schemas.Quitados)
def ver_quitados(
    ano: int | None = Query(None, ge=2000, le=2100, description="padrão: o ano atual"),
    todos: bool = Query(False, description="todos os anos"),
    usuario: Usuario = Depends(exigir(P.cobranca_ver)),
    db: Session = Depends(obter_db),
):
    """Quem quitou o carnê (todas as parcelas pagas), no ano ou em todos."""
    return quitados(db, usuario, None if todos else (ano or hoje().year))


@router.get("/resumo", response_model=schemas.ResumoCobranca)
def resumo(
    usuario: Usuario = Depends(exigir(P.cobranca_ver)),
    db: Session = Depends(obter_db),
):
    """Avisos do dia para o painel: o que vence hoje, atraso e alertas da régua."""
    dia = hoje()
    abertas = db.scalars(_abertas(db, usuario).where(Parcela.vencimento <= dia)).all()
    vencem = [p for p in abertas if p.vencimento == dia]
    atrasadas = [p for p in abertas if p.vencimento < dia]
    alertas: list[schemas.AlertaCobranca] = []
    alertas_internos = db.execute(
        select(DisparoRegua, Parcela)
        .join(DisparoRegua.parcela)
        .join(Parcela.venda)
        .where(
            filtro_importadas(usuario),
            DisparoRegua.acao == AcaoEtapa.alerta_interno,
            DisparoRegua.dia >= dia - timedelta(days=30),
            Parcela.situacao.in_(PARCELA_EM_ABERTO),
        )
        .options(selectinload(Parcela.venda).selectinload(Venda.cliente))
        .order_by(DisparoRegua.dia.desc())
        .limit(20)
    ).all()
    for disparo, parcela in alertas_internos:
        alertas.append(
            schemas.AlertaCobranca(
                tipo="alerta_interno",
                venda_id=parcela.venda_id,
                veiculo_id=parcela.venda.veiculo_id,
                cliente=parcela.venda.cliente.nome,
                texto=disparo.texto,
            )
        )
    for parcela in atrasadas:
        if parcela.ligacao_pendente:
            alertas.append(
                schemas.AlertaCobranca(
                    tipo="ligacao",
                    venda_id=parcela.venda_id,
                    veiculo_id=parcela.venda.veiculo_id,
                    cliente=parcela.venda.cliente.nome,
                    texto=(
                        f"Ligação pendente: parcela {parcela.numero} de "
                        f"{cob._moeda(parcela.valor)}, {(dia - parcela.vencimento).days} dias "
                        "em atraso."
                    ),
                )
            )
    problemas = db.scalars(
        select(Cobranca)
        .join(Cobranca.venda)
        .where(
            Venda.status == StatusVenda.ativa,
            filtro_importadas(usuario),
            Cobranca.status.in_([StatusCobranca.erro, StatusCobranca.pendente_dados]),
        )
        .options(selectinload(Cobranca.venda).selectinload(Venda.cliente))
    ).all()
    acordos_atencao = db.scalars(
        select(Acordo)
        .join(Acordo.venda)
        .where(filtro_importadas(usuario))
        .where(
            (Acordo.status == StatusAcordo.erro)
            | (
                (Acordo.status == StatusAcordo.quebrado)
                & (Acordo.encerrado_em >= func.now() - timedelta(days=30))
            )
        )
        .options(selectinload(Acordo.venda).selectinload(Venda.cliente))
        .order_by(Acordo.id.desc())
        .limit(20)
    ).all()
    for acordo in acordos_atencao:
        alertas.append(
            schemas.AlertaCobranca(
                tipo="acordo",
                venda_id=acordo.venda_id,
                veiculo_id=acordo.venda.veiculo_id,
                cliente=acordo.venda.cliente.nome,
                texto=(
                    f"Acordo nº {acordo.id} quebrado: {acordo.motivo_encerramento or ''} "
                    "A régua voltou a cobrar."
                    if acordo.status == StatusAcordo.quebrado
                    else f"Acordo nº {acordo.id} aceito, mas não efetivado no Asaas: "
                    + (acordo.ultimo_erro or "tente de novo.")
                ),
            )
        )
    for cobranca in problemas:
        alertas.append(
            schemas.AlertaCobranca(
                tipo="carne",
                venda_id=cobranca.venda_id,
                veiculo_id=cobranca.venda.veiculo_id,
                cliente=cobranca.venda.cliente.nome,
                texto=(
                    "Carnê não criado: falta o CPF/CNPJ do comprador."
                    if cobranca.status == StatusCobranca.pendente_dados
                    else "Erro ao criar o carnê no Asaas: "
                    + (cobranca.ultimo_erro or "tente de novo.")
                ),
            )
        )
    return schemas.ResumoCobranca(
        hoje=dia,
        vencem_hoje=[
            schemas.ParcelaDoDia(
                parcela_id=p.id,
                venda_id=p.venda_id,
                veiculo_id=p.venda.veiculo_id,
                cliente=p.venda.cliente.nome,
                numero=p.numero,
                total_parcelas=len(p.cobranca.parcelas),
                valor=p.valor,
                ilustrativa=p.cobranca.ilustrativa,
            )
            for p in vencem
        ],
        valor_vence_hoje=sum((p.valor for p in vencem), ZERO),
        em_atraso_valor=sum((p.valor for p in atrasadas), ZERO),
        em_atraso_clientes=len({p.venda.cliente_id for p in atrasadas}),
        alertas=alertas,
        ilustrativo=any(p.cobranca.ilustrativa for p in abertas),
    )


def _linhas(parcelas: list[Parcela], recebido: bool = False) -> list[schemas.LinhaFinanceiro]:
    grupos: dict[int, list[Parcela]] = defaultdict(list)
    for parcela in parcelas:
        grupos[parcela.venda_id].append(parcela)
    linhas = []
    for grupo in grupos.values():
        venda = grupo[0].venda
        linhas.append(
            schemas.LinhaFinanceiro(
                venda_id=venda.id,
                veiculo_id=venda.veiculo_id,
                veiculo=venda.veiculo.descricao,
                cliente=venda.cliente.nome,
                parcelas=len(grupo),
                valor=sum(
                    ((p.valor_pago or p.valor) if recebido else p.valor for p in grupo), ZERO
                ),
                conciliado=all(p.asaas_id and p.asaas_status for p in grupo),
                ilustrativa=grupo[0].cobranca.ilustrativa,
            )
        )
    return sorted(linhas, key=lambda linha: -linha.valor)


@router.get("/financeiro", response_model=schemas.Financeiro)
def financeiro(
    mes: str | None = Query(None, description="AAAA-MM do recebido (padrão: mês atual)"),
    usuario: Usuario = Depends(exigir(P.cobranca_ver)),
    db: Session = Depends(obter_db),
):
    """A receber até o fim do mês que vem e recebido no mês, por venda. O recebido é o que o
    Asaas confirmou (webhook ou conciliação)."""
    dia = hoje()
    inicio_mes_que_vem = cob.somar_meses(dia.replace(day=1), 1)
    ate = cob.somar_meses(inicio_mes_que_vem, 1) - timedelta(days=1)
    abertas = db.scalars(_abertas(db, usuario).where(Parcela.vencimento <= ate)).all()
    a_receber = [p for p in abertas if p.vencimento >= dia]
    mes = mes or dia.strftime("%Y-%m")
    inicio, fim = intervalo_do_mes(mes)
    pagas = db.scalars(
        select(Parcela)
        .join(Parcela.venda)
        .where(
            Parcela.situacao == SituacaoParcela.paga,
            Parcela.pago_em >= inicio,
            Parcela.pago_em < fim,
            filtro_importadas(usuario),
        )
        .options(
            selectinload(Parcela.cobranca),
            selectinload(Parcela.venda).selectinload(Venda.cliente),
            selectinload(Parcela.venda).selectinload(Venda.veiculo),
        )
    ).all()
    return schemas.Financeiro(
        hoje=dia,
        ate=ate,
        a_receber_total=sum((p.valor for p in a_receber), ZERO),
        a_receber_mes_atual=sum(
            (p.valor for p in a_receber if p.vencimento < inicio_mes_que_vem), ZERO
        ),
        a_receber_mes_que_vem=sum(
            (p.valor for p in a_receber if p.vencimento >= inicio_mes_que_vem), ZERO
        ),
        em_atraso_total=sum((p.valor for p in abertas if p.vencimento < dia), ZERO),
        a_receber=_linhas(a_receber),
        mes=mes,
        recebido_total=sum((p.valor_pago or p.valor for p in pagas), ZERO),
        recebido=_linhas(pagas, recebido=True),
        ilustrativo=any(p.cobranca.ilustrativa for p in [*abertas, *pagas]),
    )


# ---------- ações na venda


@router.post("/vendas/{venda_id}/criar", response_model=schemas.CobrancaDetalhe)
def criar_no_asaas(
    venda_id: int,
    usuario: Usuario = Depends(exigir(P.cobranca_gerir)),
    db: Session = Depends(obter_db),
):
    """Tenta (de novo) criar o carnê no Asaas. Repetir não duplica."""
    cobranca = _carregar(db, venda_id)
    if cobranca.ilustrativa:
        raise HTTPException(409, "Carnê ilustrativo (dados de demonstração): não vai ao Asaas.")
    if cobranca.status == StatusCobranca.pendente_dados:
        raise HTTPException(422, "Informe o CPF/CNPJ do comprador antes de criar o carnê.")
    if cobranca.status == StatusCobranca.erro:
        cobranca.status = StatusCobranca.aguardando
        db.commit()
    cob.criar_carne(db, venda_id, usuario=usuario, origem="equipe")
    return detalhe(db, venda_id)


@router.post("/vendas/{venda_id}/completar", response_model=schemas.CobrancaDetalhe)
def completar_dados(
    venda_id: int,
    dados: schemas.CompletarDados,
    usuario: Usuario = Depends(exigir(P.cobranca_gerir)),
    db: Session = Depends(obter_db),
):
    """Grava o CPF/CNPJ do comprador e cria o carnê no Asaas."""
    cobranca = _carregar(db, venda_id)
    if cobranca.status not in (StatusCobranca.pendente_dados, StatusCobranca.erro):
        raise HTTPException(409, "O carnê desta venda já foi criado.")
    cliente = cobranca.venda.cliente
    outro = db.scalar(select(Cliente).where(Cliente.cpf_cnpj == dados.cpf_cnpj))
    if outro is not None and outro.id != cliente.id:
        raise HTTPException(409, f"Este CPF/CNPJ já está cadastrado: {outro.nome}.")
    if cliente.cpf_cnpj != dados.cpf_cnpj:
        cliente.cpf_cnpj = dados.cpf_cnpj
        cliente.asaas_id = None  # outro documento: procura/cria de novo no Asaas
    if dados.email:
        cliente.email = dados.email
    cobranca.status = StatusCobranca.aguardando
    cob.registrar(
        db,
        "dados_completados",
        "CPF/CNPJ do comprador informado para criar o carnê.",
        origem="equipe",
        venda_id=venda_id,
        cliente_id=cliente.id,
    )
    db.commit()
    cob.criar_carne(db, venda_id, usuario=usuario, origem="equipe")
    return detalhe(db, venda_id)


@router.post("/vendas/{venda_id}/pausar", response_model=schemas.CobrancaDetalhe)
def pausar(
    venda_id: int,
    dados: schemas.MotivoOpcional,
    _: Usuario = Depends(exigir(P.cobranca_gerir)),
    db: Session = Depends(obter_db),
):
    """Pausa a régua da venda (ex.: alguém da equipe assumiu a conversa com o cliente)."""
    cobranca = _carregar(db, venda_id)
    cobranca.regua_pausada = True
    cobranca.regua_pausada_motivo = dados.motivo or "atendimento humano"
    cob.registrar(
        db,
        "regua_pausada",
        f"Régua pausada: {cobranca.regua_pausada_motivo}.",
        origem="equipe",
        venda_id=venda_id,
    )
    db.commit()
    return detalhe(db, venda_id)


@router.post("/vendas/{venda_id}/retomar", response_model=schemas.CobrancaDetalhe)
def retomar(
    venda_id: int,
    _: Usuario = Depends(exigir(P.cobranca_gerir)),
    db: Session = Depends(obter_db),
):
    cobranca = _carregar(db, venda_id)
    cobranca.regua_pausada = False
    cobranca.regua_pausada_motivo = None
    cob.registrar(db, "regua_retomada", "Régua retomada.", origem="equipe", venda_id=venda_id)
    db.commit()
    return detalhe(db, venda_id)


@router.post("/vendas/{venda_id}/conciliar", response_model=schemas.ConciliacaoOut)
def conciliar_venda(
    venda_id: int,
    usuario: Usuario = Depends(exigir(P.cobranca_gerir)),
    db: Session = Depends(obter_db),
):
    _carregar(db, venda_id)
    return cob.conciliar(db, [venda_id], usuario=usuario)


@router.post("/conciliar", response_model=schemas.ConciliacaoOut)
def conciliar_tudo(
    usuario: Usuario = Depends(exigir(P.cobranca_gerir)),
    db: Session = Depends(obter_db),
):
    """Confere agora com o Asaas tudo o que está em aberto (o agendador faz isso sozinho)."""
    return cob.conciliar(db, usuario=usuario)


# ---------- ações na parcela


def _parcela(db: Session, parcela_id: int) -> Parcela:
    parcela = db.scalar(
        select(Parcela)
        .where(Parcela.id == parcela_id)
        .options(
            selectinload(Parcela.cobranca).selectinload(Cobranca.parcelas),
            selectinload(Parcela.venda).selectinload(Venda.cliente),
            selectinload(Parcela.venda).selectinload(Venda.veiculo),
        )
    )
    if parcela is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Parcela não encontrada.")
    return parcela


def _em_aberto(parcela: Parcela) -> None:
    if not parcela.em_aberto:
        raise HTTPException(409, "Esta parcela não está em aberto.")


@router.post("/parcelas/{parcela_id}/promessa", response_model=schemas.CobrancaDetalhe)
def registrar_promessa(
    parcela_id: int,
    dados: schemas.PromessaCriar,
    _: Usuario = Depends(exigir(P.cobranca_gerir)),
    db: Session = Depends(obter_db),
):
    """O cliente prometeu pagar até uma data: a régua desta parcela pausa até lá. Passou a
    data sem pagamento, a régua retoma sozinha."""
    parcela = _parcela(db, parcela_id)
    _em_aberto(parcela)
    dia = hoje()
    if dados.ate < dia:
        raise HTTPException(422, "A promessa precisa ser para hoje ou depois.")
    if dados.ate > dia + timedelta(days=60):
        raise HTTPException(422, "Promessa de no máximo 60 dias. Para mais, faça um acordo.")
    parcela.promessa_ate = dados.ate
    parcela.promessa_obs = dados.obs
    cob.registrar(
        db,
        "promessa",
        f"Promessa de pagamento da parcela {parcela.numero} até {dados.ate:%d/%m/%Y}"
        + (f": {dados.obs}" if dados.obs else "."),
        origem="equipe",
        venda_id=parcela.venda_id,
        parcela_id=parcela.id,
    )
    db.commit()
    return detalhe(db, parcela.venda_id)


@router.delete("/parcelas/{parcela_id}/promessa", response_model=schemas.CobrancaDetalhe)
def retirar_promessa(
    parcela_id: int,
    _: Usuario = Depends(exigir(P.cobranca_gerir)),
    db: Session = Depends(obter_db),
):
    parcela = _parcela(db, parcela_id)
    parcela.promessa_ate = None
    parcela.promessa_obs = None
    cob.registrar(
        db,
        "promessa_retirada",
        f"Promessa da parcela {parcela.numero} retirada: a régua volta a valer.",
        origem="equipe",
        venda_id=parcela.venda_id,
        parcela_id=parcela.id,
    )
    db.commit()
    return detalhe(db, parcela.venda_id)


@router.post("/parcelas/{parcela_id}/contestacao", response_model=schemas.CobrancaDetalhe)
def contestar(
    parcela_id: int,
    dados: schemas.MotivoOpcional,
    _: Usuario = Depends(exigir(P.cobranca_gerir)),
    db: Session = Depends(obter_db),
):
    """O cliente contesta a parcela: a régua para de cobrar esta parcela até resolver."""
    parcela = _parcela(db, parcela_id)
    _em_aberto(parcela)
    parcela.contestada = True
    parcela.contestacao_motivo = dados.motivo
    cob.registrar(
        db,
        "contestacao",
        f"Parcela {parcela.numero} contestada pelo cliente"
        + (f": {dados.motivo}" if dados.motivo else "."),
        origem="equipe",
        venda_id=parcela.venda_id,
        parcela_id=parcela.id,
    )
    db.commit()
    return detalhe(db, parcela.venda_id)


@router.delete("/parcelas/{parcela_id}/contestacao", response_model=schemas.CobrancaDetalhe)
def resolver_contestacao(
    parcela_id: int,
    _: Usuario = Depends(exigir(P.cobranca_gerir)),
    db: Session = Depends(obter_db),
):
    parcela = _parcela(db, parcela_id)
    parcela.contestada = False
    parcela.contestacao_motivo = None
    cob.registrar(
        db,
        "contestacao_resolvida",
        f"Contestação da parcela {parcela.numero} resolvida: a régua volta a valer.",
        origem="equipe",
        venda_id=parcela.venda_id,
        parcela_id=parcela.id,
    )
    db.commit()
    return detalhe(db, parcela.venda_id)


@router.post("/parcelas/{parcela_id}/ligacao-feita", response_model=schemas.CobrancaDetalhe)
def ligacao_feita(
    parcela_id: int,
    _: Usuario = Depends(exigir(P.cobranca_gerir)),
    db: Session = Depends(obter_db),
):
    parcela = _parcela(db, parcela_id)
    parcela.ligacao_pendente = False
    cob.registrar(
        db,
        "ligacao_feita",
        f"Ligação sobre a parcela {parcela.numero} feita pela equipe.",
        origem="equipe",
        venda_id=parcela.venda_id,
        parcela_id=parcela.id,
    )
    db.commit()
    return detalhe(db, parcela.venda_id)


@router.get("/parcelas/{parcela_id}/pix", response_model=schemas.PixOut)
def pix(
    parcela_id: int,
    _: Usuario = Depends(exigir(P.cobranca_ver)),
    db: Session = Depends(obter_db),
):
    """Pix copia e cola da parcela (gerado pelo Asaas; guardado por um dia)."""
    parcela = _parcela(db, parcela_id)
    _em_aberto(parcela)
    try:
        codigo = cob.obter_pix(db, parcela)
    except ErroAsaas as erro:
        raise HTTPException(status.HTTP_502_BAD_GATEWAY, erro.mensagem) from erro
    db.commit()
    return schemas.PixOut(copia_e_cola=codigo, ilustrativo=parcela.cobranca.ilustrativa)


@router.post("/parcelas/{parcela_id}/reenviar", response_model=schemas.ReenvioOut)
def reenviar(
    parcela_id: int,
    usuario: Usuario = Depends(exigir(P.cobranca_gerir)),
    db: Session = Depends(obter_db),
):
    """Manda a 2ª via (com o Pix) ao cliente pelo canal da cobrança. É ação da equipe: vale
    mesmo com a régua pausada."""
    parcela = _parcela(db, parcela_id)
    _em_aberto(parcela)
    cliente = parcela.venda.cliente
    if not cliente.telefone:
        raise HTTPException(422, "O cliente não tem telefone cadastrado.")
    try:
        codigo = cob.obter_pix(db, parcela)
    except ErroAsaas as erro:
        raise HTTPException(status.HTTP_502_BAD_GATEWAY, erro.mensagem) from erro
    texto = regua.renderizar(SEGUNDA_VIA, regua.contexto(parcela, hoje(), codigo))
    canal = obter_canal()
    envio = canal.enviar(Mensagem(cliente.telefone, texto, parcela.venda_id, parcela.id))
    cob.registrar(
        db,
        "reenvio",
        f"2ª via da parcela {parcela.numero} pela equipe ({envio.status}).",
        origem="equipe",
        usuario=usuario,
        venda_id=parcela.venda_id,
        parcela_id=parcela.id,
        cliente_id=cliente.id,
        dados={"canal": canal.nome, "status": envio.status, "texto": texto},
    )
    db.commit()
    return schemas.ReenvioOut(status=envio.status, detalhe=envio.detalhe, texto=texto)


@router.post("/clientes/{cliente_id}/optout", response_model=schemas.ClienteCobranca)
def optout(
    cliente_id: int,
    dados: schemas.OptOut,
    _: Usuario = Depends(exigir(P.cobranca_gerir)),
    db: Session = Depends(obter_db),
):
    """Cliente pediu para não receber cobrança automática (ou voltou atrás)."""
    cliente = db.get(Cliente, cliente_id)
    if cliente is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Cliente não encontrado.")
    cliente.cobranca_optout = dados.ativo
    cob.registrar(
        db,
        "optout" if dados.ativo else "optout_retirado",
        (
            "Cliente pediu para não receber cobrança automática: só a equipe fala com ele."
            if dados.ativo
            else "Cliente voltou a receber a cobrança automática."
        ),
        origem="equipe",
        cliente_id=cliente.id,
    )
    db.commit()
    return _cliente_out(cliente)


# ---------- régua (configuração: só o dono)


def _regua_out(db: Session) -> schemas.ReguaOut:
    regua.garantir_regua_padrao(db)
    db.commit()
    cfg = regua.configuracao(db)
    contagem = {
        etapa_id: total
        for etapa_id, total in db.execute(
            select(DisparoRegua.etapa_id, func.count(DisparoRegua.id)).group_by(
                DisparoRegua.etapa_id
            )
        )
    }
    etapas = db.scalars(select(EtapaRegua).order_by(EtapaRegua.dias)).all()
    return schemas.ReguaOut(
        etapas=[
            schemas.EtapaOut.model_validate(e).model_copy(
                update={"disparos": contagem.get(e.id, 0)}
            )
            for e in etapas
        ],
        horario=schemas.HorarioCobranca(
            dias_semana=cfg.cobranca_dias_semana,
            hora_inicio=cfg.cobranca_hora_inicio,
            hora_fim=cfg.cobranca_hora_fim,
            feriados=[date.fromisoformat(f) for f in cfg.cobranca_feriados],
        ),
        variaveis=regua.VARIAVEIS,
        canal=obter_canal().nome,
        asaas_configurado=configurado(),
        simulacao_permitida=not obter_config().producao,
    )


@router.get("/regua", response_model=schemas.ReguaOut)
def ver_regua(_: Usuario = Depends(exigir(P.cobranca_ver)), db: Session = Depends(obter_db)):
    return _regua_out(db)


@router.put("/regua/horario", response_model=schemas.ReguaOut)
def editar_horario(
    dados: schemas.HorarioCobranca,
    _: Usuario = Depends(exigir(P.configuracoes_editar)),
    db: Session = Depends(obter_db),
):
    cfg = regua.configuracao(db)
    cfg.cobranca_dias_semana = dados.dias_semana
    cfg.cobranca_hora_inicio = dados.hora_inicio
    cfg.cobranca_hora_fim = dados.hora_fim
    cfg.cobranca_feriados = [f.isoformat() for f in dados.feriados]
    db.commit()
    return _regua_out(db)


def _conferir_texto(texto: str | None) -> None:
    if texto is None:
        return
    desconhecidas = regua.variaveis_desconhecidas(texto)
    if desconhecidas:
        nomes = ", ".join("{" + v + "}" for v in desconhecidas)
        raise HTTPException(422, f"Variável desconhecida no texto: {nomes}.")


def _dias_livres(db: Session, dias: int, ignorar_id: int | None = None) -> None:
    outra = db.scalar(select(EtapaRegua).where(EtapaRegua.dias == dias))
    if outra is not None and outra.id != ignorar_id:
        raise HTTPException(409, f"Já existe a etapa “{outra.nome}” nesse dia (D{dias:+d}).")


@router.post("/regua/etapas", response_model=schemas.ReguaOut, status_code=201)
def criar_etapa(
    dados: schemas.EtapaCriar,
    _: Usuario = Depends(exigir(P.configuracoes_editar)),
    db: Session = Depends(obter_db),
):
    regua.garantir_regua_padrao(db)
    _conferir_texto(dados.texto)
    _dias_livres(db, dados.dias)
    db.add(EtapaRegua(**dados.model_dump()))
    db.commit()
    return _regua_out(db)


@router.patch("/regua/etapas/{etapa_id}", response_model=schemas.ReguaOut)
def editar_etapa(
    etapa_id: int,
    dados: schemas.EtapaEditar,
    _: Usuario = Depends(exigir(P.configuracoes_editar)),
    db: Session = Depends(obter_db),
):
    etapa = db.get(EtapaRegua, etapa_id)
    if etapa is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Etapa não encontrada.")
    campos = dados.model_dump(exclude_unset=True)
    if any(campos.get(c, "") is None for c in ("dias", "nome", "acao", "texto", "ativa")):
        raise HTTPException(422, "Campo obrigatório vazio.")
    _conferir_texto(campos.get("texto"))
    if "dias" in campos:
        _dias_livres(db, campos["dias"], etapa.id)
    for campo, valor in campos.items():
        setattr(etapa, campo, valor)
    db.commit()
    return _regua_out(db)


@router.delete("/regua/etapas/{etapa_id}", response_model=schemas.ReguaOut)
def excluir_etapa(
    etapa_id: int,
    _: Usuario = Depends(exigir(P.configuracoes_editar)),
    db: Session = Depends(obter_db),
):
    etapa = db.get(EtapaRegua, etapa_id)
    if etapa is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Etapa não encontrada.")
    if db.scalar(select(DisparoRegua.id).where(DisparoRegua.etapa_id == etapa.id).limit(1)):
        raise HTTPException(
            409, "Esta etapa já disparou para algum cliente: desative em vez de excluir."
        )
    db.delete(etapa)
    db.commit()
    return _regua_out(db)


@router.post("/regua/simular", response_model=list[schemas.DisparoSimulado])
def simular(
    dados: schemas.SimularRegua,
    _: Usuario = Depends(exigir(P.configuracoes_editar)),
    db: Session = Depends(obter_db),
):
    """Roda a régua dia a dia com datas simuladas e devolve o que seria enviado. Não grava
    nem envia nada. Recusada em produção."""
    if obter_config().producao:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Simulação de datas não roda em produção.")
    try:
        disparos = regua.simular(db, dados.desde or hoje(), dados.ate)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    return [
        schemas.DisparoSimulado(
            dia=d.dia,
            venda_id=d.venda_id,
            parcela=d.parcela,
            cliente=d.cliente,
            etapa=d.etapa,
            etapa_dias=d.etapa_dias,
            acao=d.acao,
            status=d.status,
            texto=d.texto,
            detalhe=d.detalhe,
        )
        for d in disparos
    ]
