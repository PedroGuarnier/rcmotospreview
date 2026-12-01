"""Cria o primeiro usuário (dono) e, opcionalmente, dados ilustrativos.

    python -m app.seed            # cria o dono a partir de DONO_NOME / DONO_EMAIL / DONO_SENHA
    python -m app.seed --demo     # + veículos, vendas e usuários de exemplo (só para testar)

Os dados do --demo são ILUSTRATIVOS: não use em produção. Rode a API com DADOS_DEMO=true
para a interface avisar isso em todas as telas.
"""

import os
import sys
from datetime import UTC, datetime, timedelta
from decimal import Decimal

from sqlalchemy import select

from app import (
    acordos,
    audit,
    cobranca,
    interessados,
    linha,
    procedencia,
    regua,
    schemas,
    servicos,
    venda_pagamentos,
)
from app.cobranca import somar_meses
from app.config import obter_config
from app.db import SessionLocal
from app.models import (
    AnotacaoInteressado,
    Aporte,
    Cobranca,
    CustoVeiculo,
    DebitoVeiculo,
    EtapaVeiculo,
    FormaPagamento,
    Interessado,
    InteresseVeiculo,
    OrigemInteressado,
    Parcela,
    Perfil,
    PosVenda,
    RegraComissao,
    Situacao,
    SituacaoDebito,
    SituacaoGravame,
    SituacaoInteressado,
    SituacaoParcela,
    StatusCobranca,
    TipoCusto,
    TipoDebito,
    TipoVeiculo,
    Usuario,
    Veiculo,
    Venda,
)
from app.security import gerar_hash
from app.tempo import hoje

SENHA_DEMO = "rcmotos123"


def criar_dono(db) -> Usuario:
    dono = db.scalar(select(Usuario).where(Usuario.perfil == Perfil.dono))
    if dono is not None:
        print(f"Já existe um dono: {dono.email}")
        return dono
    email = os.environ.get("DONO_EMAIL", "").strip().lower()
    senha = os.environ.get("DONO_SENHA", "")
    nome = os.environ.get("DONO_NOME", "Dono")
    if not email or len(senha) < 8:
        sys.exit("Defina DONO_EMAIL e DONO_SENHA (mín. 8 caracteres) para criar o dono.")
    dono = Usuario(
        nome=nome,
        email=email,
        senha_hash=gerar_hash(senha),
        perfil=Perfil.dono,
        acesso_aportes=True,
    )
    db.add(dono)
    db.commit()
    print(f"Dono criado: {email}")
    return dono


def cpf_ilustrativo(numero: int) -> str:
    """CPF com dígitos verificadores válidos, para os clientes de exemplo do parcelado."""
    nums = [int(c) for c in f"{900000000 + numero:09d}"]
    for tamanho in (9, 10):
        resto = sum(n * p for n, p in zip(nums, range(tamanho + 1, 1, -1), strict=True)) % 11
        nums.append(0 if resto < 2 else 11 - resto)
    return "".join(map(str, nums))


def carnes_ilustrativos(db, dia) -> None:
    """Os carnês das vendas de exemplo nunca vão ao Asaas: ficam marcados como ilustrativos,
    com parcelas pagas, vencendo hoje e em atraso, e a régua roda nos dias anteriores."""
    db.flush()
    for carne in db.scalars(select(Cobranca)).all():
        carne.ilustrativa = True
        carne.status = StatusCobranca.criada
        primeira_paga = carne.parcelas[0].vencimento < dia - timedelta(days=20)
        for parcela in carne.parcelas:
            if parcela.vencimento >= dia:
                parcela.asaas_status = "PENDING"
            elif primeira_paga:
                parcela.situacao = SituacaoParcela.paga
                parcela.asaas_status = "RECEIVED"
                parcela.valor_pago = parcela.valor
                parcela.pago_em = parcela.vencimento - timedelta(days=1)
            else:
                parcela.situacao = SituacaoParcela.vencida
                parcela.asaas_status = "OVERDUE"
        cobranca.registrar(
            db,
            "carne_criado",
            "Carnê ilustrativo (seed --demo): não existe no Asaas.",
            venda_id=carne.venda_id,
        )
    # Promessa de pagamento na venda cuja 1ª parcela venceu há 8 dias
    atrasada = db.scalar(
        select(Parcela).where(
            Parcela.numero == 1,
            Parcela.vencimento == dia - timedelta(days=8),
        )
    )
    if atrasada is not None:
        atrasada.promessa_ate = dia + timedelta(days=3)
        atrasada.promessa_obs = "Prometeu pagar quando receber o salário (ilustrativo)."
    db.commit()
    # Histórico da régua: roda os últimos 20 dias (e hoje) como se tivessem passado.
    regua.simular(db, dia - timedelta(days=20), dia, gravar=True)


