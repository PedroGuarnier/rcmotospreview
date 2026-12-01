"""Juros, multa e desconto (configuração e fotografia no carnê) e renegociação (acordos).

Nenhum teste chama o Asaas de verdade: `asaas_falso` injeta um httpx.MockTransport.
"""

from datetime import timedelta
from decimal import Decimal

import httpx
import pytest
from sqlalchemy import select

from app import acordos, asaas, cobranca, regua, schemas
from app.acordos import ErroAcordo
from app.cobranca import somar_meses
from app.models import (
    Acordo,
    AuditLog,
    AvisoLinha,
    Cobranca,
    EventoCobranca,
    Parcela,
    SituacaoParcela,
    StatusAcordo,
)
from app.tempo import hoje
from tests.test_cobranca import asaas_falso, eventos, venda_parcelada, webhook  # noqa: F401

ENCARGOS = {"multa_percentual": "2", "juros_mes_percentual": "1"}
TODOS_OS_DIAS = {"dias_semana": [0, 1, 2, 3, 4, 5, 6], "hora_inicio": 9, "hora_fim": 18}
PROPOSTA = {"entrada": "1500.00", "parcelas": 3, "desconto": "50.00"}


def atrasar(db, falso, venda_id: int, dias_por_numero: dict[int, int]) -> None:
    """Faz as parcelas vencerem há N dias, aqui e no Asaas falso."""
    for numero, dias in dias_por_numero.items():
        p = db.scalar(select(Parcela).where(Parcela.venda_id == venda_id, Parcela.numero == numero))
        p.vencimento = hoje() - timedelta(days=dias)
        p.situacao = SituacaoParcela.vencida
        p.asaas_status = "OVERDUE"
        falso.cobrancas[p.asaas_id].update(status="OVERDUE", dueDate=p.vencimento.isoformat())
    db.commit()


@pytest.fixture
def em_atraso(dono, asaas_falso, db):  # noqa: F811
    """Carnê 3× R$ 3.000 com multa 2% e juros 1% a.m.; parcela 1 vencida há 40 dias e a 2 há
    10. Juros e multa estimados: 100,00 + 70,00."""
    assert dono.put("/cobranca/encargos", json=ENCARGOS).status_code == 200
    venda = venda_parcelada(dono)
    atrasar(db, asaas_falso, venda["id"], {1: 40, 2: 10})
    return venda


def originais(db, venda_id) -> list[Parcela]:
    db.expire_all()
    return list(
        db.scalars(
            select(Parcela)
            .where(Parcela.venda_id == venda_id, Parcela.acordo_id.is_(None))
            .order_by(Parcela.numero)
        )
    )


def do_acordo(db, acordo_id) -> list[Parcela]:
    db.expire_all()
    return list(
        db.scalars(
            select(Parcela).where(Parcela.acordo_id == acordo_id).order_by(Parcela.acordo_numero)
        )
    )


def aceitar(api, acordo_id, **extra):
    corpo = {"canal": "whatsapp", "resposta": "ACEITO", "obs": "Respondeu pelo WhatsApp da loja."}
    return api.post(f"/cobranca/acordos/{acordo_id}/aceite", json={**corpo, **extra})


# ---------- juros, multa e desconto


@pytest.mark.parametrize(
    "corpo",
    [
        {"multa_percentual": "2.5"},  # CDC: multa de no máximo 2%
        {"juros_mes_percentual": "1.5"},
        {"desconto_tipo": "percentual", "desconto_valor": "25"},
        {"desconto_tipo": "fixo", "desconto_valor": "2500"},
        {"desconto_tipo": "percentual"},  # sem valor
        {"desconto_tipo": "fixo", "desconto_valor": "50", "desconto_dias": 45},
        {"multa_percentual": "0"},
    ],
)
def test_limites_dos_encargos(dono, corpo):
    r = dono.put("/cobranca/encargos", json=corpo)
    assert r.status_code == 422, r.text


def test_encargos_so_o_dono_altera_e_vazio_nao_envia(dono, financeiro):
    assert dono.get("/cobranca/encargos").json() == {
        "multa_percentual": None,
        "juros_mes_percentual": None,
        "desconto_tipo": None,
        "desconto_valor": None,
        "desconto_dias": None,
    }
    assert financeiro.put("/cobranca/encargos", json=ENCARGOS).status_code == 403
    assert financeiro.get("/cobranca/encargos").status_code == 200
    r = dono.put(
        "/cobranca/encargos",
        json={**ENCARGOS, "desconto_tipo": "percentual", "desconto_valor": "5"},
    )
    assert r.status_code == 200, r.text
    assert r.json()["desconto_dias"] == 0  # padrão: até o vencimento
    assert dono.put("/cobranca/encargos", json={}).json()["multa_percentual"] is None


def test_sem_encargos_nada_vai_ao_asaas(dono, asaas_falso):  # noqa: F811
    venda_parcelada(dono)
    parcelamento = next(iter(asaas_falso.parcelamentos.values()))
    assert not {"fine", "interest", "discount"} & parcelamento.keys()


