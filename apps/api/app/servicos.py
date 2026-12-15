"""Regras de negócio de vendas, lucro e comissão."""

from datetime import UTC, date, datetime, timedelta
from decimal import ROUND_HALF_UP, Decimal

from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app import cobranca, linha, schemas, venda_pagamentos
from app.models import (
    Cliente,
    Comissao,
    Configuracao,
    DevolucaoVenda,
    RegraComissao,
    Situacao,
    SituacaoParcela,
    StatusComissao,
    StatusVenda,
    TipoPagamento,
    Usuario,
    Veiculo,
    Venda,
)
from app.permissoes import P, pode
from app.tempo import agora, hoje

CENTAVO = Decimal("0.01")


def erro(codigo: int, mensagem: str) -> HTTPException:
    return HTTPException(codigo, mensagem)


def calcular_lucro(valor_venda: Decimal, valor_compra: Decimal, total_custos: Decimal) -> Decimal:
    """Lucro = venda − compra − custos (contrato, cláusula 1)."""
    return valor_venda - valor_compra - total_custos


def calcular_imposto(valor_venda: Decimal, valor_compra: Decimal, aliquota: Decimal) -> Decimal:
    """Imposto estimado = alíquota × margem (venda − compra). Margem negativa não gera imposto."""
    margem = max(valor_venda - valor_compra, Decimal(0))
    return (margem * aliquota / 100).quantize(CENTAVO, rounding=ROUND_HALF_UP)


def aliquota_imposto(db: Session) -> Decimal:
    """Alíquota configurada pelo dono (0 enquanto ninguém configurou)."""
    configuracao = db.get(Configuracao, 1)
    return configuracao.imposto_margem_aliquota if configuracao else Decimal("0.00")


def calcular_comissao(
    regra: RegraComissao, regra_valor: Decimal, valor_venda: Decimal, lucro: Decimal
) -> Decimal:
    if regra == RegraComissao.valor_fixo:
        bruto = regra_valor
    elif regra == RegraComissao.percentual_venda:
        bruto = valor_venda * regra_valor / 100
    else:  # percentual do lucro: venda no prejuízo não gera comissão negativa
        bruto = max(lucro, Decimal(0)) * regra_valor / 100
    return bruto.quantize(CENTAVO, rounding=ROUND_HALF_UP)


def regra_da_venda(
    dados: schemas.VendaCriar, vendedor: Usuario
) -> tuple[RegraComissao, Decimal] | None:
    """A comissão da venda: a informada na venda (quem define comissão) ou a regra do vendedor.
    Campo `comissao` enviado nulo = venda sem comissão."""
    if "comissao" in dados.model_fields_set:
        return (dados.comissao.regra, dados.comissao.valor) if dados.comissao else None
    if vendedor.comissao_regra is not None and vendedor.comissao_valor is not None:
        return vendedor.comissao_regra, vendedor.comissao_valor
    return None


def definir_vendedor_e_comissao(db: Session, venda: Venda, dados: schemas.VendedorDaVenda) -> None:
    """Corrige quem vendeu e/ou a comissão de uma venda registrada (dono e gerente).

    A comissão é um retrato gravado na venda: mudar aqui não mexe na regra do vendedor.
    Comissão já paga não muda (desfaz o pagamento em Comissões antes)."""
    if venda.status != StatusVenda.ativa:
        raise erro(status.HTTP_409_CONFLICT, "Venda cancelada: o vendedor e a comissão não mudam.")
    comissao = venda.comissao
    if comissao is not None and comissao.status == StatusComissao.paga:
        raise erro(
            status.HTTP_409_CONFLICT,
            "A comissão desta venda já foi paga. Para mudar, desfaça o pagamento em Comissões.",
        )
    if dados.vendedor_id != venda.vendedor_id:
        vendedor = db.get(Usuario, dados.vendedor_id)
        if vendedor is None or not vendedor.ativo:
            raise erro(422, "Vendedor inválido ou desativado.")
        venda.vendedor = vendedor
    if dados.comissao is None:
        if comissao is not None:
            db.delete(comissao)
            db.flush()
            db.expire(venda, ["comissao"])
        return
    valor = calcular_comissao(dados.comissao.regra, dados.comissao.valor, venda.valor, venda.lucro)
    if comissao is None or comissao.status == StatusComissao.cancelada:
        if comissao is not None:
            db.delete(comissao)
            db.flush()
            db.expire(venda, ["comissao"])
        venda.comissao = Comissao(
            vendedor_id=dados.vendedor_id,
            regra=dados.comissao.regra,
            regra_valor=dados.comissao.valor,
            valor=valor,
            status=StatusComissao.pendente,
        )
        return
    comissao.vendedor_id = dados.vendedor_id
    comissao.regra = dados.comissao.regra
    comissao.regra_valor = dados.comissao.valor
    comissao.valor = valor


