"""Histórico do Asaas: tudo o que está na conta da loja (clientes e cobranças, inclusive de antes
do sistema), só leitura. Por enquanto só a conta de TI (chave no usuário) vê, traz os carnês
de antes do sistema como vendas importadas e libera para a equipe; depois da liberação, o
histórico é de dono, gerente e financeiro e o dono também importa (`app/permissoes.py`).
Regras em `app/historico_asaas.py` e `app/importacao_asaas.py`."""

import re
from collections import defaultdict
from datetime import date
from decimal import Decimal

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Query, status
from sqlalchemy import and_, func, or_, select
from sqlalchemy.orm import Session

from app import asaas, importacao_asaas, regua, schemas
from app import historico_asaas as H
from app.cobranca import STATUS_ASAAS
from app.config import obter_config
from app.db import obter_db
from app.models import (
    AsaasCliente,
    AsaasCobrancaEspelho,
    AsaasSincronizacao,
    Cliente,
    Cobranca,
    Parcela,
    Usuario,
    Venda,
)
from app.permissoes import P, exigir, pode
from app.tempo import agora, hoje

router = APIRouter(prefix="/asaas-historico", tags=["historico-asaas"])
ZERO = Decimal("0.00")
LIMITE = 500

STATUS_TEXTO = {
    **STATUS_ASAAS,
    "PENDING": "A vencer",
    "AWAITING_RISK_ANALYSIS": "Em análise",
    "DUNNING_RECEIVED": "Recebida (negativação)",
}


def _sinc(db: Session, s: AsaasSincronizacao | None) -> schemas.AsaasSincronizacaoOut | None:
    if s is None:
        return None
    nome = db.get(Usuario, s.por_id).nome if s.por_id else None
    return schemas.AsaasSincronizacaoOut.model_validate(s).model_copy(update={"por_nome": nome})


def _venda_da_cobranca():
    """Junção com a parcela do sistema (mesmo id do Asaas)."""
    return Parcela.asaas_id == AsaasCobrancaEspelho.id


def _cobranca_out(
    c: AsaasCobrancaEspelho,
    venda_id: int | None,
    cliente_nome: str | None = None,
    total_parcelas: int | None = None,
) -> schemas.AsaasCobrancaOut:
    return schemas.AsaasCobrancaOut(
        id=c.id,
        cliente_id=c.cliente_id,
        cliente_nome=cliente_nome,
        parcelamento_id=c.parcelamento_id,
        numero_parcela=c.numero_parcela,
        total_parcelas=total_parcelas,
        valor=c.valor,
        valor_liquido=c.valor_liquido,
        status=c.status,
        status_texto="Excluída no Asaas"
        if c.excluida
        else STATUS_TEXTO.get(c.status or "", c.status or "—"),
        grupo=H.grupo(c.status, c.excluida),
        forma=c.forma,
        vencimento=c.vencimento,
        pago_em=c.pago_em,
        criada_em=c.criada_em,
        descricao=c.descricao,
        link_fatura=c.link_fatura,
        excluida=c.excluida,
        venda_id=venda_id,
    )


def _nome(cliente: AsaasCliente | None, cliente_id: str | None) -> str:
    if cliente is not None and cliente.nome:
        return cliente.nome
    return f"Cliente sem cadastro no Asaas ({cliente_id or 'sem código'})"


