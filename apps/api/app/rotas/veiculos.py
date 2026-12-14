from datetime import UTC, datetime

from fastapi import APIRouter, Depends, File, HTTPException, UploadFile, status
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session, object_session, selectinload

from app import audit, documentos, fotos, linha, procedencia, schemas, venda_pagamentos
from app.db import obter_db
from app.models import (
    SITUACOES_EM_ESTOQUE,
    SITUACOES_VENDIDO,
    AuditLog,
    CustoVeiculo,
    DebitoVeiculo,
    FotoVeiculo,
    Situacao,
    StatusVenda,
    TipoVeiculo,
    Usuario,
    Veiculo,
    Venda,
)
from app.permissoes import P, exigir, pode, ve_a_venda, ve_valores
from app.servicos import (
    aliquota_imposto,
    apagar_vendas_canceladas,
    calcular_imposto,
    motivo_para_manter_vendas,
    mudar_situacao,
    recalcular_venda_do_veiculo,
)
from app.tempo import hoje

router = APIRouter(prefix="/veiculos", tags=["estoque"])

_CARGA = (
    selectinload(Veiculo.custos),
    selectinload(Veiculo.fotos),
    selectinload(Veiculo.vendas).selectinload(Venda.cliente),
    selectinload(Veiculo.vendas).selectinload(Venda.vendedor),
    selectinload(Veiculo.vendas).selectinload(Venda.comissao),
    selectinload(Veiculo.laudos),
)


def _obter(db: Session, veiculo_id: int, *, travar: bool = False) -> Veiculo:
    consulta = select(Veiculo).where(Veiculo.id == veiculo_id).options(*_CARGA)
    if travar:
        consulta = consulta.with_for_update(of=Veiculo)
    veiculo = db.scalar(consulta)
    if veiculo is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Veículo não encontrado.")
    return veiculo


def _resumo(veiculo: Veiculo, com_custos: bool) -> dict:
    dias = (datetime.now(UTC) - veiculo.situacao_desde).days
    dados = {
        "id": veiculo.id,
        "tipo": veiculo.tipo,
        "marca": veiculo.marca,
        "modelo": veiculo.modelo,
        "descricao": veiculo.descricao,
        "ano_fabricacao": veiculo.ano_fabricacao,
        "ano_modelo": veiculo.ano_modelo,
        "cor": veiculo.cor,
        "km": veiculo.km,
        "placa": veiculo.placa,
        "preco_venda": veiculo.preco_venda,
        "situacao": veiculo.situacao,
        "situacao_desde": veiculo.situacao_desde,
        "dias_na_situacao": max(dias, 0),
        "foto_capa": fotos.url(veiculo.fotos[0].miniatura) if veiculo.fotos else None,
        "ilustracao_url": fotos.url(veiculo.ilustracao) if veiculo.ilustracao else None,
        "ilustracao_escolha": veiculo.ilustracao_escolha,
        "laudo_valido": procedencia.laudo_valido(veiculo) is not None,
        "mostrar_preco": veiculo.mostrar_preco,
        "falta_valor_compra": veiculo.valor_compra is None and not veiculo.importado,
        "importado": veiculo.importado,
    }
    if com_custos:
        dados["valor_compra"] = veiculo.valor_compra
        dados["total_custos"] = veiculo.total_custos
        custo = veiculo.custo_total
        dados["custo_total"] = custo
        if veiculo.preco_venda is not None and custo is not None:
            dados["lucro_previsto"] = veiculo.preco_venda - custo
    return dados