def mudar_situacao(veiculo: Veiculo, nova: Situacao) -> None:
    if veiculo.situacao != nova:
        veiculo.situacao = nova
        veiculo.situacao_desde = datetime.now(UTC)


def _completar_cliente(db: Session, cliente: Cliente, dados: schemas.ClienteAtualizar) -> None:
    """Venda nova: completa o cadastro de um cliente que já existe com o que faltava (CPF,
    telefone, e-mail, endereço). Não troca o que já está preenchido: isso é na edição do
    cliente, por quem pode."""
    campos = dados.model_dump(exclude_none=True)
    cpf = campos.get("cpf_cnpj")
    if cpf and not cliente.cpf_cnpj:
        outro = db.scalar(select(Cliente).where(Cliente.cpf_cnpj == cpf, Cliente.id != cliente.id))
        if outro is not None:
            raise erro(status.HTTP_409_CONFLICT, f"Este CPF/CNPJ já está cadastrado: {outro.nome}.")
    for campo, valor in campos.items():
        if campo != "nome" and getattr(cliente, campo) in (None, ""):
            setattr(cliente, campo, valor)


def _obter_ou_criar_cliente(db: Session, dados: schemas.VendaCriar) -> Cliente:
    if dados.cliente_id is not None:
        cliente = db.get(Cliente, dados.cliente_id)
        if cliente is None:
            raise erro(status.HTTP_404_NOT_FOUND, "Cliente não encontrado.")
        if dados.cliente_completar is not None:
            _completar_cliente(db, cliente, dados.cliente_completar)
        return cliente
    novo = dados.cliente_novo
    assert novo is not None
    if novo.cpf_cnpj:
        existente = db.scalar(select(Cliente).where(Cliente.cpf_cnpj == novo.cpf_cnpj))
        if existente:
            # Mesmo CPF: reaproveita o cadastro e completa o que faltava (telefone, endereço).
            for campo, valor in novo.model_dump(exclude_none=True).items():
                if campo != "nome" and getattr(existente, campo) in (None, ""):
                    setattr(existente, campo, valor)
            return existente
    cliente = Cliente(**novo.model_dump())
    db.add(cliente)
    return cliente


def _conferir_venda(
    db: Session, dados: schemas.VendaCriar, usuario: Usuario, *, travar: bool
) -> tuple[Veiculo, Usuario, date, venda_pagamentos.Plano]:
    """As regras da baixa, sem gravar nada (a prévia do resumo usa as mesmas)."""
    consulta = select(Veiculo).where(Veiculo.id == dados.veiculo_id)
    # Trava a linha do veículo: duas baixas simultâneas não vendem a mesma moto duas vezes.
    veiculo = db.scalar(consulta.with_for_update() if travar else consulta)
    if veiculo is None:
        raise erro(status.HTTP_404_NOT_FOUND, "Veículo não encontrado.")
    if veiculo.situacao != Situacao.a_venda:
        raise erro(
            status.HTTP_409_CONFLICT,
            "Este veículo não está à venda. Mude a situação para “à venda” antes de dar baixa."
            if veiculo.venda_ativa is None
            else "Este veículo já foi vendido.",
        )
    if veiculo.valor_compra is None:  # "à venda" já exige; aqui é a última barreira do lucro
        raise erro(422, "Informe o valor de compra do veículo antes de registrar a venda.")

    vendedor_id = dados.vendedor_id or usuario.id
    if not pode(usuario, P.vendas_ver_todas) and vendedor_id != usuario.id:
        raise erro(status.HTTP_403_FORBIDDEN, "Você só pode registrar vendas em seu nome.")
    vendedor = db.get(Usuario, vendedor_id)
    if vendedor is None or not vendedor.ativo:
        raise erro(422, "Vendedor inválido ou desativado.")
    if "comissao" in dados.model_fields_set and not pode(usuario, P.comissoes_definir):
        raise erro(status.HTTP_403_FORBIDDEN, "Só o dono e o gerente definem a comissão da venda.")

    data_venda = dados.data_venda or hoje()
    if data_venda > hoje():
        raise erro(422, "A data da venda não pode ser futura.")

    # Partes do pagamento: somam o valor, regras por tipo (venda_pagamentos.py).
    plano = venda_pagamentos.conferir(db, dados, usuario, veiculo, data_venda)
    return veiculo, vendedor, data_venda, plano