def test_encargos_vao_ao_asaas_e_ficam_fotografados_no_carne(dono, asaas_falso, db):  # noqa: F811
    r = dono.put(
        "/cobranca/encargos",
        json={
            **ENCARGOS,
            "desconto_tipo": "percentual",
            "desconto_valor": "5",
            "desconto_dias": 3,
        },
    )
    assert r.status_code == 200, r.text
    venda = venda_parcelada(dono, placa="AAA1A11")
    parcelamento = next(iter(asaas_falso.parcelamentos.values()))
    # Formato da documentação do Asaas (fine/interest/discount)
    assert parcelamento["fine"] == {"value": 2.0, "type": "PERCENTAGE"}
    assert parcelamento["interest"] == {"value": 1.0}
    assert parcelamento["discount"] == {"value": 5.0, "dueDateLimitDays": 3, "type": "PERCENTAGE"}
    detalhe = dono.get(f"/cobranca/vendas/{venda['id']}").json()
    assert detalhe["encargos"]["descricao"] == "multa de 2% e juros de 1% ao mês"
    assert detalhe["encargos"]["desconto_dias"] == 3
    evento = db.scalar(
        select(EventoCobranca.resumo).where(
            EventoCobranca.venda_id == venda["id"], EventoCobranca.tipo == "venda_parcelada"
        )
    )
    assert "multa de 2% e juros de 1% ao mês" in evento

    # Mudar a configuração não altera o carnê já criado; o próximo usa a nova
    dono.put("/cobranca/encargos", json={"multa_percentual": "1"})
    assert dono.get(f"/cobranca/vendas/{venda['id']}").json()["encargos"]["multa_percentual"] == (
        "2.00"
    )
    carne = db.scalar(select(Cobranca).where(Cobranca.venda_id == venda["id"]))
    assert carne.juros_mes_percentual == Decimal("1.00")
    outra = venda_parcelada(dono, placa="BBB2B22", parcelas=1)  # 1× = cobrança avulsa
    avulsa = [c for c in asaas_falso.cobrancas.values() if c["installment"] is None][0]
    assert avulsa["fine"]["value"] == 1.0
    assert avulsa["interest"]["value"] == 0  # juros e desconto vazios: não foram enviados
    assert dono.get(f"/cobranca/vendas/{outra['id']}").json()["encargos"]["descricao"] == (
        "multa de 1%"
    )


def test_desconto_fixo_maior_que_a_parcela_nao_entra(dono, asaas_falso, db):  # noqa: F811
    dono.put("/cobranca/encargos", json={"desconto_tipo": "fixo", "desconto_valor": "2000"})
    venda = venda_parcelada(dono, parcelas=6)  # parcelas de 1.500
    assert "discount" not in next(iter(asaas_falso.parcelamentos.values()))
    assert any("desconto fixo" in r for r in eventos_resumos(db, venda["id"]))


def eventos_resumos(db, venda_id) -> list[str]:
    return list(
        db.scalars(select(EventoCobranca.resumo).where(EventoCobranca.venda_id == venda_id))
    )


def test_valor_atualizado_e_o_do_asaas(dono, asaas_falso, db):  # noqa: F811
    dono.put("/cobranca/encargos", json=ENCARGOS)
    dono.put("/cobranca/regua/horario", json=TODOS_OS_DIAS)
    venda = venda_parcelada(dono)
    atrasar(db, asaas_falso, venda["id"], {1: 5})
    p1 = originais(db, venda["id"])[0]

    # Sem o número do Asaas: não calcula, avisa que os encargos entram no pagamento
    assert regua.valor_atualizado(p1, hoje()) == (
        "R$ 3.000,00 + multa de 2% e juros de 1% ao mês (calculados no pagamento)"
    )
    assert (
        dono.get(f"/cobranca/vendas/{venda['id']}").json()["parcelas"][0]["valor_atualizado"]
        is None
    )

    asaas_falso.vencer(p1.asaas_id, juros_e_multa=65.0)
    r = dono.post(f"/cobranca/vendas/{venda['id']}/conciliar")
    assert r.json()["corrigidas"] == 0  # juros do dia não viram "mudança" no histórico
    parcela = dono.get(f"/cobranca/vendas/{venda['id']}").json()["parcelas"][0]
    assert parcela["valor_encargos"] == "65.00"
    assert parcela["valor_atualizado"] == "3065.00"
    p1 = originais(db, venda["id"])[0]
    assert regua.valor_atualizado(p1, hoje()) == "R$ 3.065,00 (com multa e juros)"
    # A 2ª via usa o valor do Asaas
    texto = dono.post(f"/cobranca/parcelas/{p1.id}/reenviar").json()["texto"]
    assert "R$ 3.065,00 (com multa e juros)" in texto

    # Paga: o valor atualizado some
    webhook(dono, "evt-1", "PAYMENT_RECEIVED", asaas_falso.pagar(p1.asaas_id))
    assert (
        dono.get(f"/cobranca/vendas/{venda['id']}").json()["parcelas"][0]["valor_atualizado"]
        is None
    )