def _detalhe(veiculo: Veiculo, usuario: Usuario) -> schemas.VeiculoDetalhe:
    com_custos = pode(usuario, P.custos_ver)
    dados = _resumo(veiculo, com_custos)
    dados.update(
        chassi=veiculo.chassi,
        renavam=veiculo.renavam,
        data_compra=veiculo.data_compra,
        observacoes=veiculo.observacoes,
        # avaliação FIPE guardada (referência pública); o valor só para quem edita o estoque
        # (o vendedor vê, de valores, só o preço de vitrine)
        fipe_codigo=veiculo.fipe_codigo,
        fipe_valor=veiculo.fipe_valor if ve_valores(usuario) else None,
        fipe_referencia=veiculo.fipe_referencia,
        fipe_descricao=veiculo.fipe_descricao,
        fipe_chave=veiculo.fipe_chave,
        fotos=[
            schemas.FotoOut(id=f.id, url=fotos.url(f.arquivo), miniatura_url=fotos.url(f.miniatura))
            for f in veiculo.fotos
        ],
    )
    if com_custos:
        dados["custos"] = [schemas.CustoOut.model_validate(c) for c in veiculo.custos]
        if veiculo.preco_venda is not None and veiculo.valor_compra is not None:
            dados["imposto_previsto"] = calcular_imposto(
                veiculo.preco_venda,
                veiculo.valor_compra,
                aliquota_imposto(object_session(veiculo)),
            )
    # Venda nova: entrou no estoque na troca de uma venda
    dados["troca_da_venda"] = venda_pagamentos.veiculos_da_troca(
        object_session(veiculo), [veiculo.id]
    ).get(veiculo.id)
    if pode(usuario, P.usuarios_gerir) and veiculo.vendas:
        dados["vendas_canceladas"] = sum(v.status == StatusVenda.cancelada for v in veiculo.vendas)
        dados["exclusao_bloqueada"] = motivo_para_manter_vendas(veiculo)
    venda = veiculo.venda_ativa
    # Os dados da venda só para quem acompanha a venda (o vendedor não: só o preço de vitrine).
    if venda is not None and ve_a_venda(usuario, venda.vendedor_id):
        dados["venda"] = schemas.VendaDoVeiculo(
            id=venda.id,
            data_venda=venda.data_venda,
            valor=venda.valor,
            forma=venda.forma,
            cliente=schemas.PessoaRef.model_validate(venda.cliente),
            vendedor=schemas.PessoaRef.model_validate(venda.vendedor),
            lucro=venda.lucro if com_custos and not venda.importada else None,
            imposto=venda.imposto if com_custos and not venda.importada else None,
            lucro_liquido=(
                venda.lucro - venda.imposto if com_custos and not venda.importada else None
            ),
            importada=venda.importada,
        )
        if pode(usuario, P.comissoes_ver_todas) or venda.vendedor_id == usuario.id:
            c = venda.comissao  # (quem chega aqui sem ver todas acompanha as próprias)
            dados["venda"].comissao_visivel = True
            dados["venda"].comissao = (
                schemas.ComissaoResumo(
                    id=c.id,
                    valor=c.valor,
                    status=c.status,
                    regra=c.regra,
                    regra_valor=c.regra_valor,
                    paga_em=c.paga_em,
                )
                if c is not None
                else None
            )
    return schemas.VeiculoDetalhe(**dados)


def _conferir_duplicados(db: Session, placa: str | None, chassi: str | None, ignorar_id=None):
    for campo, valor, nome in ((Veiculo.placa, placa, "placa"), (Veiculo.chassi, chassi, "chassi")):
        if not valor:
            continue
        outro = db.scalar(select(Veiculo).where(campo == valor))
        if outro is not None and outro.id != ignorar_id:
            raise HTTPException(
                status.HTTP_409_CONFLICT,
                f"Já existe um veículo com esta {nome}: {outro.descricao}."
                if nome == "placa"
                else f"Já existe um veículo com este {nome}: {outro.descricao}.",
            )


def _conferir_situacao(
    veiculo: Veiculo,
    nova: Situacao,
) -> None:
    """Regras da linha do veículo que valem para mudança manual de situação.

    "À venda" não exige preço nem valor de compra (decisão da loja, 07/12/2026: o veículo aparece
    no site com "Quer saber mais?"); o valor de compra só é exigido para registrar a venda."""
    vendido = veiculo.venda_ativa is not None
    if vendido and nova not in SITUACOES_VENDIDO:
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            "Veículo vendido: para voltar ao estoque, cancele a venda.",
        )
    if not vendido and nova not in SITUACOES_EM_ESTOQUE:
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            "Esta situação só vale para veículo vendido. Registre a venda primeiro.",
        )
    if nova == Situacao.a_venda and veiculo.situacao != Situacao.a_venda:
        # Débito da compra em aberto (IPVA, licenciamento, multa) segura o veículo.
        motivo = linha.motivo_bloqueio_a_venda(object_session(veiculo), veiculo)
        if motivo:
            raise HTTPException(status.HTTP_409_CONFLICT, motivo)


