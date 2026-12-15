"""Linha do veículo: quadro por etapa, débitos da compra, RENAVE, transferência, gravame,
notificação extrajudicial e as pendências do painel. Regras em `app/linha.py`."""

from datetime import UTC, date, datetime, timedelta

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import func, or_, select, true
from sqlalchemy.orm import Session, selectinload

from app import b3, fotos, gravame_b3, linha, schemas
from app import modelos_documento as biblioteca
from app.canais import obter_canal
from app.config import obter_config
from app.db import obter_db
from app.models import (
    AcaoEtapa,
    AvisoLinha,
    CustoVeiculo,
    DebitoVeiculo,
    EtapaTransferencia,
    EtapaVeiculo,
    PosVenda,
    Situacao,
    SituacaoDebito,
    SituacaoGravame,
    StatusVenda,
    TipoCusto,
    TipoVeiculo,
    Usuario,
    Veiculo,
    Venda,
)
from app.permissoes import P, exigir, pode
from app.rotas.documentos_venda import campos_da_emissao, opcoes_out
from app.servicos import recalcular_venda_do_veiculo
from app.tempo import hoje

router = APIRouter(tags=["linha do veículo"])

# Concluído: o quadro mostra os que chegaram lá nos últimos N dias (e os com pendência).
CONCLUIDOS_RECENTES_DIAS = 60
CONCLUIDOS_MAXIMO = 40
AVISOS_RECENTES_DIAS = 7


# ---------- montagem


def _carregar(db: Session, veiculo_id: int, *, travar: bool = False) -> Veiculo:
    consulta = select(Veiculo).where(Veiculo.id == veiculo_id).options(*linha.CARGA_VEICULO)
    if travar:
        consulta = consulta.with_for_update(of=Veiculo)
    veiculo = db.scalar(consulta)
    if veiculo is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Veículo não encontrado.")
    return veiculo


def _pendencias(
    veiculo: Veiculo, pos: PosVenda | None, usuario: Usuario, dia: date
) -> list[schemas.PendenciaOut]:
    return [
        schemas.PendenciaOut(
            tipo=p.tipo,
            gravidade=p.gravidade,
            titulo=p.titulo,
            detalhe=p.detalhe,
            veiculo_id=p.veiculo_id,
            veiculo=p.veiculo,
            venda_id=p.venda_id,
            prazo=p.prazo,
        )
        for p in linha.pendencias_do_veiculo(
            veiculo,
            pos,
            dia,
            ver_pos_venda=pode(usuario, P.linha_pos_venda),
            ver_valores=pode(usuario, P.custos_ver),
        )
    ]


def _bloqueio_a_venda(veiculo: Veiculo) -> str | None:
    """Por que o veículo não pode ir "à venda" agora (com os débitos já carregados)."""
    if veiculo.venda_ativa is not None:
        return "Veículo vendido."
    if veiculo.situacao == Situacao.a_venda:
        return None
    return linha.frase_bloqueio([d for d in veiculo.debitos if d.situacao == SituacaoDebito.aberto])


def _avisos_visiveis(usuario: Usuario):
    """Transferência e gravame só para quem cuida do pós-venda."""
    if pode(usuario, P.linha_pos_venda):
        return true()
    return AvisoLinha.tipo == "debito"


def _debito_out(d: DebitoVeiculo, ver_valores: bool, dia: date) -> schemas.DebitoOut:
    return schemas.DebitoOut(
        id=d.id,
        tipo=d.tipo,
        descricao=d.descricao,
        valor=d.valor if ver_valores else None,
        prazo=d.prazo,
        situacao=d.situacao,
        pago_em=d.pago_em,
        custo_id=d.custo_id,
        custo_automatico=d.custo_automatico,
        dias_para_o_prazo=(d.prazo - dia).days,
    )


def _pos_venda_out(
    db: Session, venda: Venda, pos: PosVenda | None, dia: date
) -> schemas.PosVendaOut:
    prazo = linha.prazo_transferencia(venda)
    tem_carne = venda.cobranca is not None
    return schemas.PosVendaOut(
        venda_id=venda.id,
        data_venda=venda.data_venda,
        forma=venda.forma,
        comprador=schemas.PessoaRef.model_validate(venda.cliente),
        comprador_telefone=venda.cliente.telefone,
        prazo_transferencia=prazo,
        dias_para_o_prazo=(prazo - dia).days,
        transferido_em=pos.transferido_em if pos else None,
        transferencia_obs=pos.transferencia_obs if pos else None,
        tem_gravame=linha.tem_gravame(venda),
        tem_carne=tem_carne,
        carne_quitado=tem_carne and linha.carne_quitado(db, venda.id),
        gravame_situacao=pos.gravame_situacao if pos else SituacaoGravame.sem_gravame,
        gravame_plataforma=pos.gravame_plataforma if pos else None,
        gravame_credor=pos.gravame_credor if pos else None,
        gravame_contrato=pos.gravame_contrato if pos else None,
        gravame_registrado_em=pos.gravame_registrado_em if pos else None,
        gravame_baixado_em=pos.gravame_baixado_em if pos else None,
        gravame_obs=pos.gravame_obs if pos else None,
        gravame_baixa_avisada_em=pos.gravame_baixa_avisada_em if pos else None,
        gravame_b3_se_aplica=gravame_b3.se_aplica(venda),
        gravame_b3_apontamento=pos.gravame_b3_apontamento if pos else None,
        gravame_b3_situacao=pos.gravame_b3_situacao if pos else None,
        gravame_b3_detalhe=pos.gravame_b3_detalhe if pos else None,
        gravame_b3_consultado_em=pos.gravame_b3_consultado_em if pos else None,
    )


