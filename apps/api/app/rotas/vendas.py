from datetime import date

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import and_, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, object_session, selectinload

from app import cobranca, schemas, servicos, venda_pagamentos
from app import documentos_venda as docs
from app.db import obter_db
from app.models import (
    Cobranca,
    CompraAnterior,
    FormaPagamento,
    SituacaoParcela,
    StatusComissao,
    StatusVenda,
    Usuario,
    Venda,
    VendaPagamento,
)
from app.permissoes import (
    P,
    acompanha_proprias,
    conferir_importada,
    exigir,
    pode,
    usuario_atual,
    ve_a_venda,
)
from app.tempo import hoje

router = APIRouter(prefix="/vendas", tags=["vendas"])

_CARGA = (
    selectinload(Venda.veiculo),
    selectinload(Venda.cliente),
    selectinload(Venda.vendedor),
    selectinload(Venda.comissao),
    selectinload(Venda.cobranca).selectinload(Cobranca.parcelas),
    selectinload(Venda.pagamentos),
    selectinload(Venda.devolucao),
)


def serializar_pagamento(parte: VendaPagamento) -> schemas.PagamentoOut:
    troca = None
    if parte.troca:
        troca = schemas.TrocaOut(
            **parte.troca, descricao=venda_pagamentos.descrever_troca(parte.troca)
        )
    return schemas.PagamentoOut(
        id=parte.id,
        tipo=parte.tipo,
        valor=parte.valor,
        meio=parte.meio,
        recebido_em=parte.recebido_em,
        troca=troca,
        veiculo_troca_id=parte.veiculo_troca_id,
        banco=parte.banco,
        contrato=parte.contrato,
        numero_parcelas=parte.numero_parcelas,
        valor_parcela=parte.valor_parcela,
        primeiro_vencimento=parte.primeiro_vencimento,
        taxa_mes=parte.taxa_mes,
        total_parcelado=parte.total_parcelado,
        observacao=parte.observacao,
        descricao=venda_pagamentos.descrever(
            parte, a_vista=venda_pagamentos.so_no_ato(parte.venda.pagamentos)
        ),
    )


def conferir_nao_importada(venda: Venda, acao: str) -> None:
    """Venda importada do Asaas (carnê de antes do sistema) só existe para a cobrança."""
    if venda.importada:
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            f"Venda importada do Asaas (de antes do sistema): não dá para {acao} por aqui. "
            "O carnê continua sendo acompanhado na Cobrança; mudanças no carnê, direto no Asaas.",
        )


def intervalo_do_mes(mes: str) -> tuple[date, date]:
    """'AAAA-MM' → (primeiro dia, primeiro dia do mês seguinte)."""
    try:
        ano, numero = (int(p) for p in mes.split("-"))
        inicio = date(ano, numero, 1)
    except ValueError as exc:
        raise HTTPException(422, "Mês inválido. Use AAAA-MM.") from exc
    fim = date(ano + 1, 1, 1) if numero == 12 else date(ano, numero + 1, 1)
    return inicio, fim


def resumo_cobranca(venda: Venda) -> schemas.CobrancaResumo | None:
    c = venda.cobranca
    if c is None:
        return None
    dia = hoje()
    return schemas.CobrancaResumo(
        status=c.status,
        ilustrativa=c.ilustrativa,
        parcelas=sum(1 for p in c.parcelas if p.renegociada_acordo_id is None),
        pagas=sum(1 for p in c.parcelas if p.situacao == SituacaoParcela.paga),
        em_atraso=sum(1 for p in c.parcelas if p.em_aberto and p.vencimento < dia),
        ultimo_erro=c.ultimo_erro,
        regua_pausada=c.regua_pausada,
    )