def acordos_ilustrativos(db, dia, financeiro: Usuario) -> None:
    """Renegociação de exemplo (sem Asaas: os carnês são ilustrativos): um acordo ativo e uma
    proposta fora da alçada esperando o dono."""

    def primeira_vencida_ha(dias: int) -> Parcela | None:
        return db.scalar(
            select(Parcela).where(Parcela.numero == 1, Parcela.vencimento == dia - timedelta(dias))
        )

    # Acordo ativo: a venda com a 1ª parcela vencida há 16 dias (entrada + 2×)
    vencida = primeira_vencida_ha(16)
    if vencida is not None:
        acordos.registrar_acordo(
            db,
            schemas.AceiteAcordo(
                canal="telefone", obs="Aceite ilustrativo (seed --demo), por telefone."
            ),
            financeiro,
            venda_id=vencida.venda_id,
            proposta=schemas.PropostaAcordo(entrada=Decimal("300"), parcelas=2),
            dia=dia,
        )
    # Card para o dono: mais parcelas e entrada menor do que a política permite
    vencida = primeira_vencida_ha(8)
    if vencida is not None:
        acordos.propor_ao_responsavel(
            db,
            vencida.venda_id,
            schemas.PropostaAcordo(entrada=Decimal("200"), parcelas=8),
            financeiro,
            obs="Cliente pediu mais prazo (ilustrativo).",
            dia=dia,
        )