ATIVOS = (SituacaoGravame.registrado, SituacaoGravame.baixa_pendente)


def _b3_cancelada(db: Session, veiculo: Veiculo) -> schemas.GravameB3Pendente | None:
    """Venda cancelada deste veículo que deixou gravame ativo na B3."""
    canceladas = {v.id: v for v in veiculo.vendas if v.status != StatusVenda.ativa}
    if not canceladas:
        return None
    pos = db.scalar(
        select(PosVenda)
        .where(
            PosVenda.venda_id.in_(canceladas),
            PosVenda.gravame_b3_apontamento.is_not(None),
            PosVenda.gravame_situacao.in_(ATIVOS),
        )
        .order_by(PosVenda.id.desc())
        .limit(1)
    )
    if pos is None:
        return None
    venda = canceladas[pos.venda_id]
    return schemas.GravameB3Pendente(
        venda_id=venda.id,
        apontamento=pos.gravame_b3_apontamento,
        comprador=venda.cliente.nome,
        data_venda=venda.data_venda,
    )


def _linha_out(
    db: Session, veiculo: Veiculo, usuario: Usuario, aviso: str | None = None
) -> schemas.LinhaVeiculoOut:
    dia = hoje()
    agora = datetime.now(UTC)
    entradas = db.scalars(
        select(EtapaVeiculo)
        .where(EtapaVeiculo.veiculo_id == veiculo.id)
        .order_by(EtapaVeiculo.entrou_em, EtapaVeiculo.id)
    ).all()
    etapas = []
    for i, e in enumerate(entradas):
        fim = entradas[i + 1].entrou_em if i + 1 < len(entradas) else agora
        etapas.append(
            schemas.EtapaDoVeiculo(
                situacao=e.situacao,
                entrou_em=e.entrou_em,
                usuario_nome=e.usuario_nome,
                dias=max((fim - e.entrou_em).days, 0),
            )
        )
    venda = veiculo.venda_ativa
    pos = (
        db.scalar(select(PosVenda).where(PosVenda.venda_id == venda.id))
        if venda is not None
        else None
    )
    ver_valores = pode(usuario, P.custos_ver)
    avisos = db.scalars(
        select(AvisoLinha)
        .where(AvisoLinha.veiculo_id == veiculo.id, _avisos_visiveis(usuario))
        .order_by(AvisoLinha.id.desc())
        .limit(20)
    ).all()
    return schemas.LinhaVeiculoOut(
        veiculo_id=veiculo.id,
        hoje=dia,
        situacao=veiculo.situacao,
        etapas=etapas,
        debitos=[_debito_out(d, ver_valores, dia) for d in veiculo.debitos],
        bloqueio_a_venda=_bloqueio_a_venda(veiculo),
        renave=schemas.RenaveOut(
            entrada_em=veiculo.renave_entrada_em,
            entrada_protocolo=veiculo.renave_entrada_protocolo,
            saida_em=pos.renave_saida_em if pos else None,
            saida_protocolo=pos.renave_saida_protocolo if pos else None,
            tem_venda=venda is not None,
        ),
        pos_venda=(
            _pos_venda_out(db, venda, pos, dia)
            if venda is not None and pode(usuario, P.linha_pos_venda)
            else None
        ),
        gravame_b3_cancelada=(
            _b3_cancelada(db, veiculo) if pode(usuario, P.linha_pos_venda) else None
        ),
        pendencias=_pendencias(veiculo, pos, usuario, dia),
        avisos=[schemas.AvisoLinhaOut.model_validate(a) for a in avisos],
        aviso=aviso,
    )


def _recarregar(db: Session, veiculo_id: int, usuario: Usuario, aviso: str | None = None):
    db.expire_all()
    return _linha_out(db, _carregar(db, veiculo_id), usuario, aviso)


def _nao_futura(dia: date | None, o_que: str) -> None:
    if dia is not None and dia > hoje():
        raise HTTPException(422, f"A data {o_que} não pode ser futura.")


# ---------- linha de um veículo


@router.get("/veiculos/{veiculo_id}/linha", response_model=schemas.LinhaVeiculoOut)
def ver_linha(
    veiculo_id: int,
    # a linha (etapas, débitos com valores, RENAVE, pós-venda) é a parte do quadro: o vendedor
    # não vê (07/12/2026)
    usuario: Usuario = Depends(exigir(P.quadro_ver)),
    db: Session = Depends(obter_db),
):
    return _linha_out(db, _carregar(db, veiculo_id), usuario)


# ---------- débitos da compra


def _debito(veiculo: Veiculo, debito_id: int) -> DebitoVeiculo:
    debito = next((d for d in veiculo.debitos if d.id == debito_id), None)
    if debito is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Débito não encontrado.")
    return debito


