"""Venda nova: partes do pagamento (entradas, troca, financiamento, parcelado na loja),
Tabela Price e regra dos centavos, documentos (contrato, recibo, garantia; os termos de
responsabilidade e de devolução em test_modelos_documento.py) e a migração."""

import importlib.util
from datetime import timedelta
from decimal import Decimal
from pathlib import Path

import httpx
import pytest
from sqlalchemy import select, text

from app import asaas, documentos_venda
from app.assistente import interpretar
from app.config import obter_config
from app.models import (
    Cliente,
    FormaPagamento,
    Perfil,
    PosVenda,
    RegraComissao,
    Situacao,
    StatusVenda,
    TipoVeiculo,
    Usuario,
    Veiculo,
    Venda,
    VendaPagamento,
)
from app.tempo import hoje
from app.venda_pagamentos import parcela_price, sobra_arredondamento
from tests.asaas_falso import AsaasFalso, gerar_cpf
from tests.conftest import cliente_logado, criar_usuario, novo_veiculo
from tests.test_assistente_conversa import Conversa, ficha

CPF = "529.982.247-25"
COMPRADOR = {
    "nome": "Maria Compradora",
    "telefone": "(86) 99999-0001",
    "cpf_cnpj": CPF,
    "cep": "64000-100",
    "logradouro": "Rua das Flores",
    "numero": "120",
    "complemento": "casa 2",
    "bairro": "Centro",
    "cidade": "Teresina",
    "uf": "pi",
}
BIZ = {
    "tipo": "moto",
    "marca": "Honda",
    "modelo": "Biz 125",
    "ano_fabricacao": 2019,
    "ano_modelo": 2019,
    "cor": "Prata",
    "km": 25000,
    "placa": "XYZ1A23",
}


@pytest.fixture
def asaas_falso(monkeypatch):
    falso = AsaasFalso()
    monkeypatch.setattr(obter_config(), "asaas_api_key", "chave-de-teste")
    asaas.usar_transporte(httpx.MockTransport(falso.responder))
    yield falso
    asaas.usar_transporte(None)


def vender(api, veiculo_id, pagamentos, valor="14900.00", **extra):
    corpo = {
        "veiculo_id": veiculo_id,
        "cliente_novo": COMPRADOR,
        "valor": valor,
        "pagamentos": pagamentos,
        **extra,
    }
    return api.post("/vendas", json=corpo)


# ---------- Tabela Price e regra dos centavos


@pytest.mark.parametrize(
    ("principal", "taxa", "n", "parcela"),
    [
        ("1000", "1", 12, "88.85"),  # 88,8488 (caso clássico da Tabela Price)
        ("10000", "2", 24, "528.72"),  # 528,7110: arredonda PARA CIMA
        ("5000", "1.5", 10, "542.18"),  # 542,1709
        ("12000", "2.99", 12, "1204.83"),
        ("9000", "0", 3, "3000.00"),  # sem juros, divisão exata
        ("10000", "0", 3, "3333.34"),  # 3.333,333…: para cima, o carnê cobre o valor
        ("100", "0", 3, "33.34"),
        ("8000", "0", 1, "8000.00"),
    ],
)
def test_tabela_price(principal, taxa, n, parcela):
    assert parcela_price(Decimal(principal), Decimal(taxa), n) == Decimal(parcela)


def test_sobra_dos_centavos_fica_no_carne_e_e_menor_que_um_centavo_por_parcela():
    for principal in ("10000", "9999.99", "14900", "1"):
        for n in (1, 3, 7, 12, 24):
            sobra = sobra_arredondamento(Decimal(principal), Decimal("0"), n)
            assert Decimal("0") <= sobra < Decimal("0.01") * n


# ---------- soma das partes


def test_partes_precisam_somar_o_valor(dono):
    v = novo_veiculo(dono)
    r = vender(dono, v["id"], [{"tipo": "entrada", "valor": "10000", "meio": "pix"}])
    assert r.status_code == 422
    assert "faltam R$ 4.900,00" in r.json()["detail"]
    r = vender(
        dono,
        v["id"],
        [
            {"tipo": "entrada", "valor": "10000", "meio": "pix"},
            {"tipo": "entrada", "valor": "5000", "meio": "dinheiro"},
        ],
    )
    assert r.status_code == 422 and "passam R$ 100,00" in r.json()["detail"]
    # um centavo a menos também não fecha
    r = vender(dono, v["id"], [{"tipo": "entrada", "valor": "14899.99"}])
    assert r.status_code == 422 and "faltam R$ 0,01" in r.json()["detail"]
    assert dono.get(f"/veiculos/{v['id']}").json()["situacao"] == "a_venda"

    r = vender(
        dono,
        v["id"],
        [
            {"tipo": "entrada", "valor": "4900", "meio": "pix"},
            {"tipo": "entrada", "valor": "10000", "meio": "credito"},
        ],
    )
    assert r.status_code == 201, r.text
    venda = r.json()
    assert venda["forma"] == "a_vista" and venda["entrada"] is None
    assert [p["descricao"] for p in venda["pagamentos"]] == [
        # venda à vista: o recebimento não sai como "entrada" (daria a entender um saldo)
        "À vista (Pix): R$ 4.900,00",
        "À vista (cartão de crédito): R$ 10.000,00",
    ]
    assert venda["preco_anunciado"] == "14900.00"
    assert all(p["recebido_em"] == hoje().isoformat() for p in venda["pagamentos"])