def criar_demo(db, dono: Usuario) -> None:
    if obter_config().producao:
        sys.exit("--demo não roda em produção.")
    if db.scalar(select(Veiculo.id).limit(1)) is not None:
        print("Já existem veículos: dados de exemplo não foram criados.")
        return
    db.info["usuario"] = dono
    dia = hoje()

    def usuario(nome, email, perfil, regra=None, valor=None):
        u = Usuario(
            nome=nome,
            email=email,
            senha_hash=gerar_hash(SENHA_DEMO),
            perfil=perfil,
            comissao_regra=regra,
            comissao_valor=valor,
        )
        db.add(u)
        return u

    usuario("Gerente (exemplo)", "gerente@exemplo.com", Perfil.gerente)
    financeiro = usuario("Financeiro (exemplo)", "financeiro@exemplo.com", Perfil.financeiro)
    v1 = usuario(
        "Carlos (exemplo)",
        "vendedor1@exemplo.com",
        Perfil.vendedor,
        RegraComissao.percentual_lucro,
        Decimal("10"),
    )
    v2 = usuario(
        "Ana (exemplo)",
        "vendedor2@exemplo.com",
        Perfil.vendedor,
        RegraComissao.valor_fixo,
        Decimal("150"),
    )

    # (tipo, marca, modelo, ano, cor, km, placa, compra, preço, situação, dias, [custos])
    estoque = [
        (
            "moto",
            "Honda",
            "CG 160 Fan",
            2022,
            "Vermelha",
            18500,
            "QRS1A23",
            11500,
            14900,
            "a_venda",
            12,
            [("manutencao", "Revisão e troca de óleo", 280)],
        ),
        (
            "moto",
            "Honda",
            "Biz 125",
            2021,
            "Branca",
            22000,
            "PIA2B34",
            9800,
            12900,
            "a_venda",
            60,
            [("documentacao", "Transferência", 320)],
        ),
        (
            "moto",
            "Yamaha",
            "Factor 150",
            2023,
            "Azul",
            9000,
            "PIB3C45",
            12800,
            16500,
            "a_venda",
            5,
            [],
        ),
        (
            "moto",
            "Honda",
            "Pop 110i",
            2022,
            "Preta",
            15000,
            "PIC4D56",
            6500,
            8900,
            "preparacao",
            8,
            [("manutencao", "Pneu traseiro", 190)],
        ),
        (
            "moto",
            "Honda",
            "NXR 160 Bros",
            2021,
            "Vermelha",
            31000,
            "PID5E67",
            14200,
            18500,
            "documentacao",
            20,
            [("debito", "IPVA 2026", 410)],
        ),
        (
            "carro",
            "Fiat",
            "Uno Way 1.0",
            2015,
            "Prata",
            98000,
            "PIE6F78",
            24000,
            31900,
            "a_venda",
            30,
            [("manutencao", "Suspensão dianteira", 850)],
        ),
        (
            "carro",
            "Chevrolet",
            "Onix 1.0 LT",
            2019,
            "Branco",
            64000,
            "PIF7G89",
            46000,
            56900,
            "compra",
            2,
            [],
        ),
        (
            "moto",
            "Honda",
            "CG 160 Titan",
            2023,
            "Cinza",
            7000,
            "PIG8H90",
            14000,
            17900,
            "a_venda",
            25,
            [],
        ),
        (
            "moto",
            "Yamaha",
            "Fazer 250",
            2020,
            "Azul",
            28000,
            "PIH9I01",
            15500,
            19900,
            "a_venda",
            40,
            [("manutencao", "Kit relação", 360)],
        ),
        (
            "carro",
            "Volkswagen",
            "Gol 1.6",
            2014,
            "Vermelho",
            120000,
            "PII0J12",
            22000,
            28900,
            "a_venda",
            55,
            [],
        ),
        (
            "moto",
            "Honda",
            "XRE 300",
            2022,
            "Cinza",
            14000,
            "PIJ1K24",
            21500,
            26900,
            "a_venda",
            3,
            [("manutencao", "Revisão completa", 420)],
        ),
        (
            "carro",
            "Hyundai",
            "HB20 1.0",
            2018,
            "Branco",
            71000,
            "PIK2L36",
            41000,
            49900,
            "a_venda",
            18,
            [("documentacao", "Transferência", 380)],
        ),
        (
            "moto",
            "Honda",
            "Pop 110i",
            2023,
            "Vermelha",
            6000,
            "PIL3M48",
            7200,
            9900,
            "a_venda",
            90,
            [],
        ),
        (
            "moto",
            "Yamaha",
            "Crosser 150",
            2022,
            "Preta",
            21000,
            "PIM4N50",
            13200,
            16900,
            "a_venda",
            70,
            [("manutencao", "Troca de pneus", 520)],
        ),
    ]
    veiculos = []
    for tipo, marca, modelo, ano, cor, km, placa, compra, preco, situacao, dias, custos in estoque:
        entrada = datetime.now(UTC) - timedelta(days=dias)
        v = Veiculo(
            tipo=TipoVeiculo(tipo),
            marca=marca,
            modelo=modelo,
            ano_fabricacao=ano,
            ano_modelo=ano,
            cor=cor,
            km=km,
            placa=placa,
            valor_compra=Decimal(compra),
            preco_venda=Decimal(preco),
            data_compra=dia - timedelta(days=dias + 3),
            situacao=Situacao(situacao),
            situacao_desde=entrada,
            observacoes="Dado ilustrativo (seed --demo).",
        )
        for tipo_custo, descricao, valor in custos:
            v.custos.append(
                CustoVeiculo(
                    tipo=TipoCusto(tipo_custo),
                    descricao=descricao,
                    valor=Decimal(valor),
                    data=dia - timedelta(days=dias),
                )
            )
        db.add(v)
        veiculos.append(v)
    db.flush()

    # Vendas de exemplo: (índice do veículo, vendedor, valor, forma, dias atrás, plano)
    # plano do parcelado na loja: (entrada, parcelas, valor da parcela, 1º vencimento)
    vendas = [
        (7, v1, 17500, FormaPagamento.a_vista, 3, None),
        (8, v2, 19500, FormaPagamento.financiado_banco, 9, None),
        # 1ª parcela venceu há 8 dias, com promessa de pagamento
        (9, v1, 28000, FormaPagamento.parcelado_loja, 38, (8000, 10, 2000, dia - timedelta(8))),
        # 2 parcelas pagas e a 3ª vence hoje
        (12, v2, 13500, FormaPagamento.parcelado_loja, 70, (4500, 6, 1500, somar_meses(dia, -2))),
        # 1ª parcela venceu há 16 dias: régua até o alerta interno
        (13, v1, 16000, FormaPagamento.parcelado_loja, 46, (5200, 12, 900, dia - timedelta(16))),
    ]
    for i, (indice, vendedor, valor, forma, dias, plano) in enumerate(vendas, start=1):
        extras = {}
        documento = None
        if forma == FormaPagamento.parcelado_loja:
            entrada, parcelas, valor_parcela, primeiro = plano
            extras = dict(
                entrada=Decimal(entrada),
                numero_parcelas=parcelas,
                valor_parcela=Decimal(valor_parcela),
                primeiro_vencimento=primeiro,
            )
            documento = cpf_ilustrativo(i)
        elif forma == FormaPagamento.financiado_banco:
            extras = dict(banco="Banco (exemplo)", entrada=Decimal("5000"))
        servicos.registrar_venda(
            db,
            schemas.VendaCriar(
                veiculo_id=veiculos[indice].id,
                cliente_novo=schemas.ClienteCriar(
                    nome=f"Cliente {i} (exemplo)",
                    telefone=f"8699900000{i}",
                    cpf_cnpj=documento,
                ),
                vendedor_id=vendedor.id,
                valor=Decimal(valor),
                forma=forma,
                data_venda=dia - timedelta(days=dias),
                **extras,
            ),
            dono,
        )
    carnes_ilustrativos(db, dia)
    linha_ilustrativa(db, dono, dia, veiculos)
    acordos_ilustrativos(db, dia, financeiro)
    # Laudos de procedência ilustrativos para o que está à venda (provedor de demonstração)
    if procedencia.provedor_ativo() == "demonstracao":
        for v in veiculos:
            if v.situacao == Situacao.a_venda:
                procedencia.consultar(db, v.placa, dono)
    interessados_ilustrativos(db, dia, veiculos, dono, v1, v2)
    db.add(
        Aporte(
            data=dia - timedelta(days=15),
            valor=Decimal("5000"),
            descricao="Aporte ilustrativo",
            registrado_por_id=dono.id,
        )
    )
    db.commit()
    gestao_ilustrativa(db, dono, financeiro, [v1, v2], dia)
    print(f"Dados ilustrativos criados. Senha dos usuários de exemplo: {SENHA_DEMO}")


