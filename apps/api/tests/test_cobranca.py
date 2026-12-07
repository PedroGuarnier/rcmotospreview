"""Cobrança: carnê no Asaas, webhook, conciliação, permissões e audit log.

Nenhum teste chama o Asaas de verdade: `asaas_falso` injeta um httpx.MockTransport.
"""

from datetime import timedelta
from decimal import Decimal

import pytest
from sqlalchemy import func, select

from app import asaas, cobranca
from app.config import obter_config
from app.models import (
    AuditLog,
    Cobranca,
    EventoCobranca,
    Parcela,
    Perfil,
    SituacaoParcela,
    StatusCobranca,
    Venda,
)
from app.tempo import hoje
from tests.asaas_falso import AsaasFalso, gerar_cpf
from tests.conftest import cliente_logado, criar_usuario, novo_veiculo

TOKEN = "token-do-webhook-de-teste"


@pytest.fixture
def asaas_falso(monkeypatch):
    falso = AsaasFalso()
    monkeypatch.setattr(obter_config(), "asaas_api_key", "chave-de-teste")
    asaas.usar_transporte(__import__("httpx").MockTransport(falso.responder))
    yield falso
    asaas.usar_transporte(None)


def venda_parcelada(api, placa="ABC1D23", cpf=gerar_cpf(123456789), parcelas=3, **extra):
    v = novo_veiculo(api, placa=placa)
    corpo = {
        "veiculo_id": v["id"],
        "cliente_novo": {
            "nome": "Cliente Teste RC Um",
            "telefone": "(86) 99999-0001",
            "cpf_cnpj": cpf,
        },
        "valor": "14500.00",
        "forma": "parcelado_loja",
        "entrada": "5500.00",
        "numero_parcelas": parcelas,
        "valor_parcela": f"{Decimal(9000) / parcelas:.2f}",
        "primeiro_vencimento": (hoje() + timedelta(days=10)).isoformat(),
        **extra,
    }
    r = api.post("/vendas", json=corpo)
    assert r.status_code == 201, r.text
    return r.json()


def venda_antiga_sem_cpf(api, db, monkeypatch, placa="ABC1D23") -> dict:
    """Venda parcelada sem CPF, como as registradas antes de o CPF passar a ser obrigatório
    no parcelado (venda nova): o carnê fica esperando os dados."""
    with monkeypatch.context() as m:
        m.setattr(cobranca, "criar_carne", lambda *a, **k: None)
        venda = venda_parcelada(api, placa=placa, cpf=gerar_cpf(424242))
    registro = db.get(Venda, venda["id"])
    registro.cliente.cpf_cnpj = None
    registro.cobranca.status = StatusCobranca.pendente_dados
    db.commit()
    return api.get(f"/vendas/{venda['id']}").json()


def eventos(db, venda_id) -> list[str]:
    return list(
        db.scalars(
            select(EventoCobranca.tipo)
            .where(EventoCobranca.venda_id == venda_id)
            .order_by(EventoCobranca.id)
        )
    )


# ---------- carnê


