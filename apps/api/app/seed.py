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

from app import audit, cobranca, procedencia, regua, schemas, servicos
from app.cobranca import somar_meses
from app.config import obter_config
from app.db import SessionLocal
from app.models import (
    Aporte,
    Cobranca,
    CustoVeiculo,
    FormaPagamento,
    Parcela,
    Perfil,
    RegraComissao,
    Situacao,
    SituacaoParcela,
    StatusCobranca,
    TipoCusto,
    TipoVeiculo,
    Usuario,
    Veiculo,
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
    usuario("Financeiro (exemplo)", "financeiro@exemplo.com", Perfil.financeiro)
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
    # Laudos de procedência ilustrativos para o que está à venda (provedor de demonstração)
    if procedencia.provedor_ativo() == "demonstracao":
        for v in veiculos:
            if v.situacao == Situacao.a_venda:
                procedencia.consultar(db, v.placa, dono)
    db.add(
        Aporte(
            data=dia - timedelta(days=15),
            valor=Decimal("5000"),
            descricao="Aporte ilustrativo",
            registrado_por_id=dono.id,
        )
    )
    db.commit()
    print(f"Dados ilustrativos criados. Senha dos usuários de exemplo: {SENHA_DEMO}")


def main() -> None:
    audit.instalar(SessionLocal)
    with SessionLocal() as db:
        dono = criar_dono(db)
        if "--demo" in sys.argv:
            criar_demo(db, dono)


if __name__ == "__main__":
    main()