def test_regras_por_tipo(dono):
    v = novo_veiculo(dono)
    casos = [
        # forma antiga junto com as partes
        {"forma": "a_vista"},
        # troca sem o veículo
        {"pagamentos": [{"tipo": "troca", "valor": "14900"}]},
        # meio de pagamento fora da entrada
        {"pagamentos": [{"tipo": "financiamento", "valor": "14900", "meio": "pix"}]},
        # parcelado sem número de parcelas
        {"pagamentos": [{"tipo": "parcelado_loja", "valor": "14900"}]},
        # valor zero
        {"pagamentos": [{"tipo": "entrada", "valor": "0"}, {"tipo": "entrada", "valor": "14900"}]},
    ]
    for caso in casos:
        corpo = {"veiculo_id": v["id"], "cliente_novo": COMPRADOR, "valor": "14900", **caso}
        if "pagamentos" not in corpo:
            corpo["pagamentos"] = [{"tipo": "entrada", "valor": "14900"}]
        assert dono.post("/vendas", json=corpo).status_code == 422, caso

    # financiamento e parcelado juntos: uma alienação só
    r = vender(
        dono,
        v["id"],
        [
            {"tipo": "financiamento", "valor": "7900", "banco": "BV"},
            {"tipo": "parcelado_loja", "valor": "7000", "numero_parcelas": 7},
        ],
    )
    assert r.status_code == 422 and "não os dois" in r.json()["detail"]
    # entrada com data futura
    amanha = (hoje() + timedelta(days=1)).isoformat()
    r = vender(dono, v["id"], [{"tipo": "entrada", "valor": "14900", "recebido_em": amanha}])
    assert r.status_code == 422


# ---------- troca


def test_troca_entra_no_estoque_e_nao_muda_o_lucro(dono, usuario_vendedor, db):
    v = novo_veiculo(dono)  # compra 11.500, anunciado 14.900
    r = vender(
        dono,
        v["id"],
        [
            {"tipo": "troca", "valor": "8000", "troca": BIZ, "observacao": "Pneu traseiro gasto"},
            {"tipo": "entrada", "valor": "6900", "meio": "pix"},
        ],
        vendedor_id=usuario_vendedor.id,
    )
    assert r.status_code == 201, r.text
    venda = r.json()
    # lucro = venda − compra − custos, com ou sem troca; comissão pela regra do vendedor
    assert venda["lucro"] == "3400.00" and venda["comissao"]["valor"] == "340.00"
    assert venda["forma"] == "a_vista"
    troca = venda["pagamentos"][0]
    assert troca["tipo"] == "troca" and troca["troca"]["placa"] == "XYZ1A23"
    assert troca["descricao"].startswith("Troca (Honda Biz 125 2019/2019, prata, placa XYZ-1A23")

    biz = db.get(Veiculo, troca["veiculo_troca_id"])
    assert biz.situacao == Situacao.compra
    assert biz.valor_compra == Decimal("8000.00") and biz.data_compra == hoje()
    assert biz.preco_venda is None and biz.tipo == TipoVeiculo.moto
    assert f"troca da venda nº {venda['id']}" in biz.observacoes
    assert "Pneu traseiro gasto" in biz.observacoes
    detalhe = dono.get(f"/veiculos/{biz.id}").json()
    assert detalhe["troca_da_venda"] == venda["id"]
    # entra no histórico (audit log) como qualquer cadastro
    historico = dono.get(f"/veiculos/{biz.id}/historico").json()
    assert any(e["acao"] == "criou" and e["entidade"] == "veiculo" for e in historico)


def test_troca_com_placa_ja_cadastrada_bloqueia_sem_gravar_nada(dono, db):
    v = novo_veiculo(dono)
    outro = novo_veiculo(dono, placa="XYZ1A23", situacao="compra")
    r = vender(
        dono,
        v["id"],
        [{"tipo": "troca", "valor": "8000", "troca": BIZ}, {"tipo": "entrada", "valor": "6900"}],
    )
    assert r.status_code == 409
    assert "Veículo da troca: a placa XYZ-1A23 já está cadastrada" in r.json()["detail"]
    assert outro["descricao"] in r.json()["detail"]
    assert db.scalar(select(Venda)) is None
    assert len(db.scalars(select(Veiculo)).all()) == 2

    # a placa do próprio veículo vendido
    r = vender(
        dono,
        v["id"],
        [
            {"tipo": "troca", "valor": "8000", "troca": {**BIZ, "placa": "ABC1D23"}},
            {"tipo": "entrada", "valor": "6900"},
        ],
    )
    assert r.status_code == 409 and "próprio veículo" in r.json()["detail"]
    # duas trocas com o mesmo chassi
    biz = {**BIZ, "placa": None, "chassi": "9C2JC4110KR000001"}
    r = vender(
        dono,
        v["id"],
        [
            {"tipo": "troca", "valor": "4000", "troca": biz},
            {"tipo": "troca", "valor": "4000", "troca": biz},
            {"tipo": "entrada", "valor": "6900"},
        ],
    )
    assert r.status_code == 409 and "duas trocas" in r.json()["detail"]


def test_troca_so_dono_e_gerente(dono, gerente, vendedor):
    a = novo_veiculo(dono)
    b = novo_veiculo(dono, placa="QWE1234")
    partes = [
        {"tipo": "troca", "valor": "8000", "troca": BIZ},
        {"tipo": "entrada", "valor": "6900"},
    ]
    r = vender(vendedor, a["id"], partes)
    assert r.status_code == 403 and "gerente ou ao dono" in r.json()["detail"]
    assert "vendas.troca" not in vendedor.get("/auth/eu").json()["permissoes"]
    assert "vendas.troca" in gerente.get("/auth/eu").json()["permissoes"]
    assert vender(gerente, b["id"], partes).status_code == 201