def serializar(venda: Venda, usuario: Usuario, aviso: str | None = None) -> schemas.VendaOut:
    propria = venda.vendedor_id == usuario.id
    dados = {
        "id": venda.id,
        "importada": venda.importada,
        "data_venda": venda.data_venda,
        "valor": venda.valor,
        "preco_anunciado": venda.preco_anunciado,
        "pagamentos": [serializar_pagamento(p) for p in venda.pagamentos],
        "forma": venda.forma,
        "status": venda.status,
        "veiculo": schemas.VeiculoRef(
            id=venda.veiculo.id,
            descricao=venda.veiculo.descricao,
            tipo=venda.veiculo.tipo,
            placa=venda.veiculo.placa,
        ),
        "cliente": schemas.ClienteOut.model_validate(venda.cliente),
        "vendedor": schemas.PessoaRef.model_validate(venda.vendedor),
        "banco": venda.banco,
        "entrada": venda.entrada,
        "numero_parcelas": venda.numero_parcelas,
        "valor_parcela": venda.valor_parcela,
        "primeiro_vencimento": venda.primeiro_vencimento,
        "observacoes": venda.observacoes,
        "motivo_cancelamento": venda.motivo_cancelamento,
        "cancelada_em": venda.cancelada_em,
        "cobranca": resumo_cobranca(venda),
        "entregue_em": venda.entregue_em,
        "km_entrega": venda.km_entrega,
        "devolucao": schemas.DevolucaoOut.model_validate(venda.devolucao, from_attributes=True)
        if venda.devolucao is not None
        else None,
        "valor_pago": docs.valor_pago(venda),
        "tem_garantia": docs.tem_garantia(docs.configuracao(object_session(venda))),
        "aviso": aviso,
    }
    if pode(usuario, P.custos_ver) and not venda.importada:  # importada: sem compra nem lucro
        dados.update(
            valor_compra=venda.valor_compra,
            total_custos=venda.total_custos,
            lucro=venda.lucro,
            imposto_aliquota=venda.imposto_aliquota,
            imposto=venda.imposto,
            lucro_liquido=venda.lucro - venda.imposto,
        )
    if venda.comissao is not None and (
        pode(usuario, P.comissoes_ver_todas) or (propria and acompanha_proprias(usuario))
    ):
        c = venda.comissao
        dados["comissao"] = schemas.ComissaoResumo(
            id=c.id,
            valor=c.valor,
            status=c.status,
            regra=c.regra,
            regra_valor=c.regra_valor,
            paga_em=c.paga_em,
        )
    return schemas.VendaOut(**dados)


def _obter(db: Session, venda_id: int, usuario: Usuario) -> Venda:
    venda = db.scalar(select(Venda).where(Venda.id == venda_id).options(*_CARGA))
    # Venda que a pessoa não acompanha responde 404, para não revelar que existe.
    if venda is None or not ve_a_venda(usuario, venda.vendedor_id):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Venda não encontrada.")
    conferir_importada(usuario, venda)
    return venda


@router.get("", response_model=list[schemas.VendaOut])
def listar(
    mes: str | None = Query(None, description="AAAA-MM"),
    vendedor_id: int | None = None,
    incluir_canceladas: bool = False,
    usuario: Usuario = Depends(usuario_atual),
    db: Session = Depends(obter_db),
):
    if not (pode(usuario, P.vendas_ver_todas) or acompanha_proprias(usuario)):
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Seu perfil não acompanha as vendas.")
    consulta = select(Venda).options(*_CARGA)
    if not pode(usuario, P.vendas_ver_todas):
        consulta = consulta.where(Venda.vendedor_id == usuario.id)
    elif vendedor_id is not None:
        consulta = consulta.where(Venda.vendedor_id == vendedor_id)
    if mes:
        inicio, fim = intervalo_do_mes(mes)
        consulta = consulta.where(Venda.data_venda >= inicio, Venda.data_venda < fim)
    if not incluir_canceladas:
        consulta = consulta.where(Venda.status == StatusVenda.ativa)
    # Vendas importadas do Asaas (carnês de antes do sistema) ficam na cobrança, não na lista.
    consulta = consulta.where(Venda.importada.is_(False))
    consulta = consulta.order_by(Venda.data_venda.desc(), Venda.id.desc()).limit(500)
    return [serializar(v, usuario) for v in db.scalars(consulta)]