@router.post(
    "/veiculos/{veiculo_id}/debitos",
    response_model=schemas.LinhaVeiculoOut,
    status_code=status.HTTP_201_CREATED,
)
def lancar_debito(
    veiculo_id: int,
    dados: schemas.DebitoCriar,
    usuario: Usuario = Depends(exigir(P.estoque_editar)),
    db: Session = Depends(obter_db),
):
    veiculo = _carregar(db, veiculo_id, travar=True)
    veiculo.debitos.append(
        DebitoVeiculo(
            tipo=dados.tipo,
            descricao=dados.descricao,
            valor=dados.valor,
            prazo=dados.prazo,
            situacao=SituacaoDebito.aberto,
            registrado_por_id=usuario.id,
        )
    )
    aviso = None
    if veiculo.situacao == Situacao.a_venda:
        # Não bloqueia o lançamento (o débito existe), mas a tela avisa e o quadro marca.
        aviso = (
            "O veículo está à venda e agora tem débito em aberto. Pague o débito ou tire o "
            "veículo de “à venda”."
        )
    db.commit()
    return _recarregar(db, veiculo_id, usuario, aviso)


@router.patch("/veiculos/{veiculo_id}/debitos/{debito_id}", response_model=schemas.LinhaVeiculoOut)
def editar_debito(
    veiculo_id: int,
    debito_id: int,
    dados: schemas.DebitoEditar,
    usuario: Usuario = Depends(exigir(P.estoque_editar)),
    db: Session = Depends(obter_db),
):
    veiculo = _carregar(db, veiculo_id, travar=True)
    debito = _debito(veiculo, debito_id)
    if debito.situacao == SituacaoDebito.pago:
        raise HTTPException(
            status.HTTP_409_CONFLICT, "Débito pago não muda: reabra o débito para corrigir."
        )
    for campo, valor in dados.model_dump(exclude_unset=True).items():
        if valor is None:
            raise HTTPException(422, f"O campo {campo} é obrigatório.")
        setattr(debito, campo, valor)
    db.commit()
    return _recarregar(db, veiculo_id, usuario)


@router.post(
    "/veiculos/{veiculo_id}/debitos/{debito_id}/pagar", response_model=schemas.LinhaVeiculoOut
)
def pagar_debito(
    veiculo_id: int,
    debito_id: int,
    dados: schemas.DebitoPagar,
    usuario: Usuario = Depends(exigir(P.estoque_editar)),
    db: Session = Depends(obter_db),
):
    """Débito pago vira custo do veículo (tipo débito). Se o pagamento já foi lançado à mão
    como custo, `custo_id` liga o débito a ele em vez de criar outro (não duplica)."""
    veiculo = _carregar(db, veiculo_id, travar=True)
    debito = _debito(veiculo, debito_id)
    if debito.situacao == SituacaoDebito.pago:
        raise HTTPException(status.HTTP_409_CONFLICT, "Este débito já está pago.")
    pago_em = dados.pago_em or hoje()
    _nao_futura(pago_em, "do pagamento")
    if dados.custo_id is not None:
        custo = next((c for c in veiculo.custos if c.id == dados.custo_id), None)
        if custo is None:
            raise HTTPException(status.HTTP_404_NOT_FOUND, "Custo não encontrado neste veículo.")
        if custo.tipo != TipoCusto.debito:
            raise HTTPException(422, "Escolha um custo do tipo “débito pago”.")
        if any(d.custo_id == custo.id for d in veiculo.debitos):
            raise HTTPException(
                status.HTTP_409_CONFLICT, "Este custo já é o pagamento de outro débito."
            )
        debito.custo = custo
        debito.custo_automatico = False
    else:
        custo = CustoVeiculo(
            tipo=TipoCusto.debito,
            descricao=f"{debito.descricao} (débito pago)"[:200],
            valor=debito.valor,
            data=pago_em,
            registrado_por_id=usuario.id,
        )
        veiculo.custos.append(custo)
        debito.custo = custo
        debito.custo_automatico = True
    debito.situacao = SituacaoDebito.pago
    debito.pago_em = pago_em
    recalcular_venda_do_veiculo(veiculo)  # custo depois da venda refaz o lucro
    db.commit()
    return _recarregar(db, veiculo_id, usuario)


@router.post(
    "/veiculos/{veiculo_id}/debitos/{debito_id}/reabrir", response_model=schemas.LinhaVeiculoOut
)
def reabrir_debito(
    veiculo_id: int,
    debito_id: int,
    usuario: Usuario = Depends(exigir(P.estoque_editar)),
    db: Session = Depends(obter_db),
):
    """Desfaz o pagamento: o custo criado com ele sai; um custo lançado à mão só é desligado."""
    veiculo = _carregar(db, veiculo_id, travar=True)
    debito = _debito(veiculo, debito_id)
    if debito.situacao != SituacaoDebito.pago:
        raise HTTPException(status.HTTP_409_CONFLICT, "Este débito já está em aberto.")
    custo = debito.custo
    debito.custo = None
    if custo is not None and debito.custo_automatico:
        veiculo.custos.remove(custo)
    debito.custo_automatico = False
    debito.situacao = SituacaoDebito.aberto
    debito.pago_em = None
    recalcular_venda_do_veiculo(veiculo)
    db.commit()
    return _recarregar(db, veiculo_id, usuario)