@router.get("/resumo", response_model=schemas.AsaasHistoricoResumo)
def resumo(
    _: Usuario = Depends(exigir(P.asaas_historico)),
    db: Session = Depends(obter_db),
):
    H.em_andamento(db)  # fecha a que ficou "rodando" de um processo que reiniciou
    ultima = db.scalar(select(AsaasSincronizacao).order_by(AsaasSincronizacao.id.desc()))
    linhas = db.execute(
        select(
            AsaasCobrancaEspelho.status,
            AsaasCobrancaEspelho.excluida,
            Parcela.id.is_not(None),
            func.count(),
            func.coalesce(func.sum(AsaasCobrancaEspelho.valor), 0),
        )
        .outerjoin(Parcela, _venda_da_cobranca())
        .group_by(
            AsaasCobrancaEspelho.status, AsaasCobrancaEspelho.excluida, Parcela.id.is_not(None)
        )
    ).all()
    por_grupo: dict[str, schemas.AsaasTotal] = {}
    fora = schemas.AsaasTotal(quantidade=0, valor=ZERO)
    total = 0
    for situacao, excluida, no_sistema, qtd, valor in linhas:
        g = H.grupo(situacao, excluida)
        atual = por_grupo.get(g, schemas.AsaasTotal(quantidade=0, valor=ZERO))
        por_grupo[g] = schemas.AsaasTotal(
            quantidade=atual.quantidade + qtd, valor=atual.valor + Decimal(valor)
        )
        total += qtd
        if not no_sistema and not excluida:
            fora = schemas.AsaasTotal(
                quantidade=fora.quantidade + qtd, valor=fora.valor + Decimal(valor)
            )
    primeira, ultima_data = db.execute(
        select(func.min(AsaasCobrancaEspelho.vencimento), func.max(AsaasCobrancaEspelho.vencimento))
    ).one()
    return schemas.AsaasHistoricoResumo(
        configurado=asaas.configurado(),
        sandbox="sandbox" in obter_config().asaas_url,
        ultima=_sinc(db, ultima),
        ultima_ok=_sinc(db, H.ultima_ok(db)),
        clientes=db.scalar(
            select(func.count()).select_from(AsaasCliente).where(AsaasCliente.excluido.is_(False))
        )
        or 0,
        cobrancas=total,
        por_grupo=por_grupo,
        fora_do_sistema=fora,
        primeira_cobranca=primeira,
        ultima_cobranca=ultima_data,
    )


@router.get("/meses", response_model=list[schemas.AsaasMes])
def meses(
    _: Usuario = Depends(exigir(P.asaas_historico)),
    db: Session = Depends(obter_db),
):
    """Os 12 meses passados (o que entrou, pela data do pagamento) e os 12 seguintes (o que
    vence e ainda não foi pago), da conta inteira do Asaas."""
    dia = hoje()
    inicio = date(dia.year - 1, dia.month, 1)
    fim = date(dia.year + 1, dia.month, 1)
    mes_pago = func.to_char(AsaasCobrancaEspelho.pago_em, "YYYY-MM")
    mes_venc = func.to_char(AsaasCobrancaEspelho.vencimento, "YYYY-MM")
    ativas = AsaasCobrancaEspelho.excluida.is_(False)
    recebido = dict(
        db.execute(
            select(mes_pago, func.sum(AsaasCobrancaEspelho.valor))
            .where(
                ativas,
                AsaasCobrancaEspelho.status.in_(H.PAGOS | H.EM_DISPUTA),
                AsaasCobrancaEspelho.pago_em >= inicio,
                AsaasCobrancaEspelho.pago_em <= dia,
            )
            .group_by(mes_pago)
        ).all()
    )
    a_receber = dict(
        db.execute(
            select(mes_venc, func.sum(AsaasCobrancaEspelho.valor))
            .where(
                ativas,
                AsaasCobrancaEspelho.status.in_(H.A_VENCER | H.VENCIDOS),
                AsaasCobrancaEspelho.vencimento >= inicio,
                AsaasCobrancaEspelho.vencimento < fim,
            )
            .group_by(mes_venc)
        ).all()
    )
    saida = []
    ano, mes = inicio.year, inicio.month
    while date(ano, mes, 1) < fim:
        chave = f"{ano:04d}-{mes:02d}"
        saida.append(
            schemas.AsaasMes(
                mes=chave,
                recebido=Decimal(recebido.get(chave) or 0),
                a_receber=Decimal(a_receber.get(chave) or 0),
            )
        )
        ano, mes = (ano + 1, 1) if mes == 12 else (ano, mes + 1)
    return saida


@router.post(
    "/sincronizar",
    response_model=schemas.AsaasSincronizacaoOut,
    status_code=status.HTTP_202_ACCEPTED,
)
def sincronizar(
    tarefas: BackgroundTasks,
    eu: Usuario = Depends(exigir(P.asaas_historico)),
    db: Session = Depends(obter_db),
):
    """Atualiza o espelho lendo a conta inteira. Responde na hora ("rodando"); a tela acompanha
    pelo resumo. Pedido repetido enquanto uma roda devolve a que está rodando."""
    if not asaas.configurado():
        raise HTTPException(
            status.HTTP_409_CONFLICT, "O Asaas não está configurado no servidor (falta a chave)."
        )
    rodando = H.em_andamento(db)
    if rodando is not None:
        return _sinc(db, rodando)
    sinc = H.iniciar(db, eu.id)
    tarefas.add_task(H.executar, sinc.id)
    return _sinc(db, sinc)