_SEM_CPF_NO_PARCELADO = (
    "Parcelado na loja: informe o CPF/CNPJ do comprador (o carnê no Asaas precisa dele)."
)


def registrar_venda(db: Session, dados: schemas.VendaCriar, usuario: Usuario) -> Venda:
    veiculo, vendedor, data_venda, plano = _conferir_venda(db, dados, usuario, travar=True)
    cliente = _obter_ou_criar_cliente(db, dados)
    if plano.parcelado is not None and not cliente.cpf_cnpj:
        raise erro(422, _SEM_CPF_NO_PARCELADO)
    total_custos = veiculo.total_custos
    lucro = calcular_lucro(dados.valor, veiculo.valor_compra, total_custos)
    aliquota = aliquota_imposto(db)
    venda = Venda(
        veiculo=veiculo,
        cliente=cliente,
        vendedor=vendedor,
        registrada_por_id=usuario.id,
        data_venda=data_venda,
        valor=dados.valor,
        forma=plano.forma,
        preco_anunciado=veiculo.preco_venda,
        valor_compra=veiculo.valor_compra,
        total_custos=total_custos,
        lucro=lucro,
        imposto_aliquota=aliquota,
        imposto=calcular_imposto(dados.valor, veiculo.valor_compra, aliquota),
        observacoes=dados.observacoes,
        status=StatusVenda.ativa,
        # Termo de responsabilidade: venda registrada no dia = entregue agora (editável na
        # venda); com data passada, a hora da entrega fica para alguém informar.
        entregue_em=datetime.now(UTC) if data_venda == hoje() else None,
        km_entrega=veiculo.km,
    )
    db.add(venda)
    venda_pagamentos.gravar(db, venda, plano, usuario)
    regra = regra_da_venda(dados, vendedor)
    if regra is not None:
        venda.comissao = Comissao(
            vendedor_id=vendedor.id,
            regra=regra[0],
            regra_valor=regra[1],
            valor=calcular_comissao(regra[0], regra[1], dados.valor, lucro),
            status=StatusComissao.pendente,
        )
    mudar_situacao(veiculo, Situacao.vendido)
    # Parcelado na loja: carnê e parcelas gravados junto com a venda. O carnê no Asaas é
    # criado depois do commit (`cobranca.criar_carne`), para a venda nunca ficar pela metade.
    cobranca.preparar_cobranca(db, venda)
    return venda