@router.delete("/veiculos/{veiculo_id}/debitos/{debito_id}", response_model=schemas.LinhaVeiculoOut)
def excluir_debito(
    veiculo_id: int,
    debito_id: int,
    usuario: Usuario = Depends(exigir(P.estoque_editar)),
    db: Session = Depends(obter_db),
):
    veiculo = _carregar(db, veiculo_id, travar=True)
    debito = _debito(veiculo, debito_id)
    if debito.situacao == SituacaoDebito.pago:
        raise HTTPException(
            status.HTTP_409_CONFLICT, "Débito pago não pode ser excluído: reabra antes."
        )
    veiculo.debitos.remove(debito)
    db.commit()
    return _recarregar(db, veiculo_id, usuario)


# ---------- RENAVE


@router.put("/veiculos/{veiculo_id}/renave/entrada", response_model=schemas.LinhaVeiculoOut)
def renave_entrada(
    veiculo_id: int,
    dados: schemas.RenaveEditar,
    usuario: Usuario = Depends(exigir(P.estoque_editar)),
    db: Session = Depends(obter_db),
):
    _nao_futura(dados.feita_em, "da entrada no RENAVE")
    veiculo = _carregar(db, veiculo_id, travar=True)
    veiculo.renave_entrada_em = dados.feita_em
    veiculo.renave_entrada_protocolo = dados.protocolo if dados.feita_em else None
    db.commit()
    return _recarregar(db, veiculo_id, usuario)


@router.put("/veiculos/{veiculo_id}/renave/saida", response_model=schemas.LinhaVeiculoOut)
def renave_saida(
    veiculo_id: int,
    dados: schemas.RenaveEditar,
    usuario: Usuario = Depends(exigir(P.estoque_editar)),
    db: Session = Depends(obter_db),
):
    _nao_futura(dados.feita_em, "da saída no RENAVE")
    veiculo = _carregar(db, veiculo_id, travar=True)
    venda = veiculo.venda_ativa
    if venda is None:
        raise HTTPException(status.HTTP_409_CONFLICT, "A saída no RENAVE é registrada na venda.")
    if dados.feita_em is not None and dados.feita_em < venda.data_venda:
        raise HTTPException(422, "A saída no RENAVE não pode ser antes da venda.")
    pos = linha.obter_pos_venda(db, venda)
    pos.renave_saida_em = dados.feita_em
    pos.renave_saida_protocolo = dados.protocolo if dados.feita_em else None
    db.commit()
    return _recarregar(db, veiculo_id, usuario)


# ---------- pós-venda: transferência e gravame


def _venda_ativa(db: Session, venda_id: int) -> Venda:
    venda = db.scalar(
        select(Venda)
        .where(Venda.id == venda_id)
        .options(selectinload(Venda.cliente), selectinload(Venda.veiculo))
    )
    if venda is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Venda não encontrada.")
    if venda.status != StatusVenda.ativa:
        raise HTTPException(status.HTTP_409_CONFLICT, "Esta venda foi cancelada.")
    return venda


@router.put("/linha/vendas/{venda_id}/transferencia", response_model=schemas.LinhaVeiculoOut)
def transferencia(
    venda_id: int,
    dados: schemas.TransferenciaEditar,
    usuario: Usuario = Depends(exigir(P.linha_pos_venda)),
    db: Session = Depends(obter_db),
):
    venda = _venda_ativa(db, venda_id)
    _nao_futura(dados.transferido_em, "da transferência")
    if dados.transferido_em is not None and dados.transferido_em < venda.data_venda:
        raise HTTPException(422, "A transferência não pode ser antes da venda.")
    pos = linha.obter_pos_venda(db, venda)
    pos.transferido_em = dados.transferido_em
    pos.transferencia_obs = dados.observacao
    db.commit()
    return _recarregar(db, venda.veiculo_id, usuario)


@router.put("/linha/vendas/{venda_id}/gravame", response_model=schemas.LinhaVeiculoOut)
def gravame(
    venda_id: int,
    dados: schemas.GravameEditar,
    usuario: Usuario = Depends(exigir(P.linha_pos_venda)),
    db: Session = Depends(obter_db),
):
    """Registro (B3) e baixa (Tecnobank) continuam nessas plataformas: aqui só se anota.
    Gravame registrado de carnê da loja já quitado vira "baixa pendente" na hora."""
    venda = _venda_ativa(db, venda_id)
    if not linha.tem_gravame(venda) and dados.situacao != SituacaoGravame.sem_gravame:
        raise HTTPException(422, "Venda à vista não tem gravame.")
    _nao_futura(dados.registrado_em, "do registro do gravame")
    _nao_futura(dados.baixado_em, "da baixa do gravame")
    pos = linha.obter_pos_venda(db, venda)
    pos.gravame_situacao = dados.situacao
    pos.gravame_plataforma = dados.plataforma
    pos.gravame_credor = dados.credor
    pos.gravame_contrato = dados.contrato
    pos.gravame_registrado_em = dados.registrado_em
    pos.gravame_obs = dados.observacao
    if dados.situacao == SituacaoGravame.baixado:
        pos.gravame_baixado_em = dados.baixado_em or hoje()
    else:
        pos.gravame_baixado_em = None
    if dados.situacao != SituacaoGravame.sem_gravame and not pos.gravame_plataforma:
        pos.gravame_plataforma = linha.ONDE_REGISTRAR_GRAVAME
    if dados.situacao == SituacaoGravame.registrado:
        db.flush()
        if pos.gravame_baixa_avisada_em is None:
            linha.conferir_quitacao(db, venda.id)
        elif linha.carne_quitado(db, venda.id):
            pos.gravame_situacao = SituacaoGravame.baixa_pendente  # já avisado antes
    db.commit()
    return _recarregar(db, venda.veiculo_id, usuario)