def _so_digitos(texto: str) -> str:
    return re.sub(r"\D", "", texto)


@router.get("/clientes", response_model=schemas.AsaasClientesPagina)
def clientes(
    busca: str | None = Query(None, max_length=100),
    filtro: str | None = Query(None, pattern="^(vencidos|a_vencer|quitados|fora_do_sistema)$"),
    _: Usuario = Depends(exigir(P.asaas_historico)),
    db: Session = Depends(obter_db),
):
    """Clientes do Asaas com o que pagaram e o que devem (de todas as cobranças)."""
    somas: dict[str | None, dict] = defaultdict(
        lambda: {
            "cobrancas": 0,
            "recebido": ZERO,
            "a_vencer": ZERO,
            "vencido": ZERO,
            "vencidas": 0,
            "ultimo": None,
            "fora": 0,
        }
    )
    linhas = db.execute(
        select(
            AsaasCobrancaEspelho.cliente_id,
            AsaasCobrancaEspelho.status,
            AsaasCobrancaEspelho.excluida,
            Parcela.id.is_not(None),
            func.count(),
            func.coalesce(func.sum(AsaasCobrancaEspelho.valor), 0),
            func.max(AsaasCobrancaEspelho.vencimento),
        )
        .outerjoin(Parcela, _venda_da_cobranca())
        .group_by(
            AsaasCobrancaEspelho.cliente_id,
            AsaasCobrancaEspelho.status,
            AsaasCobrancaEspelho.excluida,
            Parcela.id.is_not(None),
        )
    ).all()
    for cliente_id, situacao, excluida, no_sistema, qtd, valor, ultimo in linhas:
        s = somas[cliente_id]
        if excluida:
            continue
        g = H.grupo(situacao)
        s["cobrancas"] += qtd
        if g == "recebida":
            s["recebido"] += Decimal(valor)
        elif g == "a_vencer":
            s["a_vencer"] += Decimal(valor)
        elif g == "vencida":
            s["vencido"] += Decimal(valor)
            s["vencidas"] += qtd
        if not no_sistema:
            s["fora"] += qtd
        if ultimo and (s["ultimo"] is None or ultimo > s["ultimo"]):
            s["ultimo"] = ultimo

    cadastros = {c.id: c for c in db.scalars(select(AsaasCliente))}
    no_sistema = dict(
        db.execute(select(Cliente.asaas_id, Cliente.id).where(Cliente.asaas_id.is_not(None))).all()
    )
    ids = set(cadastros) | {i for i in somas if i is not None}
    if None in somas:
        ids.add(None)  # type: ignore[arg-type]
    itens: list[schemas.AsaasClienteResumo] = []
    termo = (busca or "").strip().lower()
    digitos = _so_digitos(termo)
    for cliente_id in ids:
        cad = cadastros.get(cliente_id) if cliente_id else None
        s = somas[cliente_id]
        nome = _nome(cad, cliente_id)
        if termo and termo not in nome.lower():
            doc = _so_digitos((cad.cpf_cnpj or "") if cad else "")
            if not (len(digitos) >= 3 and digitos in doc):
                continue
        if filtro == "vencidos" and not s["vencido"]:
            continue
        if filtro == "a_vencer" and not s["a_vencer"]:
            continue
        if filtro == "quitados" and (s["vencido"] or s["a_vencer"] or not s["cobrancas"]):
            continue
        if filtro == "fora_do_sistema" and not s["fora"]:
            continue
        itens.append(
            schemas.AsaasClienteResumo(
                id=cliente_id or "",
                nome=nome,
                cpf_cnpj=cad.cpf_cnpj if cad else None,
                telefone=(cad.celular or cad.telefone) if cad else None,
                excluido=bool(cad and cad.excluido),
                cobrancas=s["cobrancas"],
                recebido=s["recebido"],
                a_vencer=s["a_vencer"],
                vencido=s["vencido"],
                vencidas=s["vencidas"],
                ultimo_vencimento=s["ultimo"],
                cliente_sistema_id=no_sistema.get(cliente_id) if cliente_id else None,
            )
        )
    # Quem deve primeiro (mais vencido), depois quem tem a vencer, depois por nome.
    itens.sort(key=lambda i: (-i.vencido, -i.a_vencer, i.nome.lower()))
    return schemas.AsaasClientesPagina(total=len(itens), itens=itens[:LIMITE])