# ---------- política e simulação


def test_politica_so_o_dono_altera(dono, financeiro):
    padrao = dono.get("/cobranca/politica-acordo").json()
    assert padrao == {
        "max_parcelas": 6,
        "divisao": "mensal",
        "desconto_max_encargos": "50.00",
        "entrada_minima": "20.00",
        "intervalo_meses": 6,
        "dias_quebra": 3,
    }
    assert financeiro.put("/cobranca/politica-acordo", json=padrao).status_code == 403
    assert dono.put("/cobranca/politica-acordo", json={**padrao, "max_parcelas": 40}).status_code
    nova = {**padrao, "max_parcelas": 10, "divisao": "fim_do_carne"}
    assert dono.put("/cobranca/politica-acordo", json=nova).json()["max_parcelas"] == 10


def test_simulacao_dentro_da_alcada(em_atraso, financeiro):
    venda = em_atraso
    r = financeiro.post(f"/cobranca/vendas/{venda['id']}/acordos/simular", json=PROPOSTA)
    assert r.status_code == 200, r.text
    s = r.json()
    assert [p["rotulo"] for p in s["parcelas"]] == ["Parcela 1/3", "Parcela 2/3"]
    assert s["principal"] == "6000.00"
    assert [p["encargos"] for p in s["parcelas"]] == ["100.00", "70.00"]
    assert s["encargos_origem"] == "estimado"  # o Asaas ainda não informou
    assert s["total"] == "6120.00"  # 6.000 + 170 − 50
    assert s["dentro_alcada"] is True and s["motivos"] == []
    assert s["limites"]["desconto_maximo"] == "85.00"  # 50% dos juros e multa
    assert s["limites"]["entrada_minima"] == "1224.00"  # 20% do total
    pagamentos = s["pagamentos"]
    assert [p["valor"] for p in pagamentos] == ["1500.00", "1540.00", "1540.00", "1540.00"]
    assert pagamentos[0]["entrada"] is True
    assert pagamentos[0]["vencimento"] == (hoje() + timedelta(days=2)).isoformat()
    assert pagamentos[1]["vencimento"] == somar_meses(hoje() + timedelta(days=2), 1).isoformat()
    assert sum(Decimal(p["valor"]) for p in pagamentos) == Decimal(s["total"])


def test_simulacao_fora_da_alcada_diz_por_que(em_atraso, financeiro):
    venda = em_atraso
    r = financeiro.post(
        f"/cobranca/vendas/{venda['id']}/acordos/simular",
        json={"entrada": "1000", "parcelas": 8, "desconto": "100"},
    )
    s = r.json()
    assert s["dentro_alcada"] is False
    assert len(s["motivos"]) == 3
    assert "8 parcelas" in s["motivos"][0]
    assert "Desconto de R$ 100,00" in s["motivos"][1]
    assert "Entrada de R$ 1.000,00" in s["motivos"][2]


def test_desconto_so_sobre_juros_e_multa(em_atraso, financeiro, asaas_falso, db):  # noqa: F811
    venda = em_atraso
    r = financeiro.post(
        f"/cobranca/vendas/{venda['id']}/acordos/simular",
        json={"entrada": "2000", "parcelas": 2, "desconto": "170.01"},
    )
    assert r.status_code == 422
    assert "só pode ser sobre juros e multa" in r.json()["detail"]
    # Com o número do Asaas, o simulador usa ele
    for p in originais(db, venda["id"])[:2]:
        asaas_falso.vencer(p.asaas_id, juros_e_multa=30.0)
    financeiro.post(f"/cobranca/vendas/{venda['id']}/conciliar")
    s = financeiro.post(
        f"/cobranca/vendas/{venda['id']}/acordos/simular",
        json={"entrada": "2000", "parcelas": 2, "desconto": "60"},
    ).json()
    assert s["encargos"] == "60.00" and s["encargos_origem"] == "asaas"
    assert s["total"] == "6000.00"  # desconto total dos juros: o principal fica inteiro
    assert s["dentro_alcada"] is False  # mas 100% de desconto está fora da política (50%)


def test_regras_duras_da_simulacao(em_atraso, financeiro, db):
    venda = em_atraso
    url = f"/cobranca/vendas/{venda['id']}/acordos/simular"
    # Entrada maior que o total; parcela abaixo de R$ 5; à vista; parcela já paga
    assert financeiro.post(url, json={"entrada": "9000", "parcelas": 1}).status_code == 422
    assert financeiro.post(url, json={"entrada": "6160", "parcelas": 3}).status_code == 422
    a_vista = financeiro.post(url, json={"parcelas": 0, "desconto": "85"}).json()
    assert a_vista["entrada"] == a_vista["total"] == "6085.00"
    assert a_vista["dentro_alcada"] is True
    terceira = originais(db, venda["id"])[2]
    r = financeiro.post(url, json={"entrada": "1000", "parcelas": 2, "parcela_ids": [terceira.id]})
    assert r.status_code == 200  # parcela a vencer pode entrar se escolhida
    assert r.json()["principal"] == "3000.00"
    r = financeiro.post(url, json={**PROPOSTA, "vencimento_entrada": "2020-01-01"})
    assert r.status_code == 422