def test_cancelar_venda_tira_a_troca_intacta_e_bloqueia_a_alterada(dono, db):
    a = novo_veiculo(dono)
    b = novo_veiculo(dono, placa="QWE1234")
    partes = [
        {"tipo": "troca", "valor": "8000", "troca": BIZ},
        {"tipo": "entrada", "valor": "6900"},
    ]
    venda = vender(dono, a["id"], partes).json()
    biz_id = venda["pagamentos"][0]["veiculo_troca_id"]
    r = dono.post(f"/vendas/{venda['id']}/cancelar", json={"motivo": "Desistiu"})
    assert r.status_code == 200
    assert "Saiu do estoque o veículo recebido na troca" in r.json()["aviso"]
    assert db.get(Veiculo, biz_id) is None
    assert r.json()["pagamentos"][0]["veiculo_troca_id"] is None
    assert r.json()["pagamentos"][0]["troca"]["placa"] == "XYZ1A23"  # a fotografia fica

    # Troca que já mudou no estoque: o cancelamento é recusado inteiro
    venda = vender(dono, b["id"], partes).json()
    biz_id = venda["pagamentos"][0]["veiculo_troca_id"]
    dono.post(
        f"/veiculos/{biz_id}/custos",
        json={"tipo": "manutencao", "descricao": "Revisão", "valor": "300"},
    )
    r = dono.post(f"/vendas/{venda['id']}/cancelar", json={"motivo": "Desistiu"})
    assert r.status_code == 409 and "já tem custos" in r.json()["detail"]
    db.expire_all()
    assert db.get(Venda, venda["id"]).status == StatusVenda.ativa
    assert db.get(Veiculo, biz_id) is not None


def test_cancelar_venda_bloqueia_troca_com_qualquer_edicao(dono, db):
    """QA: a troca com só as observações editadas (ou um laudo consultado depois) também conta
    como alterada: o cancelamento não pode apagar o que a equipe já anotou."""
    a = novo_veiculo(dono)
    partes = [
        {"tipo": "troca", "valor": "8000", "troca": BIZ},
        {"tipo": "entrada", "valor": "6900"},
    ]
    venda = vender(dono, a["id"], partes).json()
    biz_id = venda["pagamentos"][0]["veiculo_troca_id"]
    r = dono.patch(f"/veiculos/{biz_id}", json={"observacoes": "Revisar o freio traseiro"})
    assert r.status_code == 200
    r = dono.post(f"/vendas/{venda['id']}/cancelar", json={"motivo": "Desistiu"})
    assert r.status_code == 409 and "teve os dados alterados" in r.json()["detail"]
    db.expire_all()
    assert db.get(Veiculo, biz_id) is not None
    assert db.get(Venda, venda["id"]).status == StatusVenda.ativa


# ---------- financiamento e gravame


def test_financiamento_alimenta_o_gravame_da_linha(dono, db):
    v = novo_veiculo(dono)
    r = vender(
        dono,
        v["id"],
        [
            {"tipo": "entrada", "valor": "3000", "meio": "dinheiro"},
            {
                "tipo": "financiamento",
                "valor": "11900",
                "banco": "Banco Exemplo",
                "contrato": "CT-2026-001",
                "numero_parcelas": 36,
                "valor_parcela": "520.00",
            },
        ],
    )
    assert r.status_code == 201, r.text
    venda = r.json()
    assert venda["forma"] == "financiado_banco" and venda["banco"] == "Banco Exemplo"
    assert venda["entrada"] == "3000.00"
    pos = db.scalar(select(PosVenda).where(PosVenda.venda_id == venda["id"]))
    assert pos.gravame_credor == "Banco Exemplo" and pos.gravame_contrato == "CT-2026-001"
    linha = dono.get(f"/veiculos/{v['id']}/linha").json()
    assert linha["pos_venda"]["tem_gravame"] is True
    assert linha["pos_venda"]["gravame_contrato"] == "CT-2026-001"
    assert len(db.scalars(select(PosVenda)).all()) == 1  # sem duplicar


# ---------- parcelado na loja


def test_parcelado_calcula_a_parcela_e_cria_o_carne_com_esse_valor(dono, asaas_falso, db):
    r = dono.put("/configuracoes/venda", json={"crediario_taxa_mes": "2", "garantia_dias": 90})
    assert r.status_code == 200 and r.json()["crediario_taxa_mes"] == "2.00"
    v = novo_veiculo(dono)
    r = vender(
        dono,
        v["id"],
        [
            {"tipo": "entrada", "valor": "4900", "meio": "pix"},
            {"tipo": "parcelado_loja", "valor": "10000", "numero_parcelas": 24},
        ],
    )
    assert r.status_code == 201, r.text
    venda = r.json()
    parcelado = venda["pagamentos"][1]
    assert parcelado["valor_parcela"] == "528.72" and parcelado["taxa_mes"] == "2.00"
    assert parcelado["total_parcelado"] == "12689.28"
    vencimento = (hoje() + timedelta(days=30)).isoformat()  # padrão: venda + 30 dias
    assert parcelado["primeiro_vencimento"] == vencimento
    assert (venda["numero_parcelas"], venda["valor_parcela"]) == (24, "528.72")
    assert venda["cobranca"]["status"] == "criada" and venda["cobranca"]["parcelas"] == 24
    (enviado,) = asaas_falso.parcelamentos.values()
    assert enviado["installmentCount"] == 24 and Decimal(str(enviado["value"])) == Decimal("528.72")
    # o endereço do comprador vai para o cadastro no Asaas
    (cliente_asaas,) = asaas_falso.clientes.values()
    assert cliente_asaas["postalCode"] == "64000100" and cliente_asaas["addressNumber"] == "120"
    assert cliente_asaas["province"] == "Centro"
    # lucro e comissão não mudam com os juros do crediário
    assert venda["lucro"] == "3400.00"