@router.get("", response_model=list[schemas.VeiculoOut])
def listar(
    situacao: Situacao | None = None,
    tipo: TipoVeiculo | None = None,
    busca: str | None = None,
    grupo: str | None = None,  # "estoque" | "vendidos"
    usuario: Usuario = Depends(exigir(P.estoque_ver)),
    db: Session = Depends(obter_db),
):
    # Veículos de vendas importadas do Asaas não são estoque: aparecem pela venda/cobrança.
    consulta = select(Veiculo).options(*_CARGA).where(Veiculo.importado.is_(False))
    if situacao:
        consulta = consulta.where(Veiculo.situacao == situacao)
    if grupo == "estoque":
        consulta = consulta.where(Veiculo.situacao.in_(SITUACOES_EM_ESTOQUE))
    elif grupo == "vendidos":
        consulta = consulta.where(Veiculo.situacao.in_(SITUACOES_VENDIDO))
    if tipo:
        consulta = consulta.where(Veiculo.tipo == tipo)
    if busca and busca.strip():
        for termo in busca.split()[:5]:
            padrao = f"%{termo}%"
            consulta = consulta.where(
                or_(
                    Veiculo.marca.ilike(padrao),
                    Veiculo.modelo.ilike(padrao),
                    Veiculo.placa.ilike(padrao),
                    Veiculo.chassi.ilike(padrao),
                    Veiculo.cor.ilike(padrao),
                )
            )
    consulta = consulta.order_by(Veiculo.situacao_desde.desc(), Veiculo.id.desc())
    com_custos = pode(usuario, P.custos_ver)
    return [_resumo(v, com_custos) for v in db.scalars(consulta)]


def _conferir_ilustracao(tipo: TipoVeiculo, escolha: str) -> None:
    """A silhueta escolhida tem de ser do tipo do veículo (moto não sai com desenho de carro)."""
    if escolha in ("automatica", "nenhuma"):
        return
    if not escolha.startswith(f"{tipo.value}-"):
        raise HTTPException(422, "Essa ilustração não é do tipo do veículo. Escolha outra.")


def criar_veiculo(
    db: Session, dados: schemas.VeiculoCriar, usuario: Usuario, *, commit: bool = True
) -> Veiculo:
    """Cadastra o veículo. É o único caminho de criação: formulário, assistente e troca na venda
    passam por aqui, com as mesmas regras (placa e chassi sem repetição, situação, laudos de
    procedência). `commit=False`: fica na transação de quem chamou (a troca, na venda)."""
    db.info["usuario"] = usuario  # quem aparece no audit log
    _conferir_duplicados(db, dados.placa, dados.chassi)
    _conferir_ilustracao(dados.tipo, dados.ilustracao_escolha)
    veiculo = Veiculo(**dados.model_dump(exclude={"situacao"}), situacao=Situacao.compra)
    _conferir_situacao(veiculo, dados.situacao)
    veiculo.situacao = dados.situacao
    db.add(veiculo)
    db.flush()
    procedencia.ligar_laudos_ao_veiculo(db, veiculo)
    if not commit:
        return veiculo
    db.commit()
    return _obter(db, veiculo.id)


@router.post("", response_model=schemas.VeiculoDetalhe, status_code=status.HTTP_201_CREATED)
def criar(
    dados: schemas.VeiculoCriar,
    usuario: Usuario = Depends(exigir(P.estoque_editar)),
    db: Session = Depends(obter_db),
):
    return _detalhe(criar_veiculo(db, dados, usuario), usuario)