@router.get("/anteriores", response_model=list[schemas.VendaAnterior])
def anteriores(
    mes: str | None = Query(None, description="AAAA-MM; sem ele, todas"),
    usuario: Usuario = Depends(exigir(P.vendas_ver_todas)),
    db: Session = Depends(obter_db),
):
    """As vendas que não foram registradas no sistema, para a lista de Vendas: as do BNDV (o
    BNDV não trouxe valores) e os carnês trazidos do Asaas (o valor é o do carnê; só para quem
    vê as importadas). A do BNDV ligada ao carnê (`app/cruzamento.py`) sai uma vez só, com o
    carnê. A tela soma tudo na lista; lucro, imposto, comissões e relatório do contador
    continuam só com as registradas no sistema (sem custo de compra não há lucro)."""
    inicio = fim = None
    if mes:
        inicio, fim = intervalo_do_mes(mes)
    ve_importadas = pode(usuario, P.asaas_importadas)

    compras_q = select(CompraAnterior).order_by(
        CompraAnterior.data_venda.desc(), CompraAnterior.id.desc()
    )
    if inicio is not None:
        compras_q = compras_q.where(
            CompraAnterior.data_venda >= inicio, CompraAnterior.data_venda < fim
        )
    compras = db.scalars(compras_q.limit(2000)).all()

    importadas: dict[int, Venda] = {}
    if ve_importadas:
        ligadas = {c.venda_id for c in compras if c.venda_id}
        vq = select(Venda).where(Venda.importada.is_(True)).options(*_CARGA)
        if inicio is not None:
            # as do mês e as ligadas a uma compra do BNDV do mês (a data é a do BNDV)
            vq = vq.where(
                or_(
                    and_(Venda.data_venda >= inicio, Venda.data_venda < fim),
                    Venda.id.in_(ligadas),
                )
            )
        importadas = {v.id: v for v in db.scalars(vq)}

    def carne(venda: Venda | None) -> dict:
        if venda is None:
            return {}
        return {"venda_id": venda.id, "carne": resumo_cobranca(venda), "carne_valor": venda.valor}

    itens: list[schemas.VendaAnterior] = []
    usadas: set[int] = set()
    for c in compras:
        venda = importadas.get(c.venda_id) if c.venda_id else None
        if venda is not None:
            usadas.add(venda.id)
        itens.append(
            schemas.VendaAnterior(
                chave=f"bndv-{c.id}",
                origem="bndv",
                data_venda=c.data_venda,
                veiculo=c.veiculo,
                placa=c.placa,
                comprador=c.comprador,
                cliente_id=c.cliente_id,
                **carne(venda),
            )
        )
    ligadas_a_outro_mes = set(
        db.scalars(
            select(CompraAnterior.venda_id).where(
                CompraAnterior.venda_id.in_([i for i in importadas if i not in usadas])
            )
        )
    )
    for v in importadas.values():
        if v.id in usadas or v.id in ligadas_a_outro_mes:
            continue  # sai junto com a compra do BNDV (que pode ser de outro mês)
        itens.append(
            schemas.VendaAnterior(
                chave=f"asaas-{v.id}",
                origem="asaas",
                data_venda=v.data_venda,
                data_aproximada=True,
                veiculo=v.veiculo.descricao,
                placa=v.veiculo.placa,
                comprador=v.cliente.nome,
                cliente_id=v.cliente_id,
                **carne(v),
            )
        )
    itens.sort(key=lambda i: (i.data_venda, i.chave), reverse=True)
    return itens


@router.post("", response_model=schemas.VendaOut, status_code=status.HTTP_201_CREATED)
def registrar(
    dados: schemas.VendaCriar,
    usuario: Usuario = Depends(exigir(P.vendas_registrar)),
    db: Session = Depends(obter_db),
):
    venda = servicos.registrar_venda(db, dados, usuario)
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            "Não foi possível registrar: veículo já vendido, CPF/CNPJ já cadastrado ou placa "
            "da troca já cadastrada.",
        ) from exc
    # Venda gravada; agora o carnê no Asaas (falha fica registrada, a venda não se perde).
    if venda.forma == FormaPagamento.parcelado_loja:
        cobranca.criar_carne(db, venda.id, usuario=usuario)
    # Quem registra mas não acompanha (vendedor) recebe só a confirmação do que acabou de
    # informar: depois disso a venda não aparece mais para ele.
    if not ve_a_venda(usuario, venda.vendedor_id):
        db.expire_all()
        registrada = db.scalar(select(Venda).where(Venda.id == venda.id).options(*_CARGA))
        return serializar(registrada, usuario)
    return serializar(_obter(db, venda.id, usuario), usuario)


@router.post("/previa", response_model=schemas.VendaPrevia)
def previa(
    dados: schemas.VendaCriar,
    usuario: Usuario = Depends(exigir(P.vendas_registrar)),
    db: Session = Depends(obter_db),
):
    """Venda nova: o resumo antes de confirmar, com as mesmas regras da baixa. Não grava."""
    try:
        return servicos.previa_venda(db, dados, usuario)
    finally:
        db.rollback()