def test_cliente_que_ja_esta_no_asaas_recebe_o_endereco_completado(dono, asaas_falso):
    """Cliente com cadastro no Asaas e sem endereço: completado numa venda nova, o endereço vai
    também para o Asaas (antes, só cadastros novos levavam)."""
    sem_endereco = {"nome": "Rita (exemplo)", "telefone": "86999887766", "cpf_cnpj": CPF}
    parcelado = [{"tipo": "parcelado_loja", "valor": "14900", "numero_parcelas": 10}]
    v1 = novo_veiculo(dono)
    r = vender(dono, v1["id"], parcelado, cliente_novo=sem_endereco)
    assert r.status_code == 201, r.text
    cliente_id = r.json()["cliente"]["id"]
    (cadastro,) = asaas_falso.clientes.values()
    assert "postalCode" not in cadastro

    v2 = novo_veiculo(dono, placa="QWE4R56")
    endereco = {k: COMPRADOR[k] for k in ("cep", "logradouro", "numero", "bairro", "cidade", "uf")}
    corpo = {
        "veiculo_id": v2["id"],
        "cliente_id": cliente_id,
        "cliente_completar": endereco,
        "valor": "14900.00",
        "pagamentos": parcelado,
    }
    r = dono.post("/vendas", json=corpo)
    assert r.status_code == 201, r.text
    (cadastro,) = asaas_falso.clientes.values()  # o mesmo cadastro, agora com endereço
    assert cadastro["postalCode"] == "64000100" and cadastro["addressNumber"] == "120"


def test_parcela_digitada_precisa_cobrir_o_principal(dono, asaas_falso):
    v = novo_veiculo(dono)
    partes = [
        {"tipo": "entrada", "valor": "4900"},
        {"tipo": "parcelado_loja", "valor": "10000", "numero_parcelas": 3, "valor_parcela": ""},
    ]
    partes[1]["valor_parcela"] = "3333.33"  # 9.999,99: um centavo a menos
    r = vender(dono, v["id"], partes)
    assert r.status_code == 422
    assert "pelo menos R$ 3.333,34" in r.json()["detail"]
    partes[1]["valor_parcela"] = "3400.00"  # arredondou para cima: vale (acréscimo)
    r = vender(dono, v["id"], partes)
    assert r.status_code == 201
    assert r.json()["pagamentos"][1]["total_parcelado"] == "10200.00"


def test_parcelado_vencimento_fora_do_prazo(dono):
    v = novo_veiculo(dono)
    for dias in (0, 121):
        r = vender(
            dono,
            v["id"],
            [
                {"tipo": "entrada", "valor": "4900"},
                {
                    "tipo": "parcelado_loja",
                    "valor": "10000",
                    "numero_parcelas": 5,
                    "primeiro_vencimento": (hoje() + timedelta(days=dias)).isoformat(),
                },
            ],
        )
        assert r.status_code == 422, dias


def test_parcelado_vencimento_no_passado_bloqueia(dono, asaas_falso):
    """QA: venda lançada com data antiga. O padrão (venda + 30 dias) já passou e o Asaas não cria
    carnê com vencimento no passado: a venda é recusada antes de gravar, com a data a corrigir."""
    v = novo_veiculo(dono)
    partes = [
        {"tipo": "entrada", "valor": "4900"},
        {"tipo": "parcelado_loja", "valor": "10000", "numero_parcelas": 3},
    ]
    antiga = (hoje() - timedelta(days=45)).isoformat()
    r = vender(dono, v["id"], partes, data_venda=antiga)
    assert r.status_code == 422 and "já passou" in r.json()["detail"]
    assert dono.get(f"/veiculos/{v['id']}").json()["situacao"] == "a_venda"
    assert not asaas_falso.parcelamentos
    # com o 1º vencimento a partir de hoje, vale
    partes[1]["primeiro_vencimento"] = (hoje() + timedelta(days=5)).isoformat()
    r = vender(dono, v["id"], partes, data_venda=antiga)
    assert r.status_code == 201, r.text


# ---------- comprador: endereço e cadastro existente


def test_endereco_do_comprador_e_completar_cliente_existente(dono, db):
    v = novo_veiculo(dono)
    venda = vender(dono, v["id"], [{"tipo": "entrada", "valor": "14900"}]).json()
    c = venda["cliente"]
    assert (c["cep"], c["uf"], c["cidade"]) == ("64000100", "PI", "Teresina")
    assert c["endereco_completo"] == (
        "Rua das Flores, 120, casa 2 — Centro, Teresina/PI — CEP 64000-100"
    )
    # CEP e UF inválidos
    r = dono.post("/clientes", json={"nome": "X", "cep": "123", "uf": "ZZ"})
    assert r.status_code == 422

    # cliente já cadastrado sem documento: a venda completa o que faltava, sem trocar o resto
    antigo = dono.post("/clientes", json={"nome": "João Antigo", "telefone": "86988887777"})
    b = novo_veiculo(dono, placa="QWE1234")
    r = dono.post(
        "/vendas",
        json={
            "veiculo_id": b["id"],
            "cliente_id": antigo.json()["id"],
            "cliente_completar": {"cpf_cnpj": gerar_cpf(777), "telefone": "86911112222"},
            "valor": "14900",
            "pagamentos": [{"tipo": "entrada", "valor": "14900"}],
        },
    )
    assert r.status_code == 201
    cliente = db.get(Cliente, antigo.json()["id"])
    assert cliente.cpf_cnpj == gerar_cpf(777) and cliente.telefone == "86988887777"