def linha_ilustrativa(db, dono: Usuario, dia, veiculos: list[Veiculo]) -> None:
    """Linha do veículo de exemplo: débito vencendo em 7 dias (e o veículo bloqueado por ele),
    débito já pago ligado ao custo lançado, transferência no dia 22 e outra vencida, gravame
    aguardando a baixa, RENAVE pendente. Tudo ilustrativo."""
    meio_dia = datetime.now(UTC).replace(hour=15, minute=0, second=0, microsecond=0)

    def em(data) -> datetime:
        return meio_dia - timedelta(days=(dia - data).days)

    bros, onix = veiculos[4], veiculos[6]
    # Bros (documentação): IPVA pago (ligado ao custo já lançado, sem duplicar) e
    # licenciamento vencendo em 7 dias, que a impede de ir à venda.
    ipva_custo = next(c for c in bros.custos if c.tipo == TipoCusto.debito)
    bros.debitos.append(
        DebitoVeiculo(
            tipo=TipoDebito.ipva,
            descricao="IPVA 2026",
            valor=ipva_custo.valor,
            prazo=dia - timedelta(days=10),
            situacao=SituacaoDebito.pago,
            pago_em=ipva_custo.data,
            custo=ipva_custo,
            registrado_por_id=dono.id,
        )
    )
    bros.debitos.append(
        DebitoVeiculo(
            tipo=TipoDebito.licenciamento,
            descricao="Licenciamento 2026",
            valor=Decimal("172.50"),
            prazo=dia + timedelta(days=7),
            registrado_por_id=dono.id,
        )
    )
    onix.debitos.append(
        DebitoVeiculo(
            tipo=TipoDebito.multa,
            descricao="Multa por excesso de velocidade",
            valor=Decimal("195.23"),
            prazo=dia + timedelta(days=12),
            registrado_por_id=dono.id,
        )
    )

    # Venda há 22 dias (transferência pendente, já recebeu os lembretes dos dias 10 e 20)
    servicos.registrar_venda(
        db,
        schemas.VendaCriar(
            veiculo_id=veiculos[10].id,
            cliente_novo=schemas.ClienteCriar(
                nome="Cliente 6 (exemplo)", telefone="86999000006", cpf_cnpj=cpf_ilustrativo(6)
            ),
            valor=Decimal("26500"),
            forma=FormaPagamento.a_vista,
            data_venda=dia - timedelta(days=22),
        ),
        dono,
    )
    # Venda parcelada na loja há 100 dias, carnê todo pago: gravame aguardando a baixa
    quitada = servicos.registrar_venda(
        db,
        schemas.VendaCriar(
            veiculo_id=veiculos[11].id,
            cliente_novo=schemas.ClienteCriar(
                nome="Cliente 7 (exemplo)",
                telefone="86999000007",
                cpf_cnpj=cpf_ilustrativo(7),
                endereco="Endereço ilustrativo, Teresina (PI)",
            ),
            valor=Decimal("48000"),
            forma=FormaPagamento.parcelado_loja,
            data_venda=dia - timedelta(days=100),
            entrada=Decimal("36000"),
            numero_parcelas=3,
            valor_parcela=Decimal("4000"),
            primeiro_vencimento=dia - timedelta(days=90),
        ),
        dono,
    )
    db.flush()
    carne = quitada.cobranca
    carne.ilustrativa = True
    carne.status = StatusCobranca.criada
    hb20 = veiculos[11]
    hb20.situacao = Situacao.pos_venda
    hb20.situacao_desde = meio_dia - timedelta(days=60)
    db.add(
        PosVenda(
            venda=quitada,
            transferido_em=quitada.data_venda + timedelta(days=12),
            gravame_situacao=SituacaoGravame.registrado,
            gravame_plataforma="B3",
            gravame_credor="RC Motos (exemplo)",
            gravame_contrato="B3-EXEMPLO-0001",
            gravame_registrado_em=quitada.data_venda + timedelta(days=1),
            renave_saida_em=quitada.data_venda + timedelta(days=1),
        )
    )
    db.flush()
    for parcela in carne.parcelas:  # a última paga dispara o aviso "fazer a baixa"
        parcela.situacao = SituacaoParcela.paga
        parcela.asaas_status = "RECEIVED"
        parcela.valor_pago = parcela.valor
        parcela.pago_em = parcela.vencimento
    db.flush()

    # Pós-venda das outras vendas: transferidas as antigas; a de 38 dias está vencida.
    for venda in db.scalars(select(Venda).where(Venda.id != quitada.id)).all():
        idade = (dia - venda.data_venda).days
        # Venda nova: o financiamento já criou o pós-venda (banco no gravame); reaproveita.
        pos = linha.obter_pos_venda(db, venda)
        if idade >= 40:
            pos.transferido_em = venda.data_venda + timedelta(days=18)
        if idade >= 5:
            pos.renave_saida_em = venda.data_venda + timedelta(days=1)  # a de 3 dias: pendente
        if venda.forma == FormaPagamento.financiado_banco:
            pos.gravame_situacao = SituacaoGravame.registrado
            pos.gravame_plataforma = "B3"
            pos.gravame_credor = venda.banco
            pos.gravame_contrato = "BANCO-EXEMPLO-123"
            pos.gravame_registrado_em = venda.data_venda + timedelta(days=2)
        elif venda.forma == FormaPagamento.parcelado_loja:
            pos.gravame_situacao = SituacaoGravame.registrado
            pos.gravame_plataforma = "B3"
            pos.gravame_credor = "RC Motos (exemplo)"
            pos.gravame_contrato = f"B3-EXEMPLO-{venda.id:04d}"
            pos.gravame_registrado_em = venda.data_venda + timedelta(days=1)
        db.add(pos)
    db.flush()
    # Histórico de etapas coerente com as datas de exemplo: compra na data da compra, à venda
    # antes da venda e "vendido" na data da venda (o seed registra as vendas hoje, com data
    # antiga). RENAVE: entrada feita para quase todos (ficam pendentes o Onix e a Pop).
    for v in veiculos:
        venda = v.venda_ativa
        if venda is not None and v.data_compra > venda.data_venda - timedelta(days=20):
            v.data_compra = venda.data_venda - timedelta(days=20)
        if v.situacao != Situacao.compra:
            db.add(
                EtapaVeiculo(veiculo_id=v.id, situacao=Situacao.compra, entrou_em=em(v.data_compra))
            )
        for etapa in db.scalars(select(EtapaVeiculo).where(EtapaVeiculo.veiculo_id == v.id)):
            if venda is not None and etapa.situacao == Situacao.vendido:
                etapa.entrou_em = em(venda.data_venda)
            elif venda is not None and etapa.situacao == Situacao.a_venda:
                etapa.entrou_em = min(etapa.entrou_em, em(venda.data_venda - timedelta(days=10)))
        if venda is not None and v.situacao == Situacao.vendido:
            v.situacao_desde = em(venda.data_venda)
        if v.placa not in ("PIF7G89", "PIC4D56"):
            v.renave_entrada_em = v.data_compra + timedelta(days=2)
            v.renave_entrada_protocolo = f"EXEMPLO-{v.id:04d}"
    db.commit()
    # Histórico dos avisos: roda os últimos 25 dias como se tivessem passado.
    linha.simular(db, dia - timedelta(days=25), dia, gravar=True)