def test_venda_parcelada_cria_o_carne_no_asaas(dono, asaas_falso, db):
    venda = venda_parcelada(dono)
    assert venda["cobranca"]["status"] == "criada"
    assert venda["cobranca"]["parcelas"] == 3

    detalhe = dono.get(f"/cobranca/vendas/{venda['id']}").json()
    assert [p["numero"] for p in detalhe["parcelas"]] == [1, 2, 3]
    assert all(p["asaas_id"] and p["link_fatura"] for p in detalhe["parcelas"])
    assert detalhe["parcelas"][0]["vencimento"] == (hoje() + timedelta(days=10)).isoformat()
    assert detalhe["parcelas"][1]["vencimento"] > detalhe["parcelas"][0]["vencimento"]
    assert detalhe["total"] == "9000.00"

    # Um cliente e um parcelamento, com a referência do carnê em cada cobrança
    assert len(asaas_falso.clientes) == 1
    assert len(asaas_falso.parcelamentos) == 1
    parcelamento = next(iter(asaas_falso.parcelamentos.values()))
    assert parcelamento["installmentCount"] == 3
    assert parcelamento["value"] == 3000.0
    assert parcelamento["billingType"] == "UNDEFINED"
    carne = db.scalar(select(Cobranca).where(Cobranca.venda_id == venda["id"]))
    assert parcelamento["paymentExternalReference"] == carne.referencia
    cliente_asaas = next(iter(asaas_falso.clientes.values()))
    assert cliente_asaas["cpfCnpj"] == gerar_cpf(123456789)
    assert cliente_asaas["notificationDisabled"] is True  # quem avisa é a régua daqui
    # A chave vai no cabeçalho access_token, com User-Agent
    assert asaas_falso.cabecalhos[0]["access_token"] == "chave-de-teste"
    assert asaas_falso.cabecalhos[0]["user-agent"].startswith("RCMotosDigital")

    assert eventos(db, venda["id"]) == ["venda_parcelada", "cliente_asaas", "carne_criado"]


def test_cliente_ja_existente_no_asaas_e_reaproveitado(dono, asaas_falso):
    venda_parcelada(dono, placa="AAA1A11")
    venda_parcelada(dono, placa="BBB2B22")  # mesmo CPF: mesmo cliente aqui e no Asaas
    assert len(asaas_falso.clientes) == 1
    assert len(asaas_falso.parcelamentos) == 2


def test_parcelado_em_uma_vez_vira_cobranca_avulsa(dono, asaas_falso):
    venda = venda_parcelada(dono, parcelas=1)
    assert venda["cobranca"]["status"] == "criada"
    assert not asaas_falso.parcelamentos
    assert len(asaas_falso.cobrancas) == 1


def test_parcelado_sem_cpf_nao_grava(dono, asaas_falso, db):
    v = novo_veiculo(dono)
    r = dono.post(
        "/vendas",
        json={
            "veiculo_id": v["id"],
            "cliente_novo": {"nome": "Sem Documento"},
            "valor": "14500.00",
            "forma": "parcelado_loja",
            "entrada": "5500.00",
            "numero_parcelas": 3,
            "valor_parcela": "3000.00",
            "primeiro_vencimento": (hoje() + timedelta(days=10)).isoformat(),
        },
    )
    assert r.status_code == 422 and "CPF/CNPJ" in r.json()["detail"]
    assert db.scalar(select(Venda)) is None and asaas_falso.chamadas == []


def test_sem_cpf_a_venda_fica_e_o_carne_espera_os_dados(dono, asaas_falso, db, monkeypatch):
    venda = venda_antiga_sem_cpf(dono, db, monkeypatch)
    assert venda["cobranca"]["status"] == "pendente_dados"
    assert asaas_falso.chamadas == []  # nem tentou
    detalhe = dono.get(f"/cobranca/vendas/{venda['id']}").json()
    assert len(detalhe["parcelas"]) == 3  # as parcelas já existem aqui
    assert all(p["asaas_id"] is None for p in detalhe["parcelas"])

    resumo = dono.get("/cobranca/resumo").json()
    assert any(a["tipo"] == "carne" and "CPF" in a["texto"] for a in resumo["alertas"])

    r = dono.post(f"/cobranca/vendas/{venda['id']}/completar", json={"cpf_cnpj": "123"})
    assert r.status_code == 422
    r = dono.post(
        f"/cobranca/vendas/{venda['id']}/completar", json={"cpf_cnpj": gerar_cpf(987654321)}
    )
    assert r.status_code == 200, r.text
    assert r.json()["status"] == "criada"
    assert r.json()["cliente"]["cpf_cnpj"] == gerar_cpf(987654321)
    assert eventos(db, venda["id"])[-3:] == ["dados_completados", "cliente_asaas", "carne_criado"]