def test_notificacao_extrajudicial_usa_o_endereco_em_campos(dono):
    """O endereço do comprador cadastrado na venda (em campos) preenche a notificação
    extrajudicial da linha do veículo, que antes saía com "[preencher]"."""
    v = novo_veiculo(dono)
    venda = vender(dono, v["id"], [{"tipo": "entrada", "valor": "14900"}]).json()
    n = dono.get(f"/linha/vendas/{venda['id']}/notificacao").json()
    assert n["valores"]["endereco_comprador"] == (
        "Rua das Flores, 120, casa 2 — Centro, Teresina/PI — CEP 64000-100"
    )


def test_previa_avisa_cpf_de_outro_cliente(dono):
    """QA: o resumo mostrava o nome digitado, mas a venda ia para o cadastro que já tinha o
    CPF. Agora o resumo mostra esse cliente e avisa; completar com CPF alheio dá 409 já na
    prévia (antes, só ao confirmar)."""
    antiga = dono.post("/clientes", json={"nome": "Maria Já Cadastrada", "cpf_cnpj": CPF})
    assert antiga.status_code == 201
    v = novo_veiculo(dono)
    corpo = {
        "veiculo_id": v["id"],
        "cliente_novo": {"nome": "Outro Nome", "cpf_cnpj": CPF},
        "valor": "14900",
        "pagamentos": [{"tipo": "entrada", "valor": "14900"}],
    }
    previa = dono.post("/vendas/previa", json=corpo).json()
    assert previa["comprador"] == "Maria Já Cadastrada"
    assert any("já é do cliente Maria Já Cadastrada" in a for a in previa["avisos"])

    sem_cpf = dono.post("/clientes", json={"nome": "Sem CPF"}).json()
    corpo = {
        "veiculo_id": v["id"],
        "cliente_id": sem_cpf["id"],
        "cliente_completar": {"cpf_cnpj": CPF},
        "valor": "14900",
        "pagamentos": [{"tipo": "entrada", "valor": "14900"}],
    }
    r = dono.post("/vendas/previa", json=corpo)
    assert r.status_code == 409 and "Maria Já Cadastrada" in r.json()["detail"]
    assert dono.post("/vendas", json=corpo).status_code == 409


# ---------- permissões da configuração e dos documentos


def test_permissoes_da_configuracao_e_dos_documentos(dono, gerente, financeiro, vendedor):
    assert vendedor.get("/configuracoes/venda").status_code == 200  # a tela de venda lê a taxa
    for api in (gerente, financeiro, vendedor):
        assert api.put("/configuracoes/venda", json={"crediario_taxa_mes": "1"}).status_code == 403
    # os modelos dos documentos ficam na biblioteca (tests/test_modelos_documento.py)
    assert dono.put("/configuracoes/venda", json={"crediario_taxa_mes": "10.5"}).status_code == 422

    outro = criar_usuario(Perfil.vendedor, email="outro@teste.com")
    v = novo_veiculo(dono)
    venda = vender(dono, v["id"], [{"tipo": "entrada", "valor": "14900"}], vendedor_id=outro.id)
    venda = venda.json()
    assert vendedor.get(f"/vendas/{venda['id']}/documentos/contrato").status_code == 404
    # nem o vendedor da venda emite: depois de registrada, a venda fica com a gerência
    assert (
        cliente_logado(outro).get(f"/vendas/{venda['id']}/documentos/contrato").status_code == 404
    )
    assert financeiro.get(f"/vendas/{venda['id']}/documentos/recibo").status_code == 200
    assert dono.get(f"/vendas/{venda['id']}/documentos/nota").status_code == 422


# ---------- documentos


@pytest.mark.parametrize(
    ("valor", "extenso"),
    [
        ("14900", "catorze mil e novecentos reais"),
        ("1", "um real"),
        ("1.50", "um real e cinquenta centavos"),
        ("0.01", "um centavo"),
        ("100", "cem reais"),
        ("101", "cento e um reais"),
        ("1250", "mil duzentos e cinquenta reais"),
        ("2000.35", "dois mil reais e trinta e cinco centavos"),
        ("21000", "vinte e um mil reais"),
        ("1000000", "um milhão de reais"),
        ("2300000", "dois milhões e trezentos mil reais"),
    ],
)
def test_valor_por_extenso(valor, extenso):
    assert documentos_venda.por_extenso(Decimal(valor)) == extenso