@router.get("/{veiculo_id}", response_model=schemas.VeiculoDetalhe)
def detalhar(
    veiculo_id: int,
    usuario: Usuario = Depends(exigir(P.estoque_ver)),
    db: Session = Depends(obter_db),
):
    veiculo = _obter(db, veiculo_id)
    if veiculo.importado and not pode(usuario, P.asaas_importadas):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Veículo não encontrado.")
    detalhe = _detalhe(veiculo, usuario)
    audit.registrar_consulta(
        db,
        usuario,
        "abriu",
        f"Abriu a ficha do veículo {veiculo.descricao}",
        entidade_id=veiculo.id,
    )
    return detalhe


def conferir_atualizacao(db: Session, veiculo: Veiculo, campos: dict) -> None:
    """As regras da edição, sem mudar nada: o assistente usa para avisar antes de pedir a
    confirmação; `atualizar_veiculo` usa antes de gravar."""
    for obrigatorio in ("tipo", "marca", "modelo", "mostrar_preco"):
        if obrigatorio in campos and campos[obrigatorio] is None:
            raise HTTPException(422, f"O campo {obrigatorio} é obrigatório.")
    # O valor de compra pode ficar a informar, mas o que já foi informado não se apaga.
    if "valor_compra" in campos and campos["valor_compra"] is None:
        if veiculo.valor_compra is not None:
            raise HTTPException(422, "O valor de compra não pode ser apagado, só corrigido.")
        del campos["valor_compra"]
    _conferir_duplicados(db, campos.get("placa"), campos.get("chassi"), ignorar_id=veiculo.id)
    nova_situacao = campos.get("situacao")
    if nova_situacao is not None and nova_situacao != veiculo.situacao:
        if nova_situacao == Situacao.vendido:
            raise HTTPException(
                status.HTTP_409_CONFLICT, "Para marcar como vendido, registre a venda."
            )
        _conferir_situacao(veiculo, nova_situacao)


def atualizar_veiculo(
    db: Session, veiculo: Veiculo, dados: schemas.VeiculoAtualizar, usuario: Usuario
) -> Veiculo:
    """Altera o veículo. É o único caminho de edição: formulário (PATCH) e assistente passam
    por aqui, com as mesmas regras e o mesmo audit log. `veiculo` vem travado (`_obter`)."""
    db.info["usuario"] = usuario  # quem aparece no audit log
    campos = dados.model_dump(exclude_unset=True)
    if campos.get("ilustracao_escolha", "") is None:
        campos.pop("ilustracao_escolha")  # nulo = não mexe
    tipo = campos.get("tipo") or veiculo.tipo
    escolha = campos.get("ilustracao_escolha", veiculo.ilustracao_escolha)
    if "tipo" in campos and "ilustracao_escolha" not in campos and tipo != veiculo.tipo:
        # trocou o tipo: a silhueta escolhida do outro tipo volta para a automática
        if escolha not in ("automatica", "nenhuma"):
            campos["ilustracao_escolha"] = escolha = "automatica"
    _conferir_ilustracao(tipo, escolha)
    conferir_atualizacao(db, veiculo, campos)
    nova_situacao = campos.pop("situacao", None)
    for campo, valor in campos.items():
        setattr(veiculo, campo, valor)
    if nova_situacao is not None and nova_situacao != veiculo.situacao:
        mudar_situacao(veiculo, nova_situacao)
    if "valor_compra" in campos:
        recalcular_venda_do_veiculo(veiculo)
    if "placa" in campos:
        procedencia.ligar_laudos_ao_veiculo(db, veiculo)
    db.commit()
    return _obter(db, veiculo.id)


@router.patch("/{veiculo_id}", response_model=schemas.VeiculoDetalhe)
def atualizar(
    veiculo_id: int,
    dados: schemas.VeiculoAtualizar,
    usuario: Usuario = Depends(exigir(P.estoque_editar)),
    db: Session = Depends(obter_db),
):
    veiculo = _obter(db, veiculo_id, travar=True)
    return _detalhe(atualizar_veiculo(db, veiculo, dados, usuario), usuario)