def test_falha_do_asaas_nao_perde_a_venda_e_da_para_tentar_de_novo(dono, asaas_falso, db):
    asaas_falso.falhar_criacao = True
    venda = venda_parcelada(dono)
    assert venda["cobranca"]["status"] == "erro"
    assert "instabilidade" in venda["cobranca"]["ultimo_erro"]
    # A venda está gravada e o veículo, vendido
    assert dono.get(f"/vendas/{venda['id']}").status_code == 200
    assert dono.get(f"/veiculos/{venda['veiculo']['id']}").json()["situacao"] == "vendido"
    assert "erro_integracao" in eventos(db, venda["id"])

    asaas_falso.falhar_criacao = False
    r = dono.post(f"/cobranca/vendas/{venda['id']}/criar")
    assert r.status_code == 200
    assert r.json()["status"] == "criada"
    assert len(asaas_falso.parcelamentos) == 1


def test_repetir_nao_duplica_o_carne(dono, asaas_falso, db):
    # O Asaas cria e a resposta se perde: a nova tentativa encontra o que já existe.
    asaas_falso.timeout_depois_de_criar = True
    venda = venda_parcelada(dono)
    assert venda["cobranca"]["status"] == "erro"
    assert len(asaas_falso.parcelamentos) == 1

    asaas_falso.timeout_depois_de_criar = False
    r = dono.post(f"/cobranca/vendas/{venda['id']}/criar")
    assert r.json()["status"] == "criada"
    assert len(asaas_falso.parcelamentos) == 1  # não criou outro
    assert all(p["asaas_id"] for p in r.json()["parcelas"])
    assert r.json()["asaas_parcelamento_id"] == "inst-1"

    # Carnê criado: chamar de novo não faz nada
    antes = len(asaas_falso.chamadas)
    dono.post(f"/cobranca/vendas/{venda['id']}/criar")
    cobranca.criar_carne(db, venda["id"])
    assert len(asaas_falso.chamadas) == antes
    assert asaas_falso.criacoes() == 1


def test_sem_asaas_configurado_a_venda_fica_com_erro_claro(dono):
    venda = venda_parcelada(dono)
    assert venda["cobranca"]["status"] == "erro"
    assert "ASAAS_API_KEY" in venda["cobranca"]["ultimo_erro"]


def test_agendador_tenta_de_novo_os_carnes_que_ficaram(dono, asaas_falso, db):
    asaas_falso.falhar_criacao = True
    venda = venda_parcelada(dono)
    asaas_falso.falhar_criacao = False
    assert cobranca.criar_carnes_pendentes(db) == 1
    db.expire_all()
    carne = db.scalar(select(Cobranca).where(Cobranca.venda_id == venda["id"]))
    assert carne.status == StatusCobranca.criada


def test_venda_a_vista_nao_cria_cobranca(dono, asaas_falso):
    v = novo_veiculo(dono)
    r = dono.post(
        "/vendas",
        json={
            "veiculo_id": v["id"],
            "cliente_novo": {"nome": "Cliente Teste RC"},
            "valor": "14500",
            "forma": "a_vista",
        },
    )
    assert r.json()["cobranca"] is None
    assert asaas_falso.chamadas == []


def test_cancelar_a_venda_cancela_as_cobrancas_no_asaas(dono, asaas_falso):
    venda = venda_parcelada(dono)
    r = dono.post(f"/vendas/{venda['id']}/cancelar", json={"motivo": "Desistiu"})
    assert r.status_code == 200
    assert r.json()["cobranca"]["status"] == "cancelada"
    assert all(c["deleted"] for c in asaas_falso.cobrancas.values())
    situacoes = {
        p["situacao"] for p in dono.get(f"/cobranca/vendas/{venda['id']}").json()["parcelas"]
    }
    assert situacoes == {"cancelada"}