# ---------- gravame pela API da B3 (app/gravame_b3.py)


def _venda_b3(db: Session, venda_id: int) -> Venda:
    venda = db.scalar(
        select(Venda)
        .where(Venda.id == venda_id)
        .options(
            selectinload(Venda.cliente),
            selectinload(Venda.veiculo),
            selectinload(Venda.pagamentos),
        )
    )
    if venda is None or venda.importada:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Venda não encontrada.")
    if not gravame_b3.se_aplica(venda):
        raise HTTPException(
            422,
            "Gravame pela B3 só na venda parcelada na loja (no financiamento, quem registra é "
            "o banco).",
        )
    return venda


def _escolhas(db: Session, venda: Venda, dados: schemas.GravameB3Escolhas) -> gravame_b3.Escolhas:
    """O que veio da tela; o que não veio fica com a sugestão do sistema."""
    sugestao = gravame_b3.sugestoes(db, venda)
    enviados = dados.model_fields_set
    escolhas = gravame_b3.Escolhas(
        **{
            campo: getattr(dados, campo) if campo in enviados else getattr(sugestao, campo)
            for campo in schemas.GravameB3Escolhas.model_fields
        }
    )
    escolhas.uf_placa = (escolhas.uf_placa or "").upper() or None
    return escolhas


def _b3_out(
    db: Session,
    venda: Venda,
    escolhas: gravame_b3.Escolhas | None = None,
    mensagem: str | None = None,
) -> schemas.GravameB3Out:
    db.expire_all()
    venda = _venda_b3(db, venda.id)
    pos = db.scalar(select(PosVenda).where(PosVenda.venda_id == venda.id))
    ligado = b3.configurado()
    ativa = venda.status == StatusVenda.ativa
    situacao = pos.gravame_situacao if pos else SituacaoGravame.sem_gravame
    apontamento = pos.gravame_b3_apontamento if pos else None
    registrado_em = pos.gravame_registrado_em if pos else None
    quitado = linha.carne_quitado(db, venda.id)
    sugestoes = gravame_b3.sugestoes(db, venda)
    escolhas = escolhas or sugestoes
    previa = None
    if apontamento is None and situacao == SituacaoGravame.sem_gravame:
        p = gravame_b3.montar(db, venda, escolhas)
        previa = schemas.GravameB3Previa(
            grupos=[
                schemas.GravameB3Grupo(
                    titulo=titulo,
                    itens=[schemas.GravameB3Item(rotulo=r, valor=v) for r, v in itens],
                )
                for titulo, itens in p.grupos
            ],
            faltando=p.faltando,
            avisos=p.avisos,
            pronta=p.dados is not None,
        )
    no_prazo = (
        registrado_em is None or (hoje() - registrado_em).days <= gravame_b3.PRAZO_CANCELAMENTO_DIAS
    )
    return schemas.GravameB3Out(
        venda_id=venda.id,
        venda_cancelada=not ativa,
        configurado=ligado,
        homologacao=ligado and b3.homologacao(),
        falta_configurar=b3.faltando(),
        apontamento=apontamento,
        situacao=situacao,
        situacao_b3=pos.gravame_b3_situacao if pos else None,
        detalhe_b3=pos.gravame_b3_detalhe if pos else None,
        consultado_em=pos.gravame_b3_consultado_em if pos else None,
        registrado_em=registrado_em,
        carne_quitado=quitado,
        pode_registrar=ligado and ativa and previa is not None and previa.pronta,
        pode_baixar=ligado
        and apontamento is not None
        and situacao in ATIVOS
        and (quitado or not ativa),
        pode_cancelar=ligado and apontamento is not None and situacao in ATIVOS and no_prazo,
        sugestoes=schemas.GravameB3Escolhas(
            numero_contrato=sugestoes.numero_contrato,
            municipio_tom=sugestoes.municipio_tom,
            uf_placa=sugestoes.uf_placa,
            veiculo_novo=sugestoes.veiculo_novo,
            remarcado=sugestoes.remarcado,
        ),
        previa=previa,
        operacoes=[
            schemas.GravameB3Operacao(
                id=o.id,
                tipo=o.tipo,
                sucesso=o.sucesso,
                codigo=o.codigo,
                mensagem=o.mensagem,
                apontamento=o.apontamento,
                homologacao=o.homologacao,
                por=o.usuario.nome if o.usuario else None,
                criado_em=o.criado_em,
            )
            for o in gravame_b3.operacoes(db, venda.id)
        ],
        mensagem=mensagem,
    )