@router.delete("/{veiculo_id}", status_code=status.HTTP_204_NO_CONTENT)
def excluir(
    veiculo_id: int,
    com_vendas_canceladas: bool = False,
    _: Usuario = Depends(exigir(P.usuarios_gerir)),  # só o dono
    db: Session = Depends(obter_db),
):
    """Exclui o veículo. Cadastrado por engano e com venda já cancelada: só com
    `com_vendas_canceladas=true` (a tela avisa antes), e a venda cancelada sai junto, menos
    quando houve carnê no Asaas ou comissão paga."""
    veiculo = _obter(db, veiculo_id, travar=True)
    if veiculo.vendas:
        motivo = motivo_para_manter_vendas(veiculo)
        if motivo is not None:
            raise HTTPException(status.HTTP_409_CONFLICT, motivo)
        if not com_vendas_canceladas:
            raise HTTPException(
                status.HTTP_409_CONFLICT,
                "Este veículo teve venda cancelada. Confirme para excluir o veículo e a venda "
                "cancelada junto.",
            )
        apagar_vendas_canceladas(db, veiculo)
    arquivos = [c for f in veiculo.fotos for c in (f.arquivo, f.miniatura)]
    if veiculo.ilustracao:
        arquivos.append(veiculo.ilustracao)
    # documentos anexados (privados): saem pelo ORM (histórico) e o arquivo some do disco
    privados = documentos.excluir_do_veiculo(db, veiculo.id)
    db.delete(veiculo)
    db.commit()
    fotos.apagar_arquivos(*arquivos)
    for relativo in privados:
        documentos.apagar(relativo)


# ---------- Custos ----------


@router.post(
    "/{veiculo_id}/custos",
    response_model=schemas.VeiculoDetalhe,
    status_code=status.HTTP_201_CREATED,
)
def lancar_custo(
    veiculo_id: int,
    dados: schemas.CustoCriar,
    usuario: Usuario = Depends(exigir(P.estoque_editar)),
    db: Session = Depends(obter_db),
):
    veiculo = _obter(db, veiculo_id, travar=True)
    data = dados.data or hoje()
    if data > hoje():
        raise HTTPException(422, "A data não pode ser futura.")
    veiculo.custos.append(
        CustoVeiculo(
            tipo=dados.tipo,
            descricao=dados.descricao,
            valor=dados.valor,
            data=data,
            registrado_por_id=usuario.id,
        )
    )
    recalcular_venda_do_veiculo(veiculo)
    db.commit()
    return _detalhe(_obter(db, veiculo.id), usuario)


@router.delete("/{veiculo_id}/custos/{custo_id}", response_model=schemas.VeiculoDetalhe)
def remover_custo(
    veiculo_id: int,
    custo_id: int,
    usuario: Usuario = Depends(exigir(P.estoque_editar)),
    db: Session = Depends(obter_db),
):
    veiculo = _obter(db, veiculo_id, travar=True)
    custo = next((c for c in veiculo.custos if c.id == custo_id), None)
    if custo is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Custo não encontrado.")
    debito = db.scalar(select(DebitoVeiculo).where(DebitoVeiculo.custo_id == custo.id))
    if debito is not None:
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            f"Este custo é o pagamento do débito “{debito.descricao}”. Para tirar, reabra o "
            "débito na linha do veículo.",
        )
    veiculo.custos.remove(custo)
    recalcular_venda_do_veiculo(veiculo)
    db.commit()
    return _detalhe(_obter(db, veiculo.id), usuario)


# ---------- Fotos ----------


@router.post(
    "/{veiculo_id}/fotos",
    response_model=schemas.VeiculoDetalhe,
    status_code=status.HTTP_201_CREATED,
)
def enviar_foto(
    veiculo_id: int,
    arquivo: UploadFile = File(...),
    usuario: Usuario = Depends(exigir(P.estoque_editar)),
    db: Session = Depends(obter_db),
):
    veiculo = _obter(db, veiculo_id)
    if len(veiculo.fotos) >= 30:
        raise HTTPException(status.HTTP_409_CONFLICT, "Limite de 30 fotos por veículo.")
    caminho, miniatura = fotos.salvar_foto(veiculo.id, fotos.ler_com_limite(arquivo))
    proxima = db.scalar(
        select(func.coalesce(func.max(FotoVeiculo.ordem), -1) + 1).where(
            FotoVeiculo.veiculo_id == veiculo.id
        )
    )
    try:
        db.add(
            FotoVeiculo(veiculo_id=veiculo.id, arquivo=caminho, miniatura=miniatura, ordem=proxima)
        )
        db.commit()
    except Exception:
        fotos.apagar_arquivos(caminho, miniatura)
        raise
    db.expire_all()
    return _detalhe(_obter(db, veiculo.id), usuario)