@router.get("/clientes/{cliente_id}", response_model=schemas.AsaasClienteDetalhe)
def cliente(
    cliente_id: str,
    _: Usuario = Depends(exigir(P.asaas_historico)),
    db: Session = Depends(obter_db),
):
    """Um cliente com todas as cobranças, agrupadas por carnê (parcelamento) e as avulsas."""
    cad = db.get(AsaasCliente, cliente_id)
    linhas = db.execute(
        select(AsaasCobrancaEspelho, Parcela.venda_id)
        .outerjoin(Parcela, _venda_da_cobranca())
        .where(AsaasCobrancaEspelho.cliente_id == cliente_id)
        .order_by(
            AsaasCobrancaEspelho.vencimento.desc().nulls_last(),
            AsaasCobrancaEspelho.numero_parcela.desc().nulls_last(),
        )
    ).all()
    if cad is None and not linhas:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Cliente não encontrado no histórico.")

    grupos: dict[str | None, list] = defaultdict(list)
    for c, venda_id in linhas:
        grupos[c.parcelamento_id].append((c, venda_id))
    carnes: list[schemas.AsaasCarne] = []
    for parcelamento_id, itens in grupos.items():
        total = len([c for c, _ in itens if not c.excluida]) if parcelamento_id else None
        ordenadas = sorted(
            itens,
            key=lambda x: (x[0].numero_parcela or 0, x[0].vencimento or date.min),
        )
        parcelas = [_cobranca_out(c, v, total_parcelas=total) for c, v in ordenadas]
        ativas = [p for p in parcelas if not p.excluida]

        def soma(grupo: str, ativas=ativas) -> Decimal:
            return sum((p.valor or ZERO for p in ativas if p.grupo == grupo), ZERO)

        carnes.append(
            schemas.AsaasCarne(
                parcelamento_id=parcelamento_id,
                descricao=next((p.descricao for p in parcelas if p.descricao), None),
                parcelas=parcelas,
                valor_total=sum((p.valor or ZERO for p in ativas), ZERO),
                recebido=soma("recebida"),
                em_aberto=soma("a_vencer") + soma("vencida"),
                vencido=soma("vencida"),
                venda_id=next((p.venda_id for p in parcelas if p.venda_id), None),
            )
        )
    # Carnês com vencido primeiro; depois o mais recente; avulsas no fim.
    carnes.sort(
        key=lambda c: (
            c.parcelamento_id is None,
            -c.vencido,
            -max((p.vencimento or date.min).toordinal() for p in c.parcelas),
        )
    )
    sistema = db.scalar(select(Cliente.id).where(Cliente.asaas_id == cliente_id))
    return schemas.AsaasClienteDetalhe(
        id=cliente_id,
        nome=_nome(cad, cliente_id),
        cpf_cnpj=cad.cpf_cnpj if cad else None,
        email=cad.email if cad else None,
        telefone=cad.telefone if cad else None,
        celular=cad.celular if cad else None,
        cadastrado_em=cad.cadastrado_em if cad else None,
        excluido=bool(cad and cad.excluido),
        cliente_sistema_id=sistema,
        carnes=carnes,
    )