def test_venda_com_parcela_paga_nao_e_cancelada(dono, asaas_falso):
    venda = venda_parcelada(dono)
    pagamento = asaas_falso.pagar(asaas_falso.da_parcela(1)["id"])
    webhook(dono, "evt_pago", "PAYMENT_RECEIVED", pagamento)
    r = dono.post(f"/vendas/{venda['id']}/cancelar", json={"motivo": "Desistiu"})
    assert r.status_code == 409
    assert "Estorne no Asaas" in r.json()["detail"]


# ---------- webhook


def webhook(api, evento_id, tipo, pagamento, token=TOKEN):
    return api.post(
        "/webhooks/asaas",
        json={
            "id": evento_id,
            "event": tipo,
            "dateCreated": "2026-11-30 10:00:00",
            "payment": pagamento,
        },
        headers={"asaas-access-token": token} if token is not None else {},
    )


def test_webhook_recusa_token_errado_ou_ausente(anonimo, dono, asaas_falso, db):
    venda_parcelada(dono)
    pagamento = asaas_falso.da_parcela(1)
    assert (
        webhook(anonimo, "evt_1", "PAYMENT_RECEIVED", pagamento, token="errado").status_code == 401
    )
    assert webhook(anonimo, "evt_1", "PAYMENT_RECEIVED", pagamento, token=None).status_code == 401
    assert (
        db.scalar(
            select(func.count()).select_from(EventoCobranca).where(EventoCobranca.tipo == "webhook")
        )
        == 0
    )


def test_webhook_sem_token_configurado_recusa_tudo(anonimo, monkeypatch):
    monkeypatch.setattr(obter_config(), "asaas_webhook_token", "")
    r = anonimo.post(
        "/webhooks/asaas",
        json={"id": "x", "event": "PAYMENT_RECEIVED"},
        headers={"asaas-access-token": ""},
    )
    assert r.status_code == 401


def test_webhook_de_pagamento_da_baixa_e_repetido_e_ignorado(anonimo, dono, asaas_falso, db):
    venda = venda_parcelada(dono)
    pagamento = asaas_falso.pagar(asaas_falso.da_parcela(1)["id"], dia="2026-11-29")

    r = webhook(
        anonimo, "evt_05b708f961d739ea7eba7e4db318f621&368604920", "PAYMENT_RECEIVED", pagamento
    )
    assert r.status_code == 200
    assert r.json()["resultado"] == "ok"
    parcela = dono.get(f"/cobranca/vendas/{venda['id']}").json()["parcelas"][0]
    assert parcela["situacao"] == "paga"
    assert parcela["valor_pago"] == "3000.00"
    assert parcela["pago_em"] == "2026-11-29"
    assert parcela["asaas_status"] == "RECEIVED"

    # O Asaas entrega o mesmo evento de novo: reconhecido pelo id e ignorado
    r = webhook(
        anonimo, "evt_05b708f961d739ea7eba7e4db318f621&368604920", "PAYMENT_RECEIVED", pagamento
    )
    assert r.status_code == 200
    assert r.json()["resultado"] == "duplicado"
    tipos = eventos(db, venda["id"])
    assert tipos.count("webhook") == 1
    assert tipos.count("pagamento") == 1
    bruto = db.scalar(select(EventoCobranca).where(EventoCobranca.tipo == "webhook"))
    assert bruto.dados["payment"]["id"] == pagamento["id"]  # corpo bruto guardado
    assert bruto.origem == "asaas"


def test_webhook_fora_de_ordem_nao_despaga_e_estorno_reabre(anonimo, dono, asaas_falso):
    venda = venda_parcelada(dono)
    cob = asaas_falso.da_parcela(1)
    webhook(
        anonimo,
        "evt_a",
        "PAYMENT_RECEIVED",
        {**cob, "status": "RECEIVED", "paymentDate": "2026-11-30"},
    )
    # Um OVERDUE antigo chega atrasado: continua paga
    webhook(anonimo, "evt_b", "PAYMENT_OVERDUE", {**cob, "status": "OVERDUE"})
    assert dono.get(f"/cobranca/vendas/{venda['id']}").json()["parcelas"][0]["situacao"] == "paga"
    webhook(anonimo, "evt_c", "PAYMENT_REFUNDED", {**cob, "status": "REFUNDED"})
    assert (
        dono.get(f"/cobranca/vendas/{venda['id']}").json()["parcelas"][0]["situacao"] == "estornada"
    )