def previa_venda(db: Session, dados: schemas.VendaCriar, usuario: Usuario) -> schemas.VendaPrevia:
    """O resumo antes de confirmar: as mesmas regras da baixa (sem gravar), a parcela
    calculada, lucro/imposto/comissão (filtrados pelo perfil) e o que vai acontecer."""

    veiculo, vendedor, data_venda, plano = _conferir_venda(db, dados, usuario, travar=False)
    existente: Cliente | None = None  # cliente novo com o CPF de um cadastro que já existe
    if dados.cliente_id is not None:
        cliente = db.get(Cliente, dados.cliente_id)
        if cliente is None:
            raise erro(status.HTTP_404_NOT_FOUND, "Cliente não encontrado.")
        completar = dados.cliente_completar
        cpf = cliente.cpf_cnpj or (completar.cpf_cnpj if completar else None)
        if completar is not None and completar.cpf_cnpj and not cliente.cpf_cnpj:
            outro = db.scalar(
                select(Cliente).where(
                    Cliente.cpf_cnpj == completar.cpf_cnpj, Cliente.id != cliente.id
                )
            )
            if outro is not None:  # a gravação recusa; o resumo avisa antes
                raise erro(
                    status.HTTP_409_CONFLICT, f"Este CPF/CNPJ já está cadastrado: {outro.nome}."
                )
        tem_endereco = bool(
            cliente.endereco_completo or (completar and (completar.logradouro or completar.cep))
        )
        nome = cliente.nome
    else:
        assert dados.cliente_novo is not None
        novo = dados.cliente_novo
        cpf, nome = novo.cpf_cnpj, novo.nome
        tem_endereco = bool(novo.logradouro or novo.cep or novo.endereco)
        # Mesmo CPF de um cliente cadastrado: a gravação usa o cadastro dele (completa o que
        # faltava). O resumo mostra esse nome e avisa, para não sair contrato no nome errado.
        existente = (
            db.scalar(select(Cliente).where(Cliente.cpf_cnpj == novo.cpf_cnpj))
            if novo.cpf_cnpj
            else None
        )
        if existente is not None:
            nome = existente.nome
            tem_endereco = tem_endereco or bool(existente.endereco_completo)
    if plano.parcelado is not None and not cpf:
        raise erro(422, _SEM_CPF_NO_PARCELADO)

    lucro = calcular_lucro(dados.valor, veiculo.valor_compra, veiculo.total_custos)
    aliquota = aliquota_imposto(db)
    imposto = calcular_imposto(dados.valor, veiculo.valor_compra, aliquota)
    regra = regra_da_venda(dados, vendedor)
    comissao = calcular_comissao(regra[0], regra[1], dados.valor, lucro) if regra else None

    moeda = venda_pagamentos.moeda
    vai: list[str] = []
    for parte in plano.partes:
        if parte.tipo == TipoPagamento.troca and parte.troca is not None:
            vai.append(
                f"{parte.troca.marca} {parte.troca.modelo} entra no estoque, na etapa Compra, "
                f"com valor de compra de {moeda(parte.valor)} (a avaliação)."
            )
    if plano.parcelado is not None:
        p = plano.parcelado
        vai.append(
            f"Carnê de {p.numero_parcelas}× {moeda(p.valor_parcela)} criado no Asaas, 1º "
            f"vencimento em {p.primeiro_vencimento:%d/%m/%Y}."
        )
        vai.append("Gravame da loja a registrar na B3 (pela linha do veículo; baixa ao quitar).")
    if plano.financiamento is not None:
        f = plano.financiamento
        contrato = f", contrato {f.contrato}" if f.contrato else ""
        vai.append(
            f"Gravame do financiamento ({f.banco or 'banco a informar'}{contrato}) anotado na "
            "linha do veículo para acompanhar o registro."
        )
    prazo = data_venda + timedelta(days=linha.PRAZO_TRANSFERENCIA)
    vai.append(f"Transferência pelo comprador até {prazo:%d/%m/%Y} (30 dias), com lembretes.")
    vai.append(
        "Documentos para imprimir: contrato, recibo, termo de garantia e termo de "
        "responsabilidade (com a data e a hora da entrega)."
    )

    avisos: list[str] = []
    if data_venda != hoje():
        avisos.append(
            "Venda com data passada: a data e a hora da entrega (termo de responsabilidade) "
            "ficam em branco até alguém informar na venda."
        )
    if existente is not None:
        avisos.append(
            f"Este CPF/CNPJ já é do cliente {existente.nome}: a venda vai para o cadastro dele "
            "(o que faltava nele é completado)."
        )
    if not cpf:
        avisos.append("Comprador sem CPF/CNPJ: o contrato sai com o documento em branco.")
    if not tem_endereco:
        avisos.append("Comprador sem endereço: o contrato sai com o endereço em branco.")
    if veiculo.preco_venda is not None and dados.valor < veiculo.preco_venda:
        avisos.append(f"Valor abaixo do anunciado ({moeda(veiculo.preco_venda)}).")
    ve_custos = pode(usuario, P.custos_ver)
    if ve_custos and lucro < 0:
        avisos.append("Venda abaixo do que a loja investiu no veículo: lucro negativo.")

    ve_comissao = pode(usuario, P.comissoes_ver_todas) or (
        vendedor.id == usuario.id and pode(usuario, P.vendas_acompanhar)
    )
    return schemas.VendaPrevia(
        comprador=nome,
        veiculo=veiculo.descricao,
        vendedor=vendedor.nome,
        data_venda=data_venda,
        valor=dados.valor,
        preco_anunciado=veiculo.preco_venda,
        forma=plano.forma,
        pagamentos=[
            schemas.PagamentoPrevia(
                tipo=p.tipo,
                valor=p.valor,
                descricao=venda_pagamentos.descrever(
                    p, a_vista=venda_pagamentos.so_no_ato(plano.partes)
                ),
                numero_parcelas=p.numero_parcelas,
                valor_parcela=p.valor_parcela,
                total_parcelado=(p.valor_parcela * p.numero_parcelas)
                if p.valor_parcela and p.numero_parcelas
                else None,
                primeiro_vencimento=p.primeiro_vencimento,
                taxa_mes=plano.taxa_mes if p.tipo == TipoPagamento.parcelado_loja else None,
            )
            for p in plano.partes
        ],
        lucro=lucro if ve_custos else None,
        imposto=imposto if ve_custos else None,
        lucro_liquido=lucro - imposto if ve_custos else None,
        comissao=comissao if ve_comissao else None,
        acontece=vai,
        avisos=avisos,
    )