@router.post("/{veiculo_id}/fotos/{foto_id}/capa", response_model=schemas.VeiculoDetalhe)
def definir_capa(
    veiculo_id: int,
    foto_id: int,
    usuario: Usuario = Depends(exigir(P.estoque_editar)),
    db: Session = Depends(obter_db),
):
    veiculo = _obter(db, veiculo_id, travar=True)
    if not any(f.id == foto_id for f in veiculo.fotos):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Foto não encontrada.")
    restantes = [f for f in veiculo.fotos if f.id != foto_id]
    for foto in veiculo.fotos:
        foto.ordem = 0 if foto.id == foto_id else restantes.index(foto) + 1
    db.commit()
    db.expire_all()
    return _detalhe(_obter(db, veiculo.id), usuario)


@router.delete("/{veiculo_id}/fotos/{foto_id}", response_model=schemas.VeiculoDetalhe)
def remover_foto(
    veiculo_id: int,
    foto_id: int,
    usuario: Usuario = Depends(exigir(P.estoque_editar)),
    db: Session = Depends(obter_db),
):
    veiculo = _obter(db, veiculo_id, travar=True)
    foto = next((f for f in veiculo.fotos if f.id == foto_id), None)
    if foto is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Foto não encontrada.")
    arquivos = (foto.arquivo, foto.miniatura)
    veiculo.fotos.remove(foto)
    db.commit()
    fotos.apagar_arquivos(*arquivos)
    return _detalhe(_obter(db, veiculo.id), usuario)


# ---------- Ilustração (desenho) ----------


@router.put("/{veiculo_id}/ilustracao", response_model=schemas.VeiculoDetalhe)
def enviar_ilustracao(
    veiculo_id: int,
    arquivo: UploadFile = File(...),
    usuario: Usuario = Depends(exigir(P.estoque_editar)),
    db: Session = Depends(obter_db),
):
    """Põe ou troca o desenho do veículo (fundo transparente). Vai para o audit log pelo ORM."""
    veiculo = _obter(db, veiculo_id, travar=True)
    db.info["usuario"] = usuario
    novo = fotos.salvar_ilustracao(veiculo.id, fotos.ler_com_limite(arquivo))
    antigo = veiculo.ilustracao
    try:
        veiculo.ilustracao = novo
        db.commit()
    except Exception:
        fotos.apagar_arquivos(novo)
        raise
    if antigo:
        fotos.apagar_arquivos(antigo)
    db.expire_all()
    return _detalhe(_obter(db, veiculo.id), usuario)


@router.delete("/{veiculo_id}/ilustracao", response_model=schemas.VeiculoDetalhe)
def remover_ilustracao(
    veiculo_id: int,
    usuario: Usuario = Depends(exigir(P.estoque_editar)),
    db: Session = Depends(obter_db),
):
    veiculo = _obter(db, veiculo_id, travar=True)
    if not veiculo.ilustracao:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Este veículo não tem ilustração.")
    db.info["usuario"] = usuario
    antigo = veiculo.ilustracao
    veiculo.ilustracao = None
    db.commit()
    fotos.apagar_arquivos(antigo)
    db.expire_all()
    return _detalhe(_obter(db, veiculo.id), usuario)


# ---------- Histórico do veículo ----------


@router.get("/{veiculo_id}/historico", response_model=list[schemas.EventoOut])
def historico(
    veiculo_id: int,
    _: Usuario = Depends(exigir(P.historico_veiculo_ver)),
    db: Session = Depends(obter_db),
):
    return db.scalars(
        select(AuditLog)
        .where(AuditLog.veiculo_id == veiculo_id)
        .order_by(AuditLog.id.desc())
        .limit(200)
    ).all()