@router.get("/cobrancas", response_model=schemas.AsaasCobrancasPagina)
def cobrancas(
    grupo: str | None = Query(
        None, pattern="^(recebida|a_vencer|vencida|estornada|excluida|outra)$"
    ),
    de: date | None = None,
    ate: date | None = None,
    por: str = Query("vencimento", pattern="^(vencimento|pagamento)$"),
    busca: str | None = Query(None, max_length=100),
    fora_do_sistema: bool = False,
    _: Usuario = Depends(exigir(P.asaas_historico)),
    db: Session = Depends(obter_db),
):
    """Todas as cobranças, com filtros. `por=pagamento` filtra o período pela data do
    pagamento (o que entrou no mês); o padrão é pelo vencimento."""
    campo_data = (
        AsaasCobrancaEspelho.pago_em if por == "pagamento" else AsaasCobrancaEspelho.vencimento
    )
    condicoes = []
    if de:
        condicoes.append(campo_data >= de)
    if ate:
        condicoes.append(campo_data <= ate)
    if grupo == "excluida":
        condicoes.append(AsaasCobrancaEspelho.excluida.is_(True))
    elif grupo:
        conjunto = {
            "recebida": H.PAGOS | H.EM_DISPUTA,
            "a_vencer": H.A_VENCER,
            "vencida": H.VENCIDOS,
            "estornada": {"REFUNDED"},
        }.get(grupo)
        condicoes.append(AsaasCobrancaEspelho.excluida.is_(False))
        if conjunto is not None:
            condicoes.append(AsaasCobrancaEspelho.status.in_(conjunto))
        else:  # outra
            todos = H.PAGOS | H.EM_DISPUTA | H.A_VENCER | H.VENCIDOS | {"REFUNDED"}
            condicoes.append(
                or_(
                    AsaasCobrancaEspelho.status.is_(None), AsaasCobrancaEspelho.status.not_in(todos)
                )
            )
    if fora_do_sistema:
        condicoes.append(Parcela.id.is_(None))
    termo = (busca or "").strip()
    if termo:
        like = f"%{termo}%"
        digitos = _so_digitos(termo)
        opcoes = [
            AsaasCliente.nome.ilike(like),
            AsaasCobrancaEspelho.descricao.ilike(like),
            AsaasCobrancaEspelho.id == termo,
        ]
        if len(digitos) >= 3:
            opcoes.append(AsaasCliente.cpf_cnpj.contains(digitos))
        condicoes.append(or_(*opcoes))
    base = (
        select(AsaasCobrancaEspelho, Parcela.venda_id, AsaasCliente.nome)
        .outerjoin(Parcela, _venda_da_cobranca())
        .outerjoin(AsaasCliente, AsaasCliente.id == AsaasCobrancaEspelho.cliente_id)
        .where(and_(*condicoes) if condicoes else True)
    )
    sub = base.with_only_columns(AsaasCobrancaEspelho.id, AsaasCobrancaEspelho.valor).subquery()
    contagem = db.execute(select(func.count(), func.coalesce(func.sum(sub.c.valor), 0))).one()
    linhas = db.execute(
        base.order_by(campo_data.desc().nulls_last(), AsaasCobrancaEspelho.id.desc()).limit(LIMITE)
    ).all()
    return schemas.AsaasCobrancasPagina(
        total=contagem[0],
        soma=Decimal(contagem[1]),
        itens=[
            _cobranca_out(c, venda_id, cliente_nome=nome or _nome(None, c.cliente_id))
            for c, venda_id, nome in linhas
        ],
    )


# ---------- trazer para dentro do sistema (vendas importadas)


@router.get("/importacao", response_model=schemas.ImportacaoPrevia)
def importacao_previa(
    usuario: Usuario = Depends(exigir(P.asaas_historico)),
    db: Session = Depends(obter_db),
):
    """O que ainda está só no Asaas, agrupado como vai entrar: um carnê = uma venda importada
    (as avulsas de um cliente viram uma). Nada é gravado aqui."""
    grupos = importacao_asaas.grupos_pendentes(db)
    cadastros = {
        c.id: c
        for c in db.scalars(
            select(AsaasCliente).where(
                AsaasCliente.id.in_({g.cliente_id for g in grupos if g.cliente_id})
            )
        )
    }
    acrescenta = dict(
        db.execute(
            select(Cobranca.id, Cobranca.venda_id).where(
                Cobranca.id.in_(
                    {g.cobranca_existente_id for g in grupos if g.cobranca_existente_id}
                )
            )
        ).all()
    )
    itens = []
    for g in grupos:
        cad = cadastros.get(g.cliente_id) if g.cliente_id else None
        sistema = importacao_asaas.cliente_do_sistema(db, cad, g.cliente_id)
        v = importacao_asaas.veiculo_da_descricao(g.descricao())
        grupos_valor: dict[str, Decimal] = defaultdict(lambda: ZERO)
        for c in g.cobrancas:
            grupos_valor[H.grupo(c.status)] += c.valor or ZERO
        vencimentos = sorted(c.vencimento for c in g.cobrancas if c.vencimento)
        itens.append(
            schemas.ImportacaoItem(
                chave=g.chave,
                avulsas=g.parcelamento_id is None,
                cliente_nome=_nome(cad, g.cliente_id),
                cpf_cnpj=cad.cpf_cnpj if cad else None,
                cliente_sistema_id=sistema.id if sistema else None,
                descricao=g.descricao() or None,
                veiculo=schemas.ImportacaoVeiculo(
                    tipo=v.tipo,
                    marca=v.marca,
                    modelo=v.modelo,
                    ano=v.ano,
                    placa=v.placa,
                    identificado=v.identificado,
                ),
                parcelas=len(g.cobrancas),
                valor_total=sum((c.valor or ZERO for c in g.cobrancas), ZERO),
                recebido=grupos_valor["recebida"],
                em_aberto=grupos_valor["a_vencer"] + grupos_valor["vencida"],
                vencido=grupos_valor["vencida"],
                primeiro_vencimento=vencimentos[0] if vencimentos else None,
                ultimo_vencimento=vencimentos[-1] if vencimentos else None,
                acrescenta_venda_id=acrescenta.get(g.cobranca_existente_id)
                if g.cobranca_existente_id
                else None,
            )
        )
    # Quem deve primeiro; depois quem tem mais em aberto.
    itens.sort(key=lambda i: (-i.vencido, -i.em_aberto, i.cliente_nome.lower()))
    return schemas.ImportacaoPrevia(
        carnes=len(itens),
        parcelas=sum(i.parcelas for i in itens),
        em_aberto=sum((i.em_aberto for i in itens), ZERO),
        vencido=sum((i.vencido for i in itens), ZERO),
        veiculos_identificados=sum(1 for i in itens if i.veiculo.identificado),
        ja_importadas=db.scalar(
            select(func.count()).select_from(Venda).where(Venda.importada.is_(True))
        )
        or 0,
        pode_importar=pode(usuario, P.asaas_importar),
        **_liberacao(db),
        itens=itens,
    )