def _acao_b3(fazer) -> None:
    try:
        fazer()
    except gravame_b3.ErroGravame as erro:
        raise HTTPException(erro.status, erro.mensagem) from erro
    except b3.ErroB3 as erro:
        raise HTTPException(503 if erro.repetir else 422, erro.mensagem) from erro


@router.get("/linha/vendas/{venda_id}/gravame/b3", response_model=schemas.GravameB3Out)
def gravame_b3_ver(
    venda_id: int,
    _: Usuario = Depends(exigir(P.linha_pos_venda)),
    db: Session = Depends(obter_db),
):
    """Situação do gravame na B3, prévia do registro (com o que falta) e as operações."""
    return _b3_out(db, _venda_b3(db, venda_id))


@router.post("/linha/vendas/{venda_id}/gravame/b3/previa", response_model=schemas.GravameB3Out)
def gravame_b3_previa(
    venda_id: int,
    dados: schemas.GravameB3Escolhas,
    _: Usuario = Depends(exigir(P.linha_pos_venda)),
    db: Session = Depends(obter_db),
):
    """A prévia com o que a pessoa preencheu na tela (nada vai para a B3)."""
    venda = _venda_b3(db, venda_id)
    return _b3_out(db, venda, _escolhas(db, venda, dados))


@router.post("/linha/vendas/{venda_id}/gravame/b3/registrar", response_model=schemas.GravameB3Out)
def gravame_b3_registrar(
    venda_id: int,
    dados: schemas.GravameB3Escolhas,
    usuario: Usuario = Depends(exigir(P.linha_pos_venda)),
    db: Session = Depends(obter_db),
):
    venda = _venda_b3(db, venda_id)
    escolhas = _escolhas(db, venda, dados)
    _acao_b3(lambda: gravame_b3.registrar(db, venda, escolhas, usuario))
    return _b3_out(db, venda, mensagem="Gravame registrado na B3.")


@router.post("/linha/vendas/{venda_id}/gravame/b3/baixar", response_model=schemas.GravameB3Out)
def gravame_b3_baixar(
    venda_id: int,
    usuario: Usuario = Depends(exigir(P.linha_pos_venda)),
    db: Session = Depends(obter_db),
):
    venda = _venda_b3(db, venda_id)
    _acao_b3(lambda: gravame_b3.baixar(db, venda, usuario))
    return _b3_out(db, venda, mensagem="Baixa do gravame feita na B3.")


@router.post("/linha/vendas/{venda_id}/gravame/b3/cancelar", response_model=schemas.GravameB3Out)
def gravame_b3_cancelar(
    venda_id: int,
    usuario: Usuario = Depends(exigir(P.linha_pos_venda)),
    db: Session = Depends(obter_db),
):
    venda = _venda_b3(db, venda_id)
    _acao_b3(lambda: gravame_b3.cancelar(db, venda, usuario))
    return _b3_out(db, venda, mensagem="Gravame cancelado na B3.")


@router.post("/linha/vendas/{venda_id}/gravame/b3/consultar", response_model=schemas.GravameB3Out)
def gravame_b3_consultar(
    venda_id: int,
    usuario: Usuario = Depends(exigir(P.linha_pos_venda)),
    db: Session = Depends(obter_db),
):
    venda = _venda_b3(db, venda_id)
    frase: list[str] = []
    _acao_b3(lambda: frase.append(gravame_b3.consultar(db, venda, usuario)))
    return _b3_out(db, venda, mensagem=frase[0] if frase else None)


@router.get("/linha/vendas/{venda_id}/notificacao", response_model=schemas.NotificacaoOut)
def notificacao(
    venda_id: int,
    modelo_id: int | None = Query(None, description="outro modelo da notificação"),
    provisorio: bool = Query(False, description="usar o provisório do sistema"),
    usuario: Usuario = Depends(exigir(P.linha_pos_venda)),
    db: Session = Depends(obter_db),
):
    """Notificação extrajudicial da transferência não feita: modelo + valores da venda. A
    página de impressão completa com os dados da loja (LOJA_*) e marca o que faltar. Sem
    `modelo_id`, sai com o texto da última via emitida ou, sem ela, com o padrão da
    biblioteca (ou o provisório do sistema)."""
    venda = _venda_ativa(db, venda_id)
    dia = hoje()
    escolhido, registro = biblioteca.escolher_da_venda(
        db, usuario, venda.id, "notificacao", modelo_id, provisorio
    )
    pos = db.scalar(select(PosVenda).where(PosVenda.venda_id == venda.id))
    prazo = linha.prazo_transferencia(venda)
    return schemas.NotificacaoOut(
        venda_id=venda.id,
        veiculo_id=venda.veiculo_id,
        modelo=escolhido.texto,
        provisorio=escolhido.provisorio,
        modelo_id=escolhido.modelo_id,
        modelo_nome=escolhido.nome,
        opcoes=opcoes_out(db, "notificacao", usuario, registro.modelo_id if registro else None),
        **campos_da_emissao(db, "notificacao", escolhido, registro),
        valores=linha.valores_notificacao(venda, dia),
        variaveis=linha.VARIAVEIS_NOTIFICACAO,
        prazo=prazo,
        vencido=dia > prazo,
        transferido_em=pos.transferido_em if pos else None,
    )