def test_webhook_de_vencimento_e_de_remocao(anonimo, dono, asaas_falso):
    venda = venda_parcelada(dono)
    webhook(anonimo, "evt_v", "PAYMENT_OVERDUE", {**asaas_falso.da_parcela(2), "status": "OVERDUE"})
    webhook(anonimo, "evt_r", "PAYMENT_DELETED", {**asaas_falso.da_parcela(3), "deleted": True})
    parcelas = dono.get(f"/cobranca/vendas/{venda['id']}").json()["parcelas"]
    assert [p["situacao"] for p in parcelas] == ["aberta", "vencida", "cancelada"]


def test_webhook_de_cobranca_desconhecida_fica_registrado(anonimo, db):
    r = webhook(anonimo, "evt_x", "PAYMENT_CREATED", {"id": "pay_nao_existe", "status": "PENDING"})
    assert r.json()["resultado"] == "ignorado"
    assert db.scalar(select(func.count()).select_from(EventoCobranca)) == 1


# ---------- conciliação


def test_conciliacao_corrige_o_que_o_webhook_perdeu(dono, asaas_falso, db):
    venda = venda_parcelada(dono)
    asaas_falso.pagar(asaas_falso.da_parcela(1)["id"], status="CONFIRMED")
    asaas_falso.da_parcela(2)["status"] = "OVERDUE"
    asaas_falso.da_parcela(3)["deleted"] = True  # some da listagem

    r = dono.post("/cobranca/conciliar")
    assert r.status_code == 200
    assert r.json() == {"carnes": 1, "corrigidas": 3, "erros": []}
    parcelas = dono.get(f"/cobranca/vendas/{venda['id']}").json()["parcelas"]
    assert [p["situacao"] for p in parcelas] == ["paga", "vencida", "cancelada"]
    assert parcelas[0]["asaas_status_texto"] == "Confirmada (saldo a liberar)"
    origens = db.scalars(
        select(EventoCobranca.origem).where(EventoCobranca.tipo == "pagamento")
    ).all()
    assert origens == ["conciliacao"]

    # Nada mudou: conciliar de novo não corrige nada
    assert dono.post("/cobranca/conciliar").json()["corrigidas"] == 0


def test_conciliacao_desfaz_pagamento_que_o_asaas_nao_confirma(dono, asaas_falso, db):
    venda = venda_parcelada(dono)
    parcela = db.scalar(select(Parcela).where(Parcela.venda_id == venda["id"], Parcela.numero == 1))
    parcela.situacao = SituacaoParcela.paga  # estado local errado
    db.commit()
    assert dono.post(f"/cobranca/vendas/{venda['id']}/conciliar").json()["corrigidas"] == 1
    db.refresh(parcela)
    assert parcela.situacao == SituacaoParcela.aberta


# ---------- telas: inadimplência, resumo, financeiro, ações