def test_documentos_preenchidos(dono, asaas_falso):
    dono.put(
        "/configuracoes/venda",
        json={
            "crediario_taxa_mes": "0",
            "garantia_dias": 90,
            "garantia_km": 3000,
            "garantia_cobertura": "motor e câmbio",
        },
    )
    v = novo_veiculo(dono, chassi="9C2KC1670NR000001", renavam="12345678901")
    venda = vender(
        dono,
        v["id"],
        [
            {"tipo": "troca", "valor": "5000", "troca": BIZ},
            {"tipo": "entrada", "valor": "1500", "meio": "pix"},
            {"tipo": "parcelado_loja", "valor": "8000", "numero_parcelas": 8},
        ],
        valor="14500.00",
    ).json()

    contrato = dono.get(f"/vendas/{venda['id']}/documentos/contrato").json()
    assert contrato["provisorio"] is True and "MODELO PROVISÓRIO" in contrato["modelo"]
    val = contrato["valores"]
    assert val["comprador"] == "Maria Compradora" and val["cpf"] == "529.982.247-25"
    assert val["endereco_comprador"].startswith("Rua das Flores, 120")
    assert (val["placa"], val["chassi"], val["renavam"]) == (
        "ABC-1D23",
        "9C2KC1670NR000001",
        "12345678901",
    )
    assert val["valor"] == "R$ 14.500,00"
    assert val["valor_extenso"] == "catorze mil e quinhentos reais"
    assert val["desconto"] == "desconto de R$ 400,00 sobre o preço anunciado de R$ 14.900,00"
    assert "Troca (Honda Biz 125 2019/2019" in val["forma_pagamento"]
    assert "8× R$ 1.000,00" in val["forma_pagamento"]
    assert "XYZ-1A23, 25.000 km, avaliado em R$ 5.000,00" in val["troca"]
    assert "alienado fiduciariamente à VENDEDORA" in val["gravame"]
    assert val["prazo_transferencia"] == (hoje() + timedelta(days=30)).strftime("%d/%m/%Y")
    assert val["garantia_texto"] == "90 dias ou 3.000 km, o que vier primeiro"
    assert val["garantia_cobertura"] == "motor e câmbio"
    # as variáveis da loja vêm do site (LOJA_*); nenhuma variável do modelo fica sem descrição
    usadas = set(documentos_venda.linha._VARIAVEL.findall(contrato["modelo"]))
    assert usadas <= set(contrato["variaveis"])

    # recibo da venda: o que o comprador pagou no ato (entrada + troca), não o carnê
    recibo = dono.get(f"/vendas/{venda['id']}/documentos/recibo").json()["valores"]
    assert recibo["valor_recibo"] == "R$ 6.500,00"
    assert recibo["valor_recibo_extenso"] == "seis mil e quinhentos reais"
    assert "o restante, R$ 8.000,00, é pago pelo carnê da loja" in recibo["referente"]

    # recibo de uma entrada
    entrada = venda["pagamentos"][1]
    r = dono.get(f"/vendas/{venda['id']}/documentos/recibo?parte={entrada['id']}")
    assert r.json()["valores"]["valor_recibo"] == "R$ 1.500,00"
    assert r.json()["valores"]["forma_recibo"] == "Pix"
    assert r.json()["parte_id"] == entrada["id"]
    troca = venda["pagamentos"][0]
    r = dono.get(f"/vendas/{venda['id']}/documentos/recibo?parte={troca['id']}")
    assert r.status_code == 404  # recibo por recebimento é só de entrada
    r = dono.get(f"/vendas/{venda['id']}/documentos/contrato?parte={entrada['id']}")
    assert r.status_code == 422

    garantia = dono.get(f"/vendas/{venda['id']}/documentos/garantia").json()["valores"]
    assert garantia["garantia_ate"] == (hoje() + timedelta(days=90)).strftime("%d/%m/%Y")


def test_recibo_de_venda_toda_financiada(dono):
    """Nada pago no ato (tudo no banco): a loja não tem recibo a dar; o contrato sai normal."""
    v = novo_veiculo(dono)
    venda = vender(dono, v["id"], [{"tipo": "financiamento", "valor": "14900", "banco": "BV"}])
    venda = venda.json()
    r = dono.get(f"/vendas/{venda['id']}/documentos/recibo")
    assert r.status_code == 409
    assert "Nada foi pago no ato" in r.json()["detail"]
    assert dono.get(f"/vendas/{venda['id']}/documentos/contrato").status_code == 200


def test_troca_leva_a_avaliacao_fipe_para_o_veiculo(dono):
    """A avaliação FIPE consultada na troca vai para o veículo que entra no estoque."""
    v = novo_veiculo(dono)
    troca = {
        "tipo": "moto",
        "marca": "Honda",
        "modelo": "Biz 125",
        "ano_modelo": 2019,
        "fipe_codigo": "811035-6",
        "fipe_valor": "9800.00",
        "fipe_referencia": "dezembro de 2026",
        "fipe_descricao": "Honda Biz 125 ES 2019",
        "fipe_chave": "moto:80:5000:2019-1",
    }
    venda = vender(
        dono,
        v["id"],
        [
            {"tipo": "entrada", "valor": "6900"},
            {"tipo": "troca", "valor": "8000", "troca": troca},
        ],
    )
    assert venda.status_code == 201, venda.text
    p = next(p for p in venda.json()["pagamentos"] if p["tipo"] == "troca")
    assert p["troca"]["fipe_valor"] == "9800.00"
    novo = dono.get(f"/veiculos/{p['veiculo_troca_id']}").json()
    assert novo["fipe_valor"] == "9800.00"
    assert novo["fipe_codigo"] == "811035-6"


def test_contrato_a_vista_nao_fala_em_entrada(dono):
    """QA: venda à vista (só recebimentos no ato): o contrato e o recibo dizem "À vista", não
    "Entrada" (que daria a entender um saldo a pagar)."""
    v = novo_veiculo(dono)
    venda = vender(dono, v["id"], [{"tipo": "entrada", "valor": "14900", "meio": "pix"}]).json()
    contrato = dono.get(f"/vendas/{venda['id']}/documentos/contrato").json()["valores"]
    assert contrato["forma_pagamento"] == "À vista (Pix): R$ 14.900,00"
    recibo = dono.get(f"/vendas/{venda['id']}/documentos/recibo").json()["valores"]
    assert recibo["forma_recibo"] == "À vista (Pix): R$ 14.900,00"
    assert recibo["valor_recibo"] == "R$ 14.900,00"