def test_divisao_depois_do_carne(em_atraso, dono, financeiro, db):
    venda = em_atraso
    politica = dono.get("/cobranca/politica-acordo").json()
    dono.put("/cobranca/politica-acordo", json={**politica, "divisao": "fim_do_carne"})
    s = financeiro.post(f"/cobranca/vendas/{venda['id']}/acordos/simular", json=PROPOSTA).json()
    ultima = originais(db, venda["id"])[2].vencimento
    assert s["primeiro_vencimento"] == somar_meses(ultima, 1).isoformat()
    # Antecipar é permitido; atrasar além do padrão sai da alçada
    depois = somar_meses(ultima, 3).isoformat()
    s = financeiro.post(
        f"/cobranca/vendas/{venda['id']}/acordos/simular",
        json={**PROPOSTA, "primeiro_vencimento": depois},
    ).json()
    assert any("Primeira parcela" in m for m in s["motivos"])


# ---------- registrar, aceite e efetivação


def test_acordo_dentro_da_alcada_so_vale_com_aceite(em_atraso, financeiro, asaas_falso, db):  # noqa: F811
    venda = em_atraso
    r = financeiro.post(f"/cobranca/vendas/{venda['id']}/acordos", json=PROPOSTA)
    assert r.status_code == 201, r.text
    acordo = r.json()
    assert acordo["status"] == "aguardando_aceite"
    assert acordo["criado_por"] == "Financeiro"
    inad = financeiro.get("/cobranca/inadimplencia").json()
    assert inad["devedores"][0]["acordo_status"] == "aguardando_aceite"
    # Outro acordo na mesma venda: recusado enquanto este estiver em andamento
    r = financeiro.post(f"/cobranca/vendas/{venda['id']}/acordos", json=PROPOSTA)
    assert r.status_code == 409

    # Em negociação: a régua das parcelas que entram no acordo pausa
    p1, p2, p3 = originais(db, venda["id"])
    assert regua.motivo_pausa(p1, hoje(), regua.AcaoEtapa.mensagem) == (
        f"em negociação (acordo nº {acordo['id']})"
    )
    assert regua.motivo_pausa(p3, hoje(), regua.AcaoEtapa.mensagem) is None

    # Sem "ACEITO", nada feito
    r = aceitar(financeiro, acordo["id"], resposta="vou pensar")
    assert r.status_code == 422
    assert asaas_falso.cobrancas[p1.asaas_id]["deleted"] is False
    criacoes_antes = asaas_falso.criacoes()

    r = aceitar(financeiro, acordo["id"], resposta=" Aceito! ")
    assert r.status_code == 200, r.text
    acordo = r.json()
    assert acordo["status"] == "ativo"
    assert acordo["aceite_canal"] == "whatsapp"
    assert "Respondeu pelo WhatsApp" in acordo["aceite_texto"]
    # No Asaas: originais em atraso canceladas, 4 cobranças novas (entrada + 3)
    assert asaas_falso.cobrancas[p1.asaas_id]["deleted"] is True
    assert asaas_falso.cobrancas[p2.asaas_id]["deleted"] is True
    assert asaas_falso.cobrancas[p3.asaas_id]["deleted"] is False
    assert asaas_falso.criacoes() == criacoes_antes + 4
    carne = db.scalar(select(Cobranca).where(Cobranca.venda_id == venda["id"]))
    novas = asaas_falso.da_referencia(f"{acordo_referencia(db, acordo['id'])}-1")
    assert novas[0]["value"] == 1500.0
    assert novas[0]["fine"]["value"] == 2.0  # mesmas regras do carnê
    assert novas[0]["discount"]["value"] == 0  # sem desconto de antecipação
    assert novas[0]["customer"] == carne.asaas_cliente_id
    # Aqui: originais canceladas e ligadas ao acordo; parcelas do acordo com o id do Asaas
    p1, p2, p3 = originais(db, venda["id"])
    assert p1.situacao == p2.situacao == SituacaoParcela.cancelada
    assert p1.renegociada_acordo_id == acordo["id"]
    assert p3.situacao == SituacaoParcela.aberta
    novas = do_acordo(db, acordo["id"])
    assert [p.acordo_numero for p in novas] == [1, 2, 3, 4]
    assert all(p.asaas_id for p in novas)
    detalhe = financeiro.get(f"/cobranca/vendas/{venda['id']}").json()
    assert [p["rotulo"] for p in detalhe["parcelas"]][-4:] == [
        "1/4 do acordo",
        "2/4 do acordo",
        "3/4 do acordo",
        "4/4 do acordo",
    ]
    assert detalhe["pode_negociar"] is False
    assert detalhe["acordos"][0]["status"] == "ativo"
    assert eventos(db, venda["id"])[-3:] == ["acordo_proposto", "acordo_aceito", "acordo_efetivado"]

    # Repetir o aceite ou a efetivação não duplica nada
    assert aceitar(financeiro, acordo["id"]).json()["status"] == "ativo"
    assert financeiro.post(f"/cobranca/acordos/{acordo['id']}/efetivar").status_code == 200
    assert asaas_falso.criacoes() == criacoes_antes + 4
    assert len(do_acordo(db, acordo["id"])) == 4

    # A conciliação confere as cobranças do acordo (avulsas) sem dá-las como removidas
    financeiro.post(f"/cobranca/vendas/{venda['id']}/conciliar")
    assert all(p.situacao == SituacaoParcela.aberta for p in do_acordo(db, acordo["id"]))