def _liberacao(db: Session) -> dict:
    cfg = regua.configuracao(db)
    por = (
        db.get(Usuario, cfg.asaas_importadas_liberadas_por_id)
        if cfg.asaas_importadas_liberadas_por_id
        else None
    )
    return {
        "liberadas_em": cfg.asaas_importadas_liberadas_em,
        "liberadas_por": por.nome if por else None,
    }


@router.post("/importacao/liberacao", status_code=status.HTTP_204_NO_CONTENT)
def liberar(
    usuario: Usuario = Depends(exigir(P.asaas_importar)),
    db: Session = Depends(obter_db),
):
    """Libera as vendas importadas para a equipe: aparecem na cobrança para todos, a régua
    passa a correr nelas e o histórico abre para dono, gerente e financeiro."""
    cfg = regua.configuracao(db)
    if cfg.asaas_importadas_liberadas_em is None:
        cfg.asaas_importadas_liberadas_em = agora()
        cfg.asaas_importadas_liberadas_por_id = usuario.id
        db.commit()


@router.delete("/importacao/liberacao", status_code=status.HTTP_204_NO_CONTENT)
def voltar_para_a_ti(
    usuario: Usuario = Depends(exigir(P.asaas_importar)),
    db: Session = Depends(obter_db),
):
    """Volta a ser só da TI (quem tem a chave): some para o resto da equipe e a régua para."""
    if not usuario.acesso_historico_asaas:
        raise HTTPException(
            status.HTTP_403_FORBIDDEN,
            "Só quem tem a chave do histórico do Asaas (a conta de TI) volta a esconder.",
        )
    cfg = regua.configuracao(db)
    cfg.asaas_importadas_liberadas_em = None
    cfg.asaas_importadas_liberadas_por_id = None
    db.commit()


@router.post("/importacao", response_model=schemas.ImportacaoResultado)
def importar(
    dados: schemas.ImportacaoPedido,
    usuario: Usuario = Depends(exigir(P.asaas_importar)),
    db: Session = Depends(obter_db),
):
    """Traz para o sistema os carnês escolhidos (ou todos, sem `chaves`) como vendas
    importadas. Só lê o espelho: nada muda no Asaas. Um carnê com erro não desfaz os outros.
    Depois da primeira vez, o que aparecer no Asaas entra sozinho todo dia."""
    if H.em_andamento(db) is not None:
        raise HTTPException(
            status.HTTP_409_CONFLICT, "O histórico está sendo atualizado. Tente em instantes."
        )
    r = importacao_asaas.importar(
        db, usuario, set(dados.chaves) if dados.chaves is not None else None
    )
    return schemas.ImportacaoResultado(
        vendas=r.vendas,
        acrescentadas=r.acrescentadas,
        parcelas=r.parcelas,
        ligadas_bndv=r.ligadas_bndv,
        erros=r.erros,
    )