def test_modelo_da_biblioteca_sai_no_documento(dono):
    """O padrão da biblioteca vale para o documento; sem padrão, volta o provisório."""
    tipo = dono.get("/configuracoes/modelos/tipos/recibo").json()
    assert tipo["padrao_id"] is None and tipo["modelos"] == []
    r = dono.post(
        "/configuracoes/modelos",
        json={"tipo": "recibo", "nome": "Recibo {nao_existe}", "texto": "Recibo {nao_existe}"},
    )
    assert r.status_code == 422 and "{nao_existe}" in r.json()["detail"]
    r = dono.post(
        "/configuracoes/modelos",
        json={
            "tipo": "recibo",
            "nome": "Advogado",
            "texto": "RECIBO\nRecebi de {comprador} {valor_recibo}.",
            "padrao": True,
        },
    )
    assert r.status_code == 201, r.text
    v = novo_veiculo(dono)
    venda = vender(dono, v["id"], [{"tipo": "entrada", "valor": "14900"}]).json()
    doc = dono.get(f"/vendas/{venda['id']}/documentos/recibo").json()
    assert doc["modelo"].startswith("RECIBO") and doc["provisorio"] is False
    assert doc["modelo_nome"] == "Advogado"
    # voltar ao provisório
    dono.post("/configuracoes/modelos/tipos/recibo/provisorio")
    doc = dono.get(f"/vendas/{venda['id']}/documentos/recibo").json()
    assert doc["provisorio"] is True and doc["modelo_id"] is None


# ---------- caminho rápido e assistente


def test_caminho_rapido_forma_antiga_continua_valendo(dono, db):
    v = novo_veiculo(dono)
    r = dono.post(
        "/vendas",
        json={
            "veiculo_id": v["id"],
            "cliente_novo": {"nome": "Rápido"},
            "valor": "14900",
            "forma": "a_vista",
        },
    )
    assert r.status_code == 201
    (parte,) = r.json()["pagamentos"]
    assert parte["tipo"] == "entrada" and parte["valor"] == "14900.00" and parte["meio"] is None


def test_assistente_entende_a_troca():
    lido = interpretar(
        "vendi a cg placa abc1d23 pro joão por 15 mil, pegou uma Biz 125 2019 placa XYZ1A23 na "
        "troca avaliada em 8 mil, o resto à vista"
    )
    assert lido.intencao == "venda"
    assert lido.referencia["placa"] == "ABC1D23"
    assert lido.venda_dados["valor"] == Decimal("15000.00")
    assert lido.venda_dados["forma"] == FormaPagamento.a_vista
    troca = lido.venda_dados["troca"]
    assert (troca["marca"], troca["modelo"], troca["placa"]) == ("Honda", "Biz 125", "XYZ1A23")
    assert troca["valor"] == Decimal("8000.00") and troca["ano_modelo"] == 2019

    lido = interpretar("vendi a cg pro joão por 15 mil, teve troca")
    assert any("troca" in e for e in lido.erros) and "troca" not in lido.venda_dados


def test_assistente_registra_venda_com_troca(dono, db):
    novo_veiculo(dono)
    conversa = Conversa(dono)
    r = conversa.dizer(
        "vendi a cg placa abc1d23 pro joão por 14.900, pegou uma Biz 125 2019 placa XYZ1A23 na "
        "troca avaliada em 8 mil, o resto à vista, vendedor eu"
    )
    assert r["acao"] == "confirmar", r["resposta"]
    assert ficha(r)["troca"].startswith("Honda Biz 125 2019/2019, placa XYZ-1A23")
    r = conversa.dizer("sim")
    assert r["acao"] == "registrado", r["resposta"]
    assert "veículo da troca" in r["resposta"]
    venda = db.scalar(select(Venda))
    partes = db.scalars(select(VendaPagamento).order_by(VendaPagamento.ordem)).all()
    assert [(p.tipo.value, p.valor) for p in partes] == [
        ("troca", Decimal("8000.00")),
        ("entrada", Decimal("6900.00")),
    ]
    assert venda.lucro == Decimal("3400.00")
    biz = db.scalar(select(Veiculo).where(Veiculo.placa == "XYZ1A23"))
    assert biz.situacao == Situacao.compra and biz.valor_compra == Decimal("8000.00")


def test_assistente_vendedor_sem_permissao_de_troca(usuario_vendedor, dono, db):
    novo_veiculo(dono)
    r = Conversa(cliente_logado(usuario_vendedor)).dizer(
        "vendi a cg placa abc1d23 pro joão por 14.900 à vista, pegou uma Biz 125 2019 na troca "
        "avaliada em 8 mil"
    )
    assert r["acao"] == "nenhuma"
    assert "gerente ou ao dono" in r["resposta"] or any("gerente" in a for a in r["avisos"])
    assert db.scalar(select(Venda)) is None


# ---------- migração: vendas antigas ganham as partes


def _migracao():
    caminho = next(
        Path(__file__).parent.parent.glob("alembic/versions/*_0009_*.py"),
    )
    spec = importlib.util.spec_from_file_location("migracao_0009", caminho)
    modulo = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(modulo)
    return modulo