# ---------- Despesas da loja e metas por vendedor (ilustrativas) ----------


def gestao_ilustrativa(db, dono: Usuario, financeiro: Usuario, vendedores: list, dia) -> None:
    """Despesas recorrentes desde 3 meses atrás (as dos meses passados pagas), despesas avulsas
    e metas dos vendedores nos últimos 3 meses. Tudo marcado "(exemplo)"."""
    from app import despesas as gestao
    from app.models import CategoriaDespesa, Despesa, DespesaRecorrente, FormaDespesa, MetaVendedor

    gestao.garantir_categorias(db)
    categoria = {c.nome: c.id for c in db.scalars(select(CategoriaDespesa))}
    mes = gestao.primeiro_dia(dia)
    inicio = gestao.somar_meses(mes, -3)
    for nome, descricao, valor, dia_venc, forma in (
        ("Aluguel", "Aluguel do galpão (exemplo)", "2500.00", 5, FormaDespesa.boleto),
        ("Salários", "Folha da equipe (exemplo)", "3200.00", 5, FormaDespesa.transferencia),
        (
            "Internet e telefone",
            "Internet fibra (exemplo)",
            "149.90",
            10,
            FormaDespesa.debito_automatico,
        ),
        ("Outras", "Honorários do contador (exemplo)", "650.00", 10, FormaDespesa.pix),
    ):
        db.add(
            DespesaRecorrente(
                categoria_id=categoria[nome],
                descricao=descricao,
                valor=Decimal(valor),
                dia=dia_venc,
                forma=forma,
                inicio=inicio,
                registrado_por_id=financeiro.id,
            )
        )
    db.flush()
    gestao.gerar_recorrentes(db, dia)
    # As dos meses passados (e as que já venceram) foram pagas no vencimento.
    for despesa in db.scalars(select(Despesa).where(Despesa.recorrente_id.is_not(None))):
        if despesa.vencimento <= dia:
            despesa.data_pagamento = despesa.vencimento

    avulsas = [
        # (meses atrás, categoria, descrição, valor, dia, paga)
        (3, "Energia", "Conta de energia (exemplo)", "612.40", 12, True),
        (2, "Energia", "Conta de energia (exemplo)", "655.18", 12, True),
        (1, "Energia", "Conta de energia (exemplo)", "701.95", 12, True),
        (0, "Energia", "Conta de energia (exemplo)", "689.30", 12, False),
        (2, "Água", "Conta de água (exemplo)", "98.70", 15, True),
        (1, "Água", "Conta de água (exemplo)", "104.25", 15, True),
        (1, "Marketing", "Impulsionamento no Instagram (exemplo)", "400.00", 8, True),
        (0, "Marketing", "Impulsionamento no Instagram (exemplo)", "450.00", 8, False),
        (2, "Manutenção da loja", "Pintura da fachada (exemplo)", "1280.00", 20, True),
        (1, "Impostos e taxas", "Taxa de licença de funcionamento (exemplo)", "312.66", 25, True),
    ]
    for atras, nome, descricao, valor, dia_venc, paga in avulsas:
        competencia = gestao.somar_meses(mes, -atras)
        vencimento = gestao.dia_no_mes(competencia, dia_venc)
        db.add(
            Despesa(
                categoria_id=categoria[nome],
                descricao=descricao,
                valor=Decimal(valor),
                competencia=competencia,
                vencimento=vencimento,
                data_pagamento=min(vencimento, dia) if paga else None,
                forma=FormaDespesa.pix if paga else None,
                registrado_por_id=financeiro.id,
            )
        )

    # Metas: (quantidade, faturamento, motos, carros) por vendedor, nos últimos 3 meses
    for vendedor, (qtd, faturamento, motos, carros) in zip(
        vendedores, ((4, "70000", 3, 1), (3, "50000", None, None)), strict=True
    ):
        for atras in range(3):
            db.add(
                MetaVendedor(
                    vendedor_id=vendedor.id,
                    mes=gestao.somar_meses(mes, -atras),
                    quantidade=qtd,
                    faturamento=Decimal(faturamento),
                    quantidade_moto=motos,
                    quantidade_carro=carros,
                    definida_por_id=dono.id,
                )
            )
    db.commit()