def acordo_referencia(db, acordo_id) -> str:
    return db.get(Acordo, acordo_id).referencia


def test_proposta_vencida_nao_aceita(em_atraso, financeiro, db):
    venda = em_atraso
    acordo = financeiro.post(f"/cobranca/vendas/{venda['id']}/acordos", json=PROPOSTA).json()
    linha = db.get(Acordo, acordo["id"])
    linha.vencimento_entrada = hoje() - timedelta(days=1)
    db.commit()
    r = aceitar(financeiro, acordo["id"])
    assert r.status_code == 409 and "venceu" in r.json()["detail"]
    r = financeiro.post(f"/cobranca/acordos/{acordo['id']}/cancelar", json={"motivo": "venceu"})
    assert r.json()["status"] == "cancelado"
    # Cancelada a proposta, a régua volta e pode negociar de novo
    assert financeiro.get(f"/cobranca/vendas/{venda['id']}").json()["pode_negociar"] is True


# ---------- fora da alçada: card do dono


FORA = {"entrada": "1000", "parcelas": 8}


def test_fora_da_alcada_vai_ao_dono_que_aprova(em_atraso, financeiro, dono, asaas_falso):  # noqa: F811
    venda = em_atraso
    url = f"/cobranca/vendas/{venda['id']}/acordos"
    r = financeiro.post(url, json=FORA)
    assert r.status_code == 409 and "Envie a proposta ao dono" in r.json()["detail"]
    r = financeiro.post(url, json={**FORA, "enviar_ao_dono": True, "obs": "Cliente desempregado"})
    assert r.status_code == 201, r.text
    card = r.json()
    assert card["status"] == "aguardando_aprovacao"
    assert card["dentro_alcada"] is False and len(card["motivos_fora"]) == 2
    pendentes = dono.get("/cobranca/acordos?situacao=pendentes").json()
    assert [a["id"] for a in pendentes] == [card["id"]]

    assert financeiro.post(f"/cobranca/acordos/{card['id']}/aprovar", json={}).status_code == 403
    # Antes da aprovação não há aceite
    assert aceitar(financeiro, card["id"]).status_code == 409
    r = dono.post(f"/cobranca/acordos/{card['id']}/aprovar", json={"obs": "Pode fazer."})
    assert r.json()["status"] == "aguardando_aceite"
    assert r.json()["decidido_por"] == "Dono"
    assert dono.get("/cobranca/acordos?situacao=pendentes").json() == []
    assert aceitar(financeiro, card["id"]).json()["status"] == "ativo"


def test_dono_recusa_ou_contrapropoe(em_atraso, financeiro, dono):
    venda = em_atraso
    url = f"/cobranca/vendas/{venda['id']}/acordos"
    card = financeiro.post(url, json={**FORA, "enviar_ao_dono": True}).json()
    r = dono.post(f"/cobranca/acordos/{card['id']}/recusar", json={"obs": "Entrada baixa."})
    assert r.json()["status"] == "recusado"
    assert dono.post(f"/cobranca/acordos/{card['id']}/aprovar", json={}).status_code == 409

    card = financeiro.post(url, json={**FORA, "enviar_ao_dono": True}).json()
    r = dono.post(
        f"/cobranca/acordos/{card['id']}/contrapropor",
        json={"entrada": "2000", "parcelas": 6, "obs": "Aceito com entrada de 2 mil."},
    )
    assert r.status_code == 201, r.text
    nova = r.json()
    assert nova["status"] == "aguardando_aceite"
    assert nova["origem_id"] == card["id"]
    assert nova["entrada"] == "2000.00" and nova["numero_parcelas"] == 6
    assert dono.get(f"/cobranca/acordos/{card['id']}").json()["status"] == "contraproposta"
    assert aceitar(financeiro, nova["id"], canal="telefone").json()["status"] == "ativo"


def test_dono_registra_fora_da_alcada_direto(em_atraso, dono):
    venda = em_atraso
    r = dono.post(f"/cobranca/vendas/{venda['id']}/acordos", json=FORA)
    assert r.status_code == 201, r.text
    assert r.json()["status"] == "aguardando_aceite"
    assert r.json()["decidido_por"] == "Dono"