@router.get("/{venda_id}", response_model=schemas.VendaOut)
def detalhar(
    venda_id: int, usuario: Usuario = Depends(usuario_atual), db: Session = Depends(obter_db)
):
    return serializar(_obter(db, venda_id, usuario), usuario)


@router.post("/{venda_id}/cancelar", response_model=schemas.VendaOut)
def cancelar(
    venda_id: int,
    dados: schemas.VendaCancelar,
    usuario: Usuario = Depends(exigir(P.vendas_cancelar)),
    db: Session = Depends(obter_db),
):
    venda = _obter(db, venda_id, usuario)
    conferir_nao_importada(venda, "cancelar a venda")
    removidos = servicos.cancelar_venda(db, venda, dados.motivo, usuario, dados.devolucao)
    db.commit()
    avisos = [cobranca.cancelar_no_asaas(db, venda.id)]
    if removidos:
        avisos.append("Saiu do estoque o veículo recebido na troca: " + "; ".join(removidos) + ".")
    c = venda.comissao
    if c is not None and c.status == StatusComissao.paga:
        avisos.append(
            f"A comissão desta venda ({venda_pagamentos.moeda(c.valor)}) já tinha sido "
            f"paga a {c.vendedor.nome}: ficou em aviso em Comissões até alguém registrar o acerto."
        )
    aviso = " ".join(a for a in avisos if a) or None
    return serializar(_obter(db, venda.id, usuario), usuario, aviso)


@router.put("/{venda_id}/devolucao", response_model=schemas.VendaOut)
def editar_devolucao(
    venda_id: int,
    dados: schemas.DevolucaoEditar,
    usuario: Usuario = Depends(exigir(P.vendas_cancelar)),
    db: Session = Depends(obter_db),
):
    """Dados da devolução da venda cancelada (termo de devolução), informados depois do
    cancelamento ou corrigidos. O corpo inteiro substitui o que estava."""
    venda = _obter(db, venda_id, usuario)
    conferir_nao_importada(venda, "registrar devolução")
    servicos.gravar_devolucao(venda, dados)
    db.commit()
    return serializar(_obter(db, venda.id, usuario), usuario)


@router.put("/{venda_id}/vendedor", response_model=schemas.VendaOut)
def definir_vendedor(
    venda_id: int,
    dados: schemas.VendedorDaVenda,
    usuario: Usuario = Depends(exigir(P.comissoes_definir)),
    db: Session = Depends(obter_db),
):
    """Quem vendeu e a comissão desta venda (a regra vale só para ela). Comissão nula = venda
    sem comissão. Comissão já paga não muda."""
    venda = _obter(db, venda_id, usuario)
    conferir_nao_importada(venda, "trocar o vendedor nem a comissão")
    servicos.definir_vendedor_e_comissao(db, venda, dados)
    db.commit()
    return serializar(_obter(db, venda.id, usuario), usuario)


@router.patch("/{venda_id}/entrega", response_model=schemas.VendaOut)
def editar_entrega(
    venda_id: int,
    dados: schemas.EntregaEditar,
    usuario: Usuario = Depends(exigir(P.vendas_registrar)),
    db: Session = Depends(obter_db),
):
    """Data/hora e km da entrega do veículo (termo de responsabilidade). Quem registra vendas
    corrige nas que vê (o vendedor, nas dele); na venda cancelada, só quem cancela vendas."""
    venda = _obter(db, venda_id, usuario)
    conferir_nao_importada(venda, "registrar a entrega")
    if venda.status != StatusVenda.ativa and not pode(usuario, P.vendas_cancelar):
        raise HTTPException(
            status.HTTP_403_FORBIDDEN, "Venda cancelada: só quem cancela vendas altera a entrega."
        )
    campos = dados.model_dump(exclude_unset=True)
    atual = schemas.EntregaEditar(
        entregue_em=campos.get("entregue_em", venda.entregue_em),
        km_entrega=campos.get("km_entrega", venda.km_entrega),
    )
    servicos.editar_entrega(venda, atual)
    db.commit()
    return serializar(_obter(db, venda.id, usuario), usuario)