def test_inadimplencia_resumo_e_financeiro(dono, asaas_falso, db):
    venda = venda_parcelada(dono)
    # Volta os vencimentos: parcela 1 venceu há 8 dias, parcela 2 vence hoje
    parcelas = db.scalars(
        select(Parcela).where(Parcela.venda_id == venda["id"]).order_by(Parcela.numero)
    ).all()
    parcelas[0].vencimento = hoje() - timedelta(days=8)
    parcelas[1].vencimento = hoje()
    db.commit()

    inad = dono.get("/cobranca/inadimplencia").json()
    assert len(inad["devedores"]) == 1
    devedor = inad["devedores"][0]
    assert devedor["dias_atraso"] == 8
    assert devedor["valor_atrasado"] == "3000.00"
    assert devedor["cliente"]["nome"] == "Cliente Teste RC Um"
    assert inad["total_atrasado"] == "3000.00"

    resumo = dono.get("/cobranca/resumo").json()
    assert [p["numero"] for p in resumo["vencem_hoje"]] == [2]
    assert resumo["valor_vence_hoje"] == "3000.00"
    assert resumo["em_atraso_clientes"] == 1

    fin = dono.get("/cobranca/financeiro").json()
    assert fin["em_atraso_total"] == "3000.00"
    assert Decimal(fin["a_receber_total"]) >= Decimal("3000.00")  # a de hoje, pelo menos
    assert fin["recebido_total"] == "0.00"

    pagamento = asaas_falso.pagar(parcelas[1].asaas_id, dia=hoje().isoformat())
    webhook(dono, "evt_hoje", "PAYMENT_RECEIVED", pagamento)
    fin = dono.get("/cobranca/financeiro").json()
    assert fin["recebido_total"] == "3000.00"
    assert fin["recebido"][0]["conciliado"] is True
    assert dono.get("/cobranca/resumo").json()["vencem_hoje"] == []


def test_acoes_na_parcela_registram_evento_e_audit_log(dono, asaas_falso, db):
    venda = venda_parcelada(dono)
    detalhe = dono.get(f"/cobranca/vendas/{venda['id']}").json()
    pid = detalhe["parcelas"][0]["id"]

    r = dono.post(
        f"/cobranca/parcelas/{pid}/promessa", json={"ate": (hoje() - timedelta(days=1)).isoformat()}
    )
    assert r.status_code == 422
    r = dono.post(
        f"/cobranca/parcelas/{pid}/promessa",
        json={"ate": (hoje() + timedelta(days=5)).isoformat(), "obs": "Recebe na sexta"},
    )
    assert r.status_code == 200
    assert r.json()["parcelas"][0]["promessa_ate"] == (hoje() + timedelta(days=5)).isoformat()
    assert dono.post(
        f"/cobranca/parcelas/{pid}/contestacao", json={"motivo": "Diz que pagou"}
    ).json()["parcelas"][0]["contestada"]
    assert dono.post(
        f"/cobranca/vendas/{venda['id']}/pausar", json={"motivo": "Dono conversando"}
    ).json()["regua_pausada"]
    assert not dono.post(f"/cobranca/vendas/{venda['id']}/retomar").json()["regua_pausada"]
    cliente_id = detalhe["cliente"]["id"]
    assert dono.post(f"/cobranca/clientes/{cliente_id}/optout", json={"ativo": True}).json()[
        "cobranca_optout"
    ]

    pix = dono.get(f"/cobranca/parcelas/{pid}/pix").json()
    assert pix["copia_e_cola"].startswith("00020126PIX-")
    reenvio = dono.post(f"/cobranca/parcelas/{pid}/reenviar").json()
    assert reenvio["status"] == "registrado"
    assert pix["copia_e_cola"] in reenvio["texto"]

    tipos = eventos(db, venda["id"])
    for tipo in ("promessa", "contestacao", "regua_pausada", "regua_retomada", "reenvio"):
        assert tipo in tipos
    # Audit log das alterações de negócio feitas pelo ORM, com quem fez
    audit = db.scalars(
        select(AuditLog).where(
            AuditLog.entidade.in_(["parcela", "cobranca", "cliente"]), AuditLog.acao == "alterou"
        )
    ).all()
    mudancas = {chave for a in audit for chave in (a.alteracoes or {})}
    assert {"promessa_ate", "contestada", "regua_pausada", "cobranca_optout"} <= mudancas
    assert all(a.usuario_nome == "Dono" for a in audit if "promessa_ate" in (a.alteracoes or {}))


# ---------- permissões