# ---------- falhas do Asaas


def test_falha_do_asaas_guarda_o_aceite_e_tenta_de_novo(em_atraso, financeiro, asaas_falso, db):  # noqa: F811
    venda = em_atraso
    acordo = financeiro.post(f"/cobranca/vendas/{venda['id']}/acordos", json=PROPOSTA).json()
    asaas_falso.falhar_criacao = True
    r = aceitar(financeiro, acordo["id"])
    assert r.status_code == 200
    assert r.json()["status"] == "erro"
    assert r.json()["aceite_em"] is not None  # o aceite não se perde
    assert "instabilidade" in r.json()["ultimo_erro"]
    # Nada pela metade aqui: originais continuam em aberto, nenhuma parcela de acordo
    assert all(p.em_aberto for p in originais(db, venda["id"]))
    assert do_acordo(db, acordo["id"]) == []
    resumo = financeiro.get("/cobranca/resumo").json()
    assert any(a["tipo"] == "acordo" for a in resumo["alertas"])

    asaas_falso.falhar_criacao = False
    r = financeiro.post(f"/cobranca/acordos/{acordo['id']}/efetivar")
    assert r.json()["status"] == "ativo"
    assert len(do_acordo(db, acordo["id"])) == 4
    assert r.json()["tentativas"] == 2


def test_agendador_tenta_de_novo_e_nao_duplica(em_atraso, financeiro, asaas_falso, db):  # noqa: F811
    venda = em_atraso
    acordo = financeiro.post(f"/cobranca/vendas/{venda['id']}/acordos", json=PROPOSTA).json()
    # Cria duas e "perde" a terceira: na nova tentativa as duas são reaproveitadas
    original = asaas_falso.responder
    feitas = []

    def responder(request):
        if request.method == "POST" and request.url.path.endswith("/payments"):
            feitas.append(1)
            if len(feitas) == 3:
                return httpx.Response(503, json={"errors": []})
        return original(request)

    asaas_falso.responder = responder
    asaas.usar_transporte(httpx.MockTransport(responder))
    assert aceitar(financeiro, acordo["id"]).json()["status"] == "erro"
    assert acordos.efetivar_pendentes(db) == 1
    db.expire_all()
    assert db.get(Acordo, acordo["id"]).status == StatusAcordo.ativo
    assert len(asaas_falso.da_referencia(f"{acordo_referencia(db, acordo['id'])}-1")) == 1
    total_acordo = [
        c for c in asaas_falso.cobrancas.values() if c["externalReference"].startswith("rc-acordo")
    ]
    assert len(total_acordo) == 4


def test_parcela_paga_no_caminho_nao_mexe_em_nada(em_atraso, financeiro, asaas_falso, db):  # noqa: F811
    venda = em_atraso
    acordo = financeiro.post(f"/cobranca/vendas/{venda['id']}/acordos", json=PROPOSTA).json()
    p1 = originais(db, venda["id"])[0]
    asaas_falso.pagar(p1.asaas_id)  # pagou e o webhook ainda não chegou
    r = aceitar(financeiro, acordo["id"])
    assert r.json()["status"] == "erro"
    assert "foi paga no Asaas" in r.json()["ultimo_erro"]
    assert not any(c["deleted"] for c in asaas_falso.cobrancas.values())
    r = financeiro.post(f"/cobranca/acordos/{acordo['id']}/cancelar", json={})
    assert r.json()["status"] == "cancelado"


def test_desfazer_depois_de_erro_restaura_as_originais(em_atraso, financeiro, asaas_falso, db):  # noqa: F811
    venda = em_atraso
    acordo = financeiro.post(f"/cobranca/vendas/{venda['id']}/acordos", json=PROPOSTA).json()
    asaas_falso.falhar_criacao = True
    assert aceitar(financeiro, acordo["id"]).json()["status"] == "erro"
    p1, p2, _ = originais(db, venda["id"])
    assert asaas_falso.cobrancas[p1.asaas_id]["deleted"] is True  # chegou a cancelar
    r = financeiro.post(f"/cobranca/acordos/{acordo['id']}/cancelar", json={"motivo": "desistiu"})
    assert r.json()["status"] == "cancelado"
    assert asaas_falso.cobrancas[p1.asaas_id]["deleted"] is False  # restaurada
    assert asaas_falso.cobrancas[p2.asaas_id]["deleted"] is False
    assert all(p.em_aberto for p in originais(db, venda["id"]))


# ---------- quebra e quitação


@pytest.fixture
def acordo_ativo(em_atraso, financeiro, dono):
    dono.put("/cobranca/regua/horario", json=TODOS_OS_DIAS)
    acordo = financeiro.post(f"/cobranca/vendas/{em_atraso['id']}/acordos", json=PROPOSTA).json()
    acordo = aceitar(financeiro, acordo["id"]).json()
    assert acordo["status"] == "ativo"
    return acordo