def cancelar_venda(
    db: Session,
    venda: Venda,
    motivo: str,
    usuario: Usuario,
    devolucao: schemas.DevolucaoEditar | None = None,
) -> list[str]:
    if venda.status != StatusVenda.ativa:
        raise erro(status.HTTP_409_CONFLICT, "Esta venda já está cancelada.")
    if devolucao is not None:  # a conta da devolução, antes de mexer em qualquer coisa
        conferir_valores_devolucao(venda, devolucao)
    cobranca.cancelar_cobranca(db, venda)
    # Veículo recebido na troca: sai do estoque se ninguém mexeu nele (senão, recusa).
    removidos = venda_pagamentos.desfazer_trocas(db, venda)
    venda.status = StatusVenda.cancelada
    venda.cancelada_em = datetime.now(UTC)
    venda.cancelada_por_id = usuario.id
    venda.motivo_cancelamento = motivo
    # Comissão a pagar some; a já paga fica como paga (o dinheiro saiu) e vira aviso até alguém
    # registrar o acerto em Comissões.
    if venda.comissao is not None and venda.comissao.status == StatusComissao.pendente:
        venda.comissao.status = StatusComissao.cancelada
    mudar_situacao(venda.veiculo, Situacao.a_venda)
    if devolucao is not None:
        gravar_devolucao(venda, devolucao)
    return removidos


def gravar_devolucao(venda: Venda, dados: schemas.DevolucaoEditar) -> DevolucaoVenda:
    """Dados da devolução da venda cancelada (termo de devolução): no ato do cancelamento ou
    depois. Substitui o que estava. Só registra o que a loja devolveu: nada vai ao Asaas."""
    if venda.status != StatusVenda.cancelada:
        raise erro(
            status.HTTP_409_CONFLICT,
            "Os dados da devolução são da venda cancelada. Cancele a venda antes.",
        )
    if dados.data_devolucao is not None and dados.data_devolucao < venda.data_venda:
        raise erro(422, "A data da devolução é anterior à data da venda.")
    conferir_valores_devolucao(venda, dados)
    dev = venda.devolucao
    if dev is None:
        dev = DevolucaoVenda()
        venda.devolucao = dev
    for campo, valor in dados.model_dump(exclude={"confirmar_diferenca"}).items():
        if isinstance(valor, Decimal):
            valor = valor.quantize(CENTAVO)
        setattr(dev, campo, valor)
    return dev


def conferir_valores_devolucao(venda: Venda, dados: schemas.DevolucaoEditar) -> None:
    """O termo de devolução dá quitação mútua: a conta tem de fechar com o que o comprador
    pagou (entradas e parcelas pagas). Retido maior que o pago é recusado; devolvido +
    retido diferente do pago só grava com a confirmação de quem preenche."""
    from app.documentos_venda import valor_pago

    moeda = venda_pagamentos.moeda

    pago = valor_pago(venda)
    retido = dados.valor_retido
    if retido is not None and retido > pago:
        raise erro(
            422,
            f"O valor retido ({moeda(retido)}) passa do que o comprador pagou à loja "
            f"({moeda(pago)}).",
        )
    if dados.valor_devolvido is None or dados.confirmar_diferenca:
        return
    total = dados.valor_devolvido + (retido or Decimal("0"))
    if total != pago:
        raise erro(
            422,
            f"A conta não fecha: o comprador pagou {moeda(pago)} à loja, e o devolvido mais o "
            f"retido dá {moeda(total)}. Confira os valores; se estiverem certos, confirme a "
            "diferença (e explique nas observações).",
        )