def test_permissoes_da_cobranca(dono, financeiro, gerente, vendedor, asaas_falso):
    venda = venda_parcelada(dono)
    pid = dono.get(f"/cobranca/vendas/{venda['id']}").json()["parcelas"][0]["id"]
    for rota in (
        f"/cobranca/vendas/{venda['id']}",
        "/cobranca/inadimplencia",
        "/cobranca/resumo",
        "/cobranca/financeiro",
    ):
        assert vendedor.get(rota).status_code == 403
        assert financeiro.get(rota).status_code == 200
        assert gerente.get(rota).status_code == 200
    promessa = {"ate": (hoje() + timedelta(days=3)).isoformat()}
    assert vendedor.post(f"/cobranca/parcelas/{pid}/promessa", json=promessa).status_code == 403
    assert financeiro.post(f"/cobranca/parcelas/{pid}/promessa", json=promessa).status_code == 200
    # Régua: o financeiro vê, só o dono altera
    assert financeiro.get("/cobranca/regua").status_code == 200
    horario = {"dias_semana": [0, 1, 2, 3, 4], "hora_inicio": 8, "hora_fim": 17}
    assert financeiro.put("/cobranca/regua/horario", json=horario).status_code == 403
    assert gerente.put("/cobranca/regua/horario", json=horario).status_code == 403
    assert dono.put("/cobranca/regua/horario", json=horario).status_code == 200
    # O vendedor vê a situação do carnê da própria venda, sem os detalhes
    permissoes = vendedor.get("/auth/eu").json()["permissoes"]
    assert "cobranca.ver" not in permissoes
    assert "cobranca.ver" in financeiro.get("/auth/eu").json()["permissoes"]


def test_financeiro_completa_os_dados_e_cria(financeiro, dono, asaas_falso, db, monkeypatch):
    venda = venda_antiga_sem_cpf(dono, db, monkeypatch)
    r = financeiro.post(
        f"/cobranca/vendas/{venda['id']}/completar", json={"cpf_cnpj": gerar_cpf(111222333)}
    )
    assert r.status_code == 200
    assert r.json()["status"] == "criada"


def test_cpf_de_outro_cliente_e_recusado(dono, asaas_falso, db, monkeypatch):
    venda_parcelada(dono, placa="AAA1A11", cpf=gerar_cpf(555))
    venda = venda_antiga_sem_cpf(dono, db, monkeypatch, placa="BBB2B22")
    r = dono.post(f"/cobranca/vendas/{venda['id']}/completar", json={"cpf_cnpj": gerar_cpf(555)})
    assert r.status_code == 409


def test_vendedor_ve_o_carne_so_na_confirmacao(dono, usuario_vendedor, asaas_falso):
    api = cliente_logado(usuario_vendedor)
    v = novo_veiculo(dono)
    r = api.post(
        "/vendas",
        json={
            "veiculo_id": v["id"],
            "cliente_novo": {"nome": "Cliente Teste RC", "cpf_cnpj": gerar_cpf(31337)},
            "valor": "3000",
            "forma": "parcelado_loja",
            "numero_parcelas": 2,
            "valor_parcela": "1500",
            "primeiro_vencimento": (hoje() + timedelta(days=30)).isoformat(),
        },
    )
    assert r.status_code == 201, r.text
    # na confirmação ele vê o carnê criado; depois não acompanha a venda (07/12/2026)
    assert r.json()["cobranca"]["status"] == "criada"
    assert api.get(f"/vendas/{r.json()['id']}").status_code == 404
    assert api.get(f"/cobranca/vendas/{r.json()['id']}").status_code == 403


def test_gerente_tambem_gere_a_cobranca(asaas_falso):
    dono_api = cliente_logado(criar_usuario(Perfil.dono))
    gerente_api = cliente_logado(criar_usuario(Perfil.gerente))
    venda = venda_parcelada(dono_api)
    assert gerente_api.post(f"/cobranca/vendas/{venda['id']}/pausar", json={}).status_code == 200