def test_acordo_quebrado_retoma_a_regua(acordo_ativo, financeiro, db):
    acordo = acordo_ativo
    entrada = do_acordo(db, acordo["id"])[0]
    venc = entrada.vencimento
    # Antes de vencer: lembrete normal (D−3 e D0)
    db.expire_all()
    disparos = regua.rodar_regua(db, venc - timedelta(days=3))
    assert [(d.parcela, d.etapa_dias) for d in disparos] == [("1/4 do acordo", -3)]
    # Vencida há 2 dias: acordo ainda ativo, a régua não cobra o atraso
    assert acordos.verificar_acordos(db, venc + timedelta(days=2))["quebrados"] == 0
    db.expire_all()
    assert regua.rodar_regua(db, venc + timedelta(days=2)) == []
    # 3 dias (política): quebrou
    assert acordos.verificar_acordos(db, venc + timedelta(days=3)) == {
        "quebrados": 1,
        "quitados": 0,
    }
    db.expire_all()
    assert db.get(Acordo, acordo["id"]).status == StatusAcordo.quebrado
    disparos = regua.rodar_regua(db, venc + timedelta(days=3))
    assert [(d.parcela, d.etapa_dias) for d in disparos] == [("1/4 do acordo", 2)]
    assert "acordo_quebrado" in eventos(db, acordo["venda_id"])
    resumo = financeiro.get("/cobranca/resumo").json()
    assert any(a["tipo"] == "acordo" and "quebrado" in a["texto"] for a in resumo["alertas"])
    # Quebrado e dentro dos 6 meses: novo acordo é possível, mas só com o dono
    ids = [p.id for p in do_acordo(db, acordo["id"])]
    s = financeiro.post(
        f"/cobranca/vendas/{acordo['venda_id']}/acordos/simular",
        json={"entrada": "1500", "parcelas": 2, "parcela_ids": ids},
    ).json()
    assert any("Já houve o acordo" in m for m in s["motivos"])
    # Passados 6 meses, volta a ficar dentro da alçada
    linha = db.get(Acordo, acordo["id"])
    linha.efetivado_em = linha.efetivado_em - timedelta(days=200)
    db.commit()
    s = financeiro.post(
        f"/cobranca/vendas/{acordo['venda_id']}/acordos/simular",
        json={"entrada": "1500", "parcelas": 2, "parcela_ids": ids},
    ).json()
    assert s["dentro_alcada"] is True, s["motivos"]


def test_simulacao_de_datas_nao_grava_a_quebra(acordo_ativo, db):
    entrada = do_acordo(db, acordo_ativo["id"])[0]
    regua.simular(db, entrada.vencimento, entrada.vencimento + timedelta(days=5))
    db.expire_all()
    assert db.get(Acordo, acordo_ativo["id"]).status == StatusAcordo.ativo


def test_pagamentos_quitam_o_acordo(acordo_ativo, anonimo, asaas_falso, financeiro, db):  # noqa: F811
    acordo = acordo_ativo
    parcelas = do_acordo(db, acordo["id"])
    for i, p in enumerate(parcelas[:-1]):
        webhook(anonimo, f"evt-q{i}", "PAYMENT_RECEIVED", asaas_falso.pagar(p.asaas_id))
    assert financeiro.get(f"/cobranca/acordos/{acordo['id']}").json()["pagos"] == 3
    # A última pela conciliação (webhook perdido)
    asaas_falso.pagar(parcelas[-1].asaas_id)
    financeiro.post(f"/cobranca/vendas/{acordo['venda_id']}/conciliar")
    final = financeiro.get(f"/cobranca/acordos/{acordo['id']}").json()
    assert final["status"] == "quitado"
    assert final["em_aberto"] == "0.00"
    assert "acordo_quitado" in eventos(db, acordo["venda_id"])


def test_quitacao_pelo_acordo_avisa_a_baixa_do_gravame(  # linha do veículo
    em_atraso,
    financeiro,
    anonimo,
    asaas_falso,  # noqa: F811
    db,
):
    venda = em_atraso
    r = financeiro.put(
        f"/linha/vendas/{venda['id']}/gravame",
        json={"situacao": "registrado", "contrato": "B3-ACORDO-1"},
    )
    assert r.status_code == 200, r.text
    acordo = financeiro.post(f"/cobranca/vendas/{venda['id']}/acordos", json=PROPOSTA).json()
    assert aceitar(financeiro, acordo["id"]).json()["status"] == "ativo"
    # A parcela 3 do carnê, paga: as originais canceladas pelo acordo não contam como em aberto,
    # mas o acordo ainda está em aberto
    p3 = originais(db, venda["id"])[2]
    webhook(anonimo, "evt-g3", "PAYMENT_RECEIVED", asaas_falso.pagar(p3.asaas_id))
    assert db.scalar(select(AvisoLinha).where(AvisoLinha.tipo == "gravame")) is None
    novas = do_acordo(db, acordo["id"])
    for i, p in enumerate(novas[:-1]):
        webhook(anonimo, f"evt-g{i}", "PAYMENT_RECEIVED", asaas_falso.pagar(p.asaas_id))
    db.expire_all()
    assert db.scalar(select(AvisoLinha).where(AvisoLinha.tipo == "gravame")) is None
    # A última do acordo quita o acordo e o carnê: "fazer a baixa na Tecnobank"
    webhook(anonimo, "evt-gfim", "PAYMENT_RECEIVED", asaas_falso.pagar(novas[-1].asaas_id))
    db.expire_all()
    aviso = db.scalar(select(AvisoLinha).where(AvisoLinha.tipo == "gravame"))
    assert aviso is not None and "Tecnobank" in aviso.texto and "B3-ACORDO-1" in aviso.texto
    assert db.get(Acordo, acordo["id"]).status == StatusAcordo.quitado