def test_migracao_monta_as_partes_das_vendas_antigas(db):
    dono = Usuario(nome="D", email="d@x.com", senha_hash="x", perfil=Perfil.dono)
    cliente = Cliente(nome="C")
    db.add_all([dono, cliente])
    db.flush()
    formas = [
        (FormaPagamento.a_vista, None, None, None),
        (FormaPagamento.financiado_banco, Decimal("5000"), "BV", None),
        (FormaPagamento.financiado_banco, None, None, None),
        (FormaPagamento.parcelado_loja, Decimal("1000"), None, (3, Decimal("3000"))),
    ]
    for i, (forma, entrada, banco, plano) in enumerate(formas):
        veiculo = Veiculo(
            tipo=TipoVeiculo.moto,
            marca="Honda",
            modelo=f"M{i}",
            valor_compra=Decimal("1000"),
            situacao=Situacao.vendido,
        )
        db.add(
            Venda(
                veiculo=veiculo,
                cliente=cliente,
                vendedor=dono,
                data_venda=hoje(),
                valor=Decimal("10000"),
                forma=forma,
                entrada=entrada,
                banco=banco,
                numero_parcelas=plano[0] if plano else None,
                valor_parcela=plano[1] if plano else None,
                primeiro_vencimento=hoje() + timedelta(days=30) if plano else None,
                valor_compra=Decimal("1000"),
                total_custos=Decimal("0"),
                lucro=Decimal("9000"),
            )
        )
    db.commit()
    assert db.scalar(select(VendaPagamento)) is None  # gravadas sem partes, como antes
    for comando in _migracao().PARTES_DAS_VENDAS_ANTIGAS:
        db.execute(text(comando))
    db.commit()
    por_venda: dict[int, list] = {}
    for p in db.scalars(
        select(VendaPagamento).order_by(VendaPagamento.venda_id, VendaPagamento.ordem)
    ):
        por_venda.setdefault(p.venda_id, []).append((p.tipo.value, p.valor, p.banco))
    for venda in db.scalars(select(Venda)):
        assert sum(v for _, v, _ in por_venda[venda.id]) == venda.valor
    assert list(por_venda.values()) == [
        [("entrada", Decimal("10000.00"), None)],
        [("entrada", Decimal("5000.00"), None), ("financiamento", Decimal("5000.00"), "BV")],
        [("financiamento", Decimal("10000.00"), None)],
        [("entrada", Decimal("1000.00"), None), ("parcelado_loja", Decimal("9000.00"), None)],
    ]


def test_comissao_por_valor_da_venda_com_troca(dono):
    fixo = criar_usuario(
        Perfil.vendedor,
        email="pct@teste.com",
        comissao_regra=RegraComissao.percentual_venda,
        comissao_valor=2,
    )
    v = novo_veiculo(dono)
    venda = vender(
        dono,
        v["id"],
        [{"tipo": "troca", "valor": "8000", "troca": BIZ}, {"tipo": "entrada", "valor": "6900"}],
        vendedor_id=fixo.id,
    ).json()
    assert venda["comissao"]["valor"] == "298.00"  # 2% de 14.900: a troca é forma de receber


# ---------- prévia (resumo antes de confirmar)


def test_previa_nao_grava_e_filtra_pelo_perfil(dono, vendedor, usuario_vendedor, db):
    v = novo_veiculo(dono)
    corpo = {
        "veiculo_id": v["id"],
        "cliente_novo": {"nome": "Sem Endereço"},
        "valor": "14500",
        "pagamentos": [
            {"tipo": "entrada", "valor": "4500", "meio": "pix"},
            {"tipo": "parcelado_loja", "valor": "10000", "numero_parcelas": 3},
        ],
    }
    r = vendedor.post("/vendas/previa", json=corpo)
    assert r.status_code == 422 and "CPF/CNPJ" in r.json()["detail"]  # parcelado sem CPF

    corpo["cliente_novo"]["cpf_cnpj"] = CPF
    r = vendedor.post("/vendas/previa", json=corpo)
    assert r.status_code == 200, r.text
    previa = r.json()
    assert previa["lucro"] is None and previa["imposto"] is None  # vendedor não vê custos
    assert previa["comissao"] is None  # nem a comissão (de valores, só a vitrine)
    assert previa["pagamentos"][1]["valor_parcela"] == "3333.34"
    assert previa["pagamentos"][1]["total_parcelado"] == "10000.02"
    assert any("Carnê de 3× R$ 3.333,34" in a for a in previa["acontece"])
    assert any("Transferência pelo comprador até" in a for a in previa["acontece"])
    assert any("sem endereço" in a for a in previa["avisos"])
    assert any("abaixo do anunciado" in a for a in previa["avisos"])

    r = dono.post("/vendas/previa", json={**corpo, "vendedor_id": usuario_vendedor.id})
    assert r.json()["lucro"] == "3000.00" and r.json()["comissao"] == "300.00"
    # com troca: a prévia descreve o veículo e avisa que ele entra no estoque
    corpo["pagamentos"][0] = {"tipo": "troca", "valor": "4500", "troca": BIZ}
    r = dono.post("/vendas/previa", json=corpo)
    assert r.status_code == 200, r.text
    assert r.json()["pagamentos"][0]["descricao"].startswith("Troca (Honda Biz 125 2019/2019")
    assert any("Biz 125 entra no estoque" in a for a in r.json()["acontece"])
    assert db.scalar(select(Veiculo).where(Veiculo.placa == "XYZ1A23")) is None
    assert db.scalar(select(Venda)) is None and db.scalar(select(Cliente)) is None
    assert dono.get(f"/veiculos/{v['id']}").json()["situacao"] == "a_venda"