@router.post("/linha/vendas/{venda_id}/notificacao/emissao", status_code=204)
def registrar_emissao_notificacao(
    venda_id: int,
    modelo_id: int | None = Query(None, description="o modelo escolhido na tela"),
    provisorio: bool = Query(False, description="o provisório do sistema"),
    usuario: Usuario = Depends(exigir(P.linha_pos_venda)),
    db: Session = Depends(obter_db),
):
    """Imprimiu ou baixou o Word: guarda com que modelo a notificação saiu (2ª via igual)."""
    venda = _venda_ativa(db, venda_id)
    escolhido, _ = biblioteca.escolher_da_venda(
        db, usuario, venda.id, "notificacao", modelo_id, provisorio
    )
    biblioteca.registrar_emissao(db, usuario, venda.id, "notificacao", escolhido)
    db.commit()


# ---------- quadro e pendências


def _veiculos(db: Session, tipo: TipoVeiculo | None, busca: str | None) -> list[Veiculo]:
    """Tudo o que não está concluído, mais os concluídos recentes ou com pendência."""
    filtros = [Veiculo.importado.is_(False)]  # vendas importadas do Asaas: fora do quadro
    if tipo:
        filtros.append(Veiculo.tipo == tipo)
    if busca and busca.strip():
        for termo in busca.split()[:5]:
            padrao = f"%{termo}%"
            filtros.append(
                or_(
                    Veiculo.marca.ilike(padrao),
                    Veiculo.modelo.ilike(padrao),
                    Veiculo.placa.ilike(padrao),
                )
            )
    abertos = db.scalars(
        select(Veiculo)
        .where(Veiculo.situacao != Situacao.concluido, *filtros)
        .options(*linha.CARGA_VEICULO)
    ).all()
    com_debito = select(DebitoVeiculo.veiculo_id).where(
        DebitoVeiculo.situacao == SituacaoDebito.aberto
    )
    com_gravame = (
        select(Venda.veiculo_id)
        .join(PosVenda, PosVenda.venda_id == Venda.id)
        .where(
            Venda.status == StatusVenda.ativa,
            PosVenda.gravame_situacao == SituacaoGravame.baixa_pendente,
        )
    )
    recentes = datetime.now(UTC) - timedelta(days=CONCLUIDOS_RECENTES_DIAS)
    concluidos = db.scalars(
        select(Veiculo)
        .where(
            Veiculo.situacao == Situacao.concluido,
            or_(
                Veiculo.situacao_desde >= recentes,
                Veiculo.id.in_(com_debito),
                Veiculo.id.in_(com_gravame),
            ),
            *filtros,
        )
        .options(*linha.CARGA_VEICULO)
        .order_by(Veiculo.situacao_desde.desc())
        .limit(CONCLUIDOS_MAXIMO)
    ).all()
    return [*abertos, *concluidos]


def _pos_das_vendas(db: Session, veiculos: list[Veiculo]) -> dict[int, PosVenda]:
    return linha.pos_vendas(db, [v.venda_ativa.id for v in veiculos if v.venda_ativa])


@router.get("/linha/quadro", response_model=schemas.QuadroOut)
def quadro(
    tipo: TipoVeiculo | None = None,
    busca: str | None = None,
    usuario: Usuario = Depends(exigir(P.quadro_ver)),
    db: Session = Depends(obter_db),
):
    dia = hoje()
    agora = datetime.now(UTC)
    veiculos = _veiculos(db, tipo, busca)
    pos = _pos_das_vendas(db, veiculos)
    colunas: dict[Situacao, list[schemas.CartaoQuadro]] = {s: [] for s in Situacao}
    for v in veiculos:
        venda = v.venda_ativa
        colunas[v.situacao].append(
            schemas.CartaoQuadro(
                id=v.id,
                tipo=v.tipo,
                descricao=v.descricao,
                marca=v.marca,
                modelo=v.modelo,
                ano_modelo=v.ano_modelo,
                placa=v.placa,
                cor=v.cor,
                foto_capa=fotos.url(v.fotos[0].miniatura) if v.fotos else None,
                ilustracao_url=fotos.url(v.ilustracao) if v.ilustracao else None,
                ilustracao_escolha=v.ilustracao_escolha,
                preco_venda=v.preco_venda,
                situacao=v.situacao,
                situacao_desde=v.situacao_desde,
                dias_na_etapa=max((agora - v.situacao_desde).days, 0),
                parado=linha.parado(v, agora),
                bloqueio_a_venda=_bloqueio_a_venda(v),
                vendido=venda is not None,
                pendencias=_pendencias(v, pos.get(venda.id) if venda else None, usuario, dia),
            )
        )
    concluidos_total = db.scalar(
        select(func.count(Veiculo.id)).where(Veiculo.situacao == Situacao.concluido)
    )
    return schemas.QuadroOut(
        hoje=dia,
        dias_parado_alerta=obter_config().dias_parado_alerta,
        colunas=[
            schemas.ColunaQuadro(
                situacao=s,
                total=concluidos_total if s == Situacao.concluido else len(cartoes),
                # Os parados há mais tempo primeiro.
                cartoes=sorted(cartoes, key=lambda c: (c.situacao_desde, c.id)),
            )
            for s, cartoes in colunas.items()
        ],
    )