def test_cancelar_a_venda_encerra_o_acordo(acordo_ativo, dono, asaas_falso, db):  # noqa: F811
    r = dono.post(f"/vendas/{acordo_ativo['venda_id']}/cancelar", json={"motivo": "Desistiu"})
    assert r.status_code == 200, r.text
    assert dono.get(f"/cobranca/acordos/{acordo_ativo['id']}").json()["status"] == "cancelado"
    for p in do_acordo(db, acordo_ativo["id"]):
        assert asaas_falso.cobrancas[p.asaas_id]["deleted"] is True


# ---------- serviço para o agente de WhatsApp


def test_registrar_acordo_pelo_agente(em_atraso, db):
    venda = em_atraso
    aceite = schemas.AceiteAcordo(canal="whatsapp", resposta="aceito")
    proposta = schemas.PropostaAcordo(entrada=Decimal("1500"), parcelas=3)
    acordo = acordos.registrar_acordo(
        db, aceite, None, venda_id=venda["id"], proposta=proposta, dia=hoje(), origem="whatsapp"
    )
    assert acordo.status == StatusAcordo.ativo
    with pytest.raises(ErroAcordo, match="ACEITO"):
        acordos.registrar_acordo(
            db,
            schemas.AceiteAcordo(canal="whatsapp", resposta="não"),
            None,
            venda_id=venda["id"],
            proposta=proposta,
            dia=hoje(),
        )


def test_agente_nao_fecha_fora_da_alcada(em_atraso, db):
    aceite = schemas.AceiteAcordo(canal="whatsapp")
    proposta = schemas.PropostaAcordo(entrada=Decimal("100"), parcelas=12)
    with pytest.raises(ErroAcordo, match="Fora da alçada"):
        acordos.registrar_acordo(
            db, aceite, None, venda_id=em_atraso["id"], proposta=proposta, dia=hoje()
        )
    db.rollback()
    card = acordos.propor_ao_responsavel(
        db,
        em_atraso["id"],
        proposta,
        None,
        obs="Pedido pelo WhatsApp",
        origem="whatsapp",
        dia=hoje(),
    )
    assert card.status == StatusAcordo.aguardando_aprovacao


# ---------- permissões e histórico


def test_permissoes_da_renegociacao(em_atraso, vendedor, gerente, financeiro):
    url = f"/cobranca/vendas/{em_atraso['id']}/acordos"
    assert vendedor.post(f"{url}/simular", json=PROPOSTA).status_code == 403
    assert vendedor.post(url, json=PROPOSTA).status_code == 403
    assert vendedor.get("/cobranca/acordos").status_code == 403
    assert gerente.post(f"{url}/simular", json=PROPOSTA).status_code == 200
    card = gerente.post(url, json={**FORA, "enviar_ao_dono": True}).json()
    for api in (gerente, financeiro):
        for acao in ("aprovar", "recusar"):
            assert api.post(f"/cobranca/acordos/{card['id']}/{acao}", json={}).status_code == 403
        r = api.post(f"/cobranca/acordos/{card['id']}/contrapropor", json=PROPOSTA)
        assert r.status_code == 403
    eu = financeiro.get("/auth/eu").json()
    assert "cobranca.negociar" in eu["permissoes"]
    assert "cobranca.aprovar_acordo" not in eu["permissoes"]


def test_audit_log_do_acordo(acordo_ativo, db):
    linhas = db.scalars(
        select(AuditLog).where(AuditLog.entidade == "acordo").order_by(AuditLog.id)
    ).all()
    assert linhas[0].acao == "criou"
    assert linhas[0].usuario_nome == "Financeiro"
    assert "calculo" not in (linhas[0].alteracoes or {})
    assert any(
        linha.acao == "alterou"
        and (linha.alteracoes or {}).get("status", {}).get("para") == "ativo"
        for linha in linhas
    )
    parcela_criada = db.scalar(
        select(AuditLog).where(AuditLog.entidade == "parcela", AuditLog.acao == "criou")
    )
    assert parcela_criada is not None
    assert cobranca.rotulo_parcela(do_acordo(db, acordo_ativo["id"])[0]) == "Parcela 1/4 do acordo"