def editar_entrega(venda: Venda, dados: schemas.EntregaEditar) -> None:
    """Data/hora e km da entrega (termo de responsabilidade). Sem fuso, vale o da loja."""
    momento = dados.entregue_em
    if momento is not None:
        if momento.tzinfo is None:
            momento = momento.replace(tzinfo=agora().tzinfo)
        if momento > datetime.now(UTC) + timedelta(minutes=5):
            raise erro(422, "A entrega não pode ficar no futuro.")
        if momento.astimezone(agora().tzinfo).date() < venda.data_venda:
            raise erro(
                422,
                f"A entrega não pode ser antes da venda ({venda.data_venda:%d/%m/%Y}). Confira "
                "a data.",
            )
    venda.entregue_em = momento
    venda.km_entrega = dados.km_entrega


def recalcular_venda_do_veiculo(veiculo: Veiculo) -> None:
    """Custo lançado/removido ou valor de compra corrigido depois da venda: refaz o lucro.

    A comissão acompanha enquanto estiver pendente; depois de paga, fica como foi paga.
    O imposto é refeito com a alíquota guardada na venda, não com a de hoje.
    """
    venda = veiculo.venda_ativa
    if venda is None:
        return
    venda.valor_compra = veiculo.valor_compra
    venda.total_custos = veiculo.total_custos
    venda.lucro = calcular_lucro(venda.valor, venda.valor_compra, venda.total_custos)
    venda.imposto = calcular_imposto(venda.valor, venda.valor_compra, venda.imposto_aliquota)
    comissao = venda.comissao
    if comissao is not None and comissao.status == StatusComissao.pendente:
        comissao.valor = calcular_comissao(
            comissao.regra, comissao.regra_valor, venda.valor, venda.lucro
        )


def motivo_para_manter_vendas(veiculo: Veiculo) -> str | None:
    """Veículo cadastrado por engano que teve venda (cancelada): pode ser excluído junto com a
    venda, menos quando houve dinheiro ou cobrança de verdade fora do sistema. Nesses casos o
    histórico fica (o Asaas é a fonte da verdade e a conciliação depende dele)."""
    for venda in veiculo.vendas:
        if venda.status != StatusVenda.cancelada:
            return "Este veículo tem venda registrada e não pode ser excluído."
        cobranca = venda.cobranca
        if cobranca is not None:
            reais = not cobranca.ilustrativa and any(p.asaas_id for p in cobranca.parcelas)
            if reais or any(p.situacao != SituacaoParcela.cancelada for p in cobranca.parcelas):
                return (
                    f"A venda cancelada nº {venda.id} teve carnê no Asaas: o histórico da cobrança "
                    "fica guardado e o veículo não pode ser excluído. Para tirar do site, mude a "
                    "etapa para outra que não seja “à venda”."
                )
        if venda.comissao is not None and venda.comissao.status == StatusComissao.paga:
            return (
                f"A venda cancelada nº {venda.id} tem comissão paga: o veículo não pode ser "
                "excluído."
            )
    return None


def apagar_vendas_canceladas(db: Session, veiculo: Veiculo) -> None:
    """Apaga as vendas canceladas do veículo e o que pendura nelas (pelo ORM: cada exclusão fica
    no Histórico). Os eventos de cobrança ficam, sem a venda. O cliente continua no cadastro.
    Chame só depois de `motivo_para_manter_vendas` devolver None."""
    from app.models import AvisoLinha, DocumentoEmitido, EventoCobranca, PosVenda

    for venda in list(veiculo.vendas):
        for evento in db.scalars(select(EventoCobranca).where(EventoCobranca.venda_id == venda.id)):
            evento.venda_id = None
        for modelo in (AvisoLinha, PosVenda, DocumentoEmitido):
            for linha_ in db.scalars(select(modelo).where(modelo.venda_id == venda.id)):
                db.delete(linha_)
        if venda.cobranca is not None:
            db.delete(venda.cobranca)  # parcelas vão junto (cascade)
        if venda.comissao is not None:
            db.delete(venda.comissao)
        db.flush()
        db.delete(venda)  # partes do pagamento e devolução vão junto (cascade)
    db.flush()