# O painel mostra o que precisa de ação: débito com prazo em até 15 dias, transferência com
# prazo em até 10 dias (ou vencida), gravame para baixar e RENAVE.
TIPOS_DO_PAINEL = {
    "debito",
    "debito_a_venda",
    "transferencia",
    "gravame",
    "renave_entrada",
    "renave_saida",
}


@router.get("/linha/pendencias", response_model=schemas.PendenciasOut)
def pendencias(
    usuario: Usuario = Depends(exigir(P.quadro_ver)),
    db: Session = Depends(obter_db),
):
    dia = hoje()
    veiculos = _veiculos(db, None, None)
    pos = _pos_das_vendas(db, veiculos)
    itens = [
        p
        for v in veiculos
        for p in _pendencias(v, pos.get(v.venda_ativa.id) if v.venda_ativa else None, usuario, dia)
        if p.tipo in TIPOS_DO_PAINEL and p.gravidade != "cinza"
    ]
    ordem = {g: i for i, g in enumerate(linha.GRAVIDADES)}
    itens.sort(key=lambda p: (ordem[p.gravidade], p.prazo or date.max, p.veiculo_id))
    desde = datetime.now(UTC) - timedelta(days=AVISOS_RECENTES_DIAS)
    avisos = db.scalars(
        select(AvisoLinha)
        .where(AvisoLinha.criado_em >= desde, _avisos_visiveis(usuario))
        .order_by(AvisoLinha.id.desc())
        .limit(30)
    ).all()
    return schemas.PendenciasOut(
        hoje=dia,
        pendencias=itens,
        avisos=[schemas.AvisoLinhaOut.model_validate(a) for a in avisos],
    )


# ---------- configuração (só o dono): lembretes da transferência. O modelo da notificação
# extrajudicial fica na biblioteca de modelos (Configurações → Modelos de documentos).


def _config_out(db: Session) -> schemas.ConfigLinhaOut:
    linha.garantir_etapas_padrao(db)
    db.commit()
    contagem = dict(
        db.execute(
            select(AvisoLinha.chave, func.count())
            .where(AvisoLinha.tipo == "transferencia")
            .group_by(AvisoLinha.chave)
        ).all()
    )
    por_etapa: dict[int, int] = {}
    for chave, n in contagem.items():
        etapa_id = int(chave.rsplit(":", 1)[1])
        por_etapa[etapa_id] = por_etapa.get(etapa_id, 0) + n
    return schemas.ConfigLinhaOut(
        etapas=[
            schemas.EtapaTransferenciaOut(
                id=e.id,
                dias=e.dias,
                nome=e.nome,
                acao=e.acao,
                texto=e.texto,
                ativa=e.ativa,
                avisos=por_etapa.get(e.id, 0),
            )
            for e in db.scalars(select(EtapaTransferencia).order_by(EtapaTransferencia.dias))
        ],
        variaveis_transferencia=linha.VARIAVEIS_TRANSFERENCIA,
        canal=obter_canal().nome,
    )


@router.get("/linha/configuracao", response_model=schemas.ConfigLinhaOut)
def ver_configuracao(
    _: Usuario = Depends(exigir(P.configuracoes_editar)),
    db: Session = Depends(obter_db),
):
    return _config_out(db)


@router.patch("/linha/transferencia/etapas/{etapa_id}", response_model=schemas.ConfigLinhaOut)
def editar_etapa(
    etapa_id: int,
    dados: schemas.EtapaTransferenciaEditar,
    _: Usuario = Depends(exigir(P.configuracoes_editar)),
    db: Session = Depends(obter_db),
):
    etapa = db.get(EtapaTransferencia, etapa_id)
    if etapa is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Lembrete não encontrado.")
    campos = dados.model_dump(exclude_unset=True)
    for obrigatorio in ("dias", "nome", "texto", "ativa"):
        if obrigatorio in campos and campos[obrigatorio] is None:
            raise HTTPException(422, f"O campo {obrigatorio} é obrigatório.")
    if "texto" in campos:
        desconhecidas = linha.variaveis_desconhecidas(
            campos["texto"], linha.VARIAVEIS_TRANSFERENCIA
        )
        if desconhecidas:
            raise HTTPException(
                422,
                "Variável desconhecida no texto: "
                + ", ".join(f"{{{v}}}" for v in desconhecidas)
                + ".",
            )
    if "dias" in campos:
        outra = db.scalar(
            select(EtapaTransferencia).where(
                EtapaTransferencia.dias == campos["dias"], EtapaTransferencia.id != etapa.id
            )
        )
        if outra is not None:
            raise HTTPException(
                status.HTTP_409_CONFLICT, f"Já existe um lembrete no dia {campos['dias']}."
            )
        if etapa.acao == AcaoEtapa.alerta_interno and campos["dias"] < linha.PRAZO_TRANSFERENCIA:
            raise HTTPException(
                422,
                f"O alerta do prazo vencido fica no dia {linha.PRAZO_TRANSFERENCIA} ou depois.",
            )
    for campo, valor in campos.items():
        setattr(etapa, campo, valor)
    db.commit()
    return _config_out(db)