# ---------- Interessados (ilustrativos)


def interessados_ilustrativos(
    db, dia, veiculos: list[Veiculo], dono: Usuario, v1: Usuario, v2: Usuario
) -> None:
    """Interessados de exemplo: retornos de hoje e atrasados, um pedido do site e um que combina
    com a Biz 125 à venda (aviso pendente, como se a moto tivesse acabado de chegar)."""
    pela_placa = {v.placa: v for v in veiculos}
    agora = datetime.now(UTC)
    nota = "Dado ilustrativo (seed --demo)."
    # (nome, telefone, origem, situação, responsável, retorno em dias, interesse, anotações)
    exemplos = [
        (
            "João (exemplo)",
            "86999110001",
            OrigemInteressado.loja,
            SituacaoInteressado.em_contato,
            v1,
            0,
            dict(tipo=TipoVeiculo.moto, marcas=["Honda"], modelos=["Biz"], preco_max=13000),
            [(6, v1, "Veio na loja, quer Biz para trabalhar. Entrada de R$ 3 mil.")],
        ),
        (
            "Maria (exemplo)",
            "86999110002",
            OrigemInteressado.whatsapp,
            SituacaoInteressado.negociando,
            v2,
            -3,
            dict(tipo=TipoVeiculo.carro, modelos=["Onix"], ano_min=2018, preco_max=60000),
            [
                (10, v2, "Chamou no WhatsApp perguntando por Onix automático ou manual."),
                (4, v2, "Mandei opções; vai ver com o marido o valor da entrada."),
            ],
        ),
        (
            "Pedro (exemplo)",
            "86999110003",
            OrigemInteressado.instagram,
            SituacaoInteressado.novo,
            None,
            -1,
            dict(tipo=TipoVeiculo.moto, marcas=["Yamaha"], modelos=["Lander"], ano_min=2020),
            [],
        ),
        (
            "Luciana (exemplo)",
            "86999110004",
            OrigemInteressado.site,
            SituacaoInteressado.novo,
            None,
            0,
            dict(tipo=TipoVeiculo.moto, marcas=["Honda"], modelos=["Pop"], preco_max=9500),
            [],
        ),
        (
            "Bruno (exemplo)",
            "86999110005",
            OrigemInteressado.indicacao,
            SituacaoInteressado.em_contato,
            v1,
            5,
            dict(tipo=TipoVeiculo.moto, modelos=["CG 160"], ano_min=2021, preco_max=16000),
            [(2, v1, "Indicado pelo Cliente 1. Retornar no começo do mês, quando recebe.")],
        ),
        (
            "Fernanda (exemplo)",
            "86999110006",
            OrigemInteressado.loja,
            SituacaoInteressado.desistiu,
            v2,
            None,
            dict(tipo=TipoVeiculo.carro, marcas=["Fiat"], preco_max=30000),
            [(20, v2, "Comprou em outra loja.")],
        ),
    ]
    criados = []
    for nome, fone, origem, situacao, resp, retorno, interesse, anotacoes in exemplos:
        i = Interessado(
            nome=nome,
            telefone=fone,
            origem=origem,
            situacao=situacao,
            responsavel_id=resp.id if resp else None,
            proximo_contato=dia + timedelta(days=retorno) if retorno is not None else None,
            observacao=(
                f"Pelo site: “Procuro uma Pop 110 até 9.500” — {nota}"
                if origem == OrigemInteressado.site
                else nota
            ),
            criado_por_id=resp.id if resp else None,
            **{k: Decimal(v) if k.startswith("preco") else v for k, v in interesse.items()},
        )
        if origem == OrigemInteressado.site:
            i.consentimento_em = agora - timedelta(hours=3)
            i.consentimento_texto = "Consentimento ilustrativo (seed --demo)."
        for dias_atras, autor, texto in anotacoes:
            i.anotacoes.append(
                AnotacaoInteressado(
                    texto=texto,
                    autor_id=autor.id,
                    autor_nome=autor.nome,
                    criado_em=agora - timedelta(days=dias_atras),
                )
            )
            i.ultimo_contato_em = max(
                i.ultimo_contato_em or agora - timedelta(days=999),
                agora - timedelta(days=dias_atras),
            )
        db.add(i)
        criados.append(i)
    # Quem já comprou: ligado ao cadastro do Cliente 1 (exemplo)
    venda = next((v.venda_ativa for v in veiculos if v.venda_ativa is not None), None)
    if venda is not None:
        comprou = Interessado(
            nome=venda.cliente.nome,
            telefone="86999110007",
            origem=OrigemInteressado.whatsapp,
            situacao=SituacaoInteressado.comprou,
            responsavel_id=venda.vendedor_id,
            tipo=venda.veiculo.tipo,
            modelos=[venda.veiculo.modelo.split()[0]],
            cliente_id=venda.cliente_id,
            observacao=nota,
        )
        comprou.anotacoes.append(
            AnotacaoInteressado(texto=f"Comprou {venda.veiculo.descricao} (venda nº {venda.id}).")
        )
        comprou.veiculos.append(InteresseVeiculo(veiculo_id=venda.veiculo_id))
        db.add(comprou)
    # Pedro marcou a Crosser como de interesse (está à venda)
    crosser = pela_placa.get("PIM4N50")
    if crosser is not None:
        criados[2].veiculos.append(InteresseVeiculo(veiculo_id=crosser.id))
    db.flush()
    # A Biz 125 à venda combina com o João: o aviso que sairia quando ela chegou.
    biz = pela_placa.get("PIA2B34")
    if biz is not None and biz.situacao == Situacao.a_venda:
        interessados.avisar_combinacoes(db, biz)


def main() -> None:
    audit.instalar(SessionLocal)
    linha.instalar(SessionLocal)
    interessados.instalar(SessionLocal)
    with SessionLocal() as db:
        dono = criar_dono(db)
        if "--demo" in sys.argv:
            # vendas de exemplo são do passado: carnês ilustrativos com vencimento já vencido
            with venda_pagamentos.dados_ilustrativos():
                criar_demo(db, dono)


if __name__ == "__main__":
    main()
