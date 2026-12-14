"""Histórico do Asaas (07/12/2026): espelho de tudo o que está na conta, inclusive de antes do
sistema. Só leitura no Asaas. Desde 08/12/2026 os carnês de antes do sistema entram como vendas
importadas; até a TI liberar para a equipe, só a conta de TI (chave no usuário) vê tudo isso."""

import re
from datetime import date, timedelta
from pathlib import Path

import httpx
import pytest
from sqlalchemy import func, select, update

from app import asaas, historico_asaas, regua
from app.config import obter_config
from app.importacao_asaas import veiculo_da_descricao
from app.models import (
    AsaasCobrancaEspelho,
    AsaasSincronizacao,
    AuditLog,
    Perfil,
    SituacaoParcela,
    TipoVeiculo,
    Venda,
)
from app.tempo import agora, hoje
from tests.asaas_falso import AsaasFalso, gerar_cpf
from tests.conftest import cliente_logado, criar_usuario
from tests.test_cobranca import venda_parcelada


@pytest.fixture
def asaas_falso(monkeypatch):
    falso = AsaasFalso()
    monkeypatch.setattr(obter_config(), "asaas_api_key", "chave-de-teste")
    asaas.usar_transporte(httpx.MockTransport(falso.responder))
    yield falso
    asaas.usar_transporte(None)


@pytest.fixture
def ti():
    return cliente_logado(
        criar_usuario(Perfil.dono, "ti@teste.com", nome="TI", acesso_historico_asaas=True)
    )


def carne_antigo(falso, nome="Cliente Antigo", parcelas=4, pagas=2, vencidas=1):
    """Carnê feito direto no Asaas antes do sistema: algumas pagas, algumas vencidas."""
    cid = f"cus_antigo_{len(falso.clientes) + 1}"
    falso.clientes[cid] = {
        "object": "customer",
        "id": cid,
        "name": nome,
        "cpfCnpj": gerar_cpf(len(falso.clientes) + 777),
        "mobilePhone": "86999990000",
        "dateCreated": "2025-03-01",
        "deleted": False,
    }
    inst = f"inst-antigo-{cid}"
    ids = []
    for n in range(1, parcelas + 1):
        c = falso._cobranca(n, cid, 500.0, date(2025, 3 + n, 10), None, inst)
        c["description"] = f"Parcela {n} de {parcelas}. Moto CG 160 (ilustrativo)"
        if n <= pagas:
            falso.pagar(c["id"], dia=f"2025-{3 + n:02d}-09")
        elif n <= pagas + vencidas:
            c["status"] = "OVERDUE"
        ids.append(c["id"])
    return cid, ids


def test_so_a_ti_ate_liberar_depois_pelo_perfil(
    dono, ti, gerente, financeiro, vendedor, asaas_falso
):
    assert {"asaas.historico", "asaas.importar", "asaas.importadas"} <= set(
        ti.get("/auth/eu").json()["permissoes"]
    )
    for api in (dono, gerente, financeiro, vendedor):
        assert not {"asaas.historico", "asaas.importar", "asaas.importadas"} & set(
            api.get("/auth/eu").json()["permissoes"]
        )
        for caminho in ("resumo", "clientes", "cobrancas", "meses", "importacao"):
            assert api.get(f"/asaas-historico/{caminho}").status_code == 403
        assert api.post("/asaas-historico/sincronizar").status_code == 403
        assert api.post("/asaas-historico/importacao", json={}).status_code == 403
        assert api.post("/asaas-historico/importacao/liberacao").status_code == 403
    previa = ti.get("/asaas-historico/importacao").json()
    assert previa["pode_importar"] is True and previa["liberadas_em"] is None

    # quem gere a equipe liga e desliga a chave
    eu = gerente.get("/auth/eu").json()
    r = dono.patch(f"/usuarios/{eu['id']}", json={"acesso_historico_asaas": True})
    assert r.status_code == 200 and r.json()["acesso_historico_asaas"] is True
    assert gerente.get("/asaas-historico/resumo").status_code == 200
    dono.patch(f"/usuarios/{eu['id']}", json={"acesso_historico_asaas": False})
    assert gerente.get("/asaas-historico/resumo").status_code == 403

    # a TI libera: o histórico vai para dono, gerente e financeiro; o dono também importa
    assert ti.post("/asaas-historico/importacao/liberacao").status_code == 204
    previa = ti.get("/asaas-historico/importacao").json()
    assert previa["liberadas_em"] and previa["liberadas_por"] == "TI"
    for api in (dono, gerente, financeiro):
        assert api.get("/asaas-historico/resumo").status_code == 200
        assert "asaas.importadas" in api.get("/auth/eu").json()["permissoes"]
    assert dono.get("/asaas-historico/importacao").json()["pode_importar"] is True
    for api in (gerente, financeiro):
        assert api.get("/asaas-historico/importacao").json()["pode_importar"] is False
    assert vendedor.get("/asaas-historico/resumo").status_code == 403
    # só quem tem a chave volta a esconder
    assert dono.delete("/asaas-historico/importacao/liberacao").status_code == 403
    assert ti.delete("/asaas-historico/importacao/liberacao").status_code == 204
    assert gerente.get("/asaas-historico/resumo").status_code == 403


def test_puxa_a_conta_inteira_com_o_que_e_de_antes_do_sistema(dono, ti, asaas_falso, db):
    asaas_falso.por_pagina = 2  # força várias páginas
    antigo, ids = carne_antigo(asaas_falso)
    carne_antigo(asaas_falso, nome="Outro Antigo", parcelas=2, pagas=2, vencidas=0)
    venda = venda_parcelada(dono)  # carnê do sistema (3 parcelas)
    antes = len(asaas_falso.chamadas)

    r = ti.post("/asaas-historico/sincronizar")
    assert r.status_code == 202, r.text
    resumo = ti.get("/asaas-historico/resumo").json()
    assert resumo["ultima"]["situacao"] == "ok" and resumo["ultima"]["por_nome"] == "TI"
    assert resumo["cobrancas"] == 9 and resumo["clientes"] == 3
    assert resumo["fora_do_sistema"]["quantidade"] == 6  # as 3 do sistema ficam de fora
    assert resumo["por_grupo"]["recebida"] == {"quantidade": 4, "valor": "2000.00"}
    assert resumo["por_grupo"]["vencida"]["quantidade"] == 1
    assert resumo["primeira_cobranca"] == "2025-04-10"

    clientes = ti.get("/asaas-historico/clientes").json()
    assert clientes["total"] == 3
    primeiro = clientes["itens"][0]  # quem deve vem primeiro
    assert primeiro["nome"] == "Cliente Antigo" and primeiro["vencido"] == "500.00"
    assert primeiro["recebido"] == "1000.00" and primeiro["cliente_sistema_id"] is None
    do_sistema = next(c for c in clientes["itens"] if c["cliente_sistema_id"])
    assert do_sistema["cobrancas"] == 3
    assert ti.get("/asaas-historico/clientes?filtro=vencidos").json()["total"] == 1
    assert ti.get("/asaas-historico/clientes?filtro=quitados").json()["total"] == 1
    assert ti.get("/asaas-historico/clientes?busca=outro").json()["total"] == 1

    detalhe = ti.get(f"/asaas-historico/clientes/{antigo}").json()
    (carne,) = detalhe["carnes"]
    assert [p["numero_parcela"] for p in carne["parcelas"]] == [1, 2, 3, 4]
    assert carne["parcelas"][0]["total_parcelas"] == 4
    assert [p["grupo"] for p in carne["parcelas"]] == [
        "recebida",
        "recebida",
        "vencida",
        "a_vencer",
    ]
    assert carne["recebido"] == "1000.00" and carne["em_aberto"] == "1000.00"
    assert carne["venda_id"] is None

    sistema = ti.get(f"/asaas-historico/clientes/{do_sistema['id']}").json()
    assert sistema["carnes"][0]["venda_id"] == venda["id"]
    assert all(p["venda_id"] == venda["id"] for p in sistema["carnes"][0]["parcelas"])

    todas = ti.get("/asaas-historico/cobrancas").json()
    assert todas["total"] == 9
    fora = ti.get("/asaas-historico/cobrancas?fora_do_sistema=true").json()
    assert fora["total"] == 6
    pagas = ti.get("/asaas-historico/cobrancas?grupo=recebida&por=pagamento&de=2025-05-01").json()
    assert {c["pago_em"] for c in pagas["itens"]} == {"2025-05-09"}
    assert pagas["itens"][0]["cliente_nome"]

    # só leitura no Asaas, e o espelho não entra no Histórico da loja
    chamadas = asaas_falso.chamadas[antes:]
    assert chamadas == [("GET", "/customers")] * 2 + [("GET", "/payments")] * 5  # 2 por página
    assert not db.scalar(select(AuditLog).where(AuditLog.entidade.like("asaas%")))


def test_excluida_no_asaas_fica_marcada_e_erro_nao_apaga_nada(ti, asaas_falso, db):
    _, ids = carne_antigo(asaas_falso)
    ti.post("/asaas-historico/sincronizar")
    asaas_falso.cobrancas[ids[3]]["deleted"] = True
    ti.post("/asaas-historico/sincronizar")
    excluidas = ti.get("/asaas-historico/cobrancas?grupo=excluida").json()
    assert [c["id"] for c in excluidas["itens"]] == [ids[3]]
    assert excluidas["itens"][0]["status_texto"] == "Excluída no Asaas"
    assert ti.get("/asaas-historico/resumo").json()["cobrancas"] == 4  # continua no histórico

    asaas_falso.falhar_listagem = True
    ti.post("/asaas-historico/sincronizar")
    resumo = ti.get("/asaas-historico/resumo").json()
    assert resumo["ultima"]["situacao"] == "erro" and "instabilidade" in resumo["ultima"]["erro"]
    assert resumo["ultima_ok"]["cobrancas"] == 3
    assert db.scalar(select(func.count()).select_from(AsaasCobrancaEspelho)) == 4
    assert (
        db.scalar(select(func.count()).where(AsaasCobrancaEspelho.excluida.is_(True))) == 1
    )  # o erro não marcou nada como excluído


def test_sem_asaas_configurado_e_rodando_preso(ti, db):
    assert ti.post("/asaas-historico/sincronizar").status_code == 409
    assert ti.get("/asaas-historico/resumo").json()["configurado"] is False
    # uma que ficou "rodando" de um processo que reiniciou é encerrada depois de 30 min
    sinc = historico_asaas.iniciar(db, None)
    db.execute(
        update(AsaasSincronizacao)
        .where(AsaasSincronizacao.id == sinc.id)
        .values(iniciada_em=agora() - timedelta(minutes=31))
    )
    db.commit()
    resumo = ti.get("/asaas-historico/resumo").json()
    assert resumo["ultima"]["situacao"] == "erro"


def test_agendador_atualiza_uma_vez_por_dia_depois_da_primeira(ti, asaas_falso, db):
    carne_antigo(asaas_falso)
    assert historico_asaas.automatica(db) is None  # ninguém pediu ainda
    ti.post("/asaas-historico/sincronizar")
    assert historico_asaas.automatica(db) is None  # atualizou há pouco
    feita = historico_asaas.automatica(db, momento=agora() + timedelta(hours=25))
    assert feita is not None and feita.situacao == "ok" and feita.por_id is None


def test_nenhum_outro_modulo_le_o_espelho():
    """O espelho é só para consulta: não vira venda, painel, régua nem resposta da IA."""
    raiz = Path(__file__).resolve().parents[1] / "app"
    permitidos = {"models.py", "historico_asaas.py", "importacao_asaas.py"}
    for arquivo in raiz.rglob("*.py"):
        if arquivo.name in permitidos:
            continue
        texto = arquivo.read_text(encoding="utf-8")
        for nome in ("AsaasCobrancaEspelho", "AsaasCliente", "AsaasSincronizacao"):
            assert not re.search(rf"\b{nome}\b", texto), f"{arquivo.relative_to(raiz)} cita {nome}"


# ---------- vendas importadas (08/12/2026): os carnês de antes do sistema entram na cobrança


def carne_recente(falso, nome, descricao, parcelas=4, pagas=1, vencidas=1, cid=None):
    """Carnê feito direto no Asaas, com vencimentos em volta de hoje (ilustrativo)."""
    if cid is None:
        cid = f"cus_recente_{len(falso.clientes) + 1}"
        falso.clientes[cid] = {
            "object": "customer",
            "id": cid,
            "name": nome,
            "cpfCnpj": gerar_cpf(len(falso.clientes) + 555),
            "mobilePhone": "5586999990000",
            "deleted": False,
        }
    inst = f"inst-recente-{len(falso.cobrancas) + 1}"
    ids = []
    for n in range(1, parcelas + 1):
        dia = hoje() + timedelta(days=30 * (n - pagas - vencidas) - 5)
        c = falso._cobranca(n, cid, 500.0, dia, None, inst)
        c["description"] = f"Parcela {n} de {parcelas}. {descricao}"
        if n <= pagas:
            falso.pagar(c["id"], dia=(dia - timedelta(days=1)).isoformat())
        elif n <= pagas + vencidas:
            c["status"] = "OVERDUE"
        ids.append(c["id"])
    return cid, inst, ids


def avulsa(falso, cid, valor=300.0, dias=-12, descricao="Taxa de documentação", ref=None):
    c = falso._cobranca(1, cid, valor, hoje() + timedelta(days=dias), ref, None)
    c["description"] = descricao
    if dias < 0:
        c["status"] = "OVERDUE"
    return c


def importadas(db):
    db.expire_all()
    return db.scalars(select(Venda).where(Venda.importada.is_(True)).order_by(Venda.id)).all()


def test_veiculo_sai_da_descricao():
    v = veiculo_da_descricao("Parcela 3 de 24. Moto Honda CG 160 Fan 2020/2021 placa QRS1A23")
    assert (v.tipo, v.marca, v.modelo, v.ano, v.placa) == (
        TipoVeiculo.moto,
        "Honda",
        "CG 160 FAN",
        2021,
        "QRS1A23",
    )
    assert v.identificado
    v = veiculo_da_descricao("Parcela 1 de 10. FAZER 250 2019 AZUL")
    assert (v.marca, v.ano) == ("Yamaha", 2019) and v.modelo == "Fazer 250"
    v = veiculo_da_descricao("Financiamento Gol 1.0 2015")
    assert (v.tipo, v.marca, v.ano) == (TipoVeiculo.carro, "Volkswagen", 2015)
    v = veiculo_da_descricao("Mensalidade")
    assert not v.identificado and v.marca == "Não informada" and v.modelo == "Mensalidade"
    assert veiculo_da_descricao(None).modelo == "Veículo do carnê importado"


def test_importa_os_carnes_de_antes_do_sistema(ti, dono, financeiro, asaas_falso, db):
    cid, inst, ids = carne_recente(
        asaas_falso, "Fulano Ilustrativo", "Moto Honda CG 160 Fan 2020/2021 placa QRS1A23"
    )
    avulsa(asaas_falso, cid)
    avulsa(asaas_falso, cid, ref="rc-acordo-de-teste")  # criada pelo sistema: fica de fora
    venda_sistema = venda_parcelada(ti)  # carnê do sistema: já está dentro
    ti.post("/asaas-historico/sincronizar")

    previa = ti.get("/asaas-historico/importacao").json()
    assert previa["carnes"] == 2 and previa["parcelas"] == 5 and previa["ja_importadas"] == 0
    assert previa["vencido"] == "800.00" and previa["veiculos_identificados"] == 1
    carne = next(i for i in previa["itens"] if not i["avulsas"])
    assert carne["chave"] == inst and carne["cliente_nome"] == "Fulano Ilustrativo"
    assert carne["veiculo"]["marca"] == "Honda" and carne["veiculo"]["placa"] == "QRS1A23"
    assert carne["recebido"] == "500.00" and carne["em_aberto"] == "1500.00"
    soltas = next(i for i in previa["itens"] if i["avulsas"])
    assert soltas["veiculo"]["identificado"] is False and soltas["parcelas"] == 1

    antes = len(asaas_falso.chamadas)
    r = ti.post("/asaas-historico/importacao", json={})
    assert r.status_code == 200, r.text
    assert r.json() == {
        "vendas": 2,
        "acrescentadas": 0,
        "parcelas": 5,
        "ligadas_bndv": 0,
        "erros": [],
    }
    assert asaas_falso.chamadas[antes:] == []  # nada muda no Asaas (nem é lido)
    nova = ti.get("/asaas-historico/importacao").json()
    assert nova["carnes"] == 0 and nova["ja_importadas"] == 2

    v_carne, v_avulsas = importadas(db)
    assert v_carne.veiculo.importado and v_carne.veiculo.situacao.value == "vendido"
    assert v_carne.veiculo.placa == "QRS1A23" and v_carne.veiculo.ano_modelo == 2021
    assert v_carne.cliente.asaas_id == cid and v_carne.cliente.telefone == "86999990000"
    assert v_avulsas.cliente_id == v_carne.cliente_id  # o mesmo cliente
    assert v_carne.valor == 2000 and v_carne.lucro == 0 and v_carne.vendedor_id is not None
    assert v_carne.cobranca.asaas_parcelamento_id == inst
    assert [p.situacao for p in v_carne.cobranca.parcelas] == [
        SituacaoParcela.paga,
        SituacaoParcela.vencida,
        SituacaoParcela.aberta,
        SituacaoParcela.aberta,
    ]
    assert [p.asaas_id for p in v_carne.cobranca.parcelas] == ids
    assert (
        db.scalar(
            select(AuditLog).where(AuditLog.entidade == "venda", AuditLog.entidade_id == v_carne.id)
        ).usuario_nome
        == "TI"
    )

    # até a TI liberar, só ela vê
    assert {d["venda_id"] for d in ti.get("/cobranca/inadimplencia").json()["devedores"]} == {
        v_carne.id,
        v_avulsas.id,
    }
    assert financeiro.get("/cobranca/inadimplencia").json()["devedores"] == []
    assert financeiro.get("/cobranca/resumo").json()["em_atraso_clientes"] == 0
    assert financeiro.get(f"/cobranca/vendas/{v_carne.id}").status_code == 404
    assert dono.get(f"/vendas/{v_carne.id}").status_code == 404
    assert dono.get(f"/veiculos/{v_carne.veiculo_id}").status_code == 404
    assert dono.get(f"/clientes/{v_carne.cliente_id}/ficha").status_code == 404
    assert all(c["id"] != v_carne.cliente_id for c in dono.get("/clientes").json())
    assert ti.get(f"/clientes/{v_carne.cliente_id}/ficha").status_code == 200
    # a régua não corre nelas
    assert not any(p.venda.importada for p in regua._candidatas(db, hoje(), -60))

    # liberada: entra na cobrança para a equipe
    ti.post("/asaas-historico/importacao/liberacao")
    devedores = financeiro.get("/cobranca/inadimplencia").json()["devedores"]
    assert {d["venda_id"] for d in devedores} == {v_carne.id, v_avulsas.id}
    assert all(d["importada"] for d in devedores)
    assert {v_carne.id, v_avulsas.id} <= {p.venda_id for p in regua._candidatas(db, hoje(), -60)}
    assert financeiro.get(f"/cobranca/vendas/{v_carne.id}").status_code == 200
    assert dono.get(f"/clientes/{v_carne.cliente_id}/ficha").status_code == 200
    # ...mas não na lista de vendas, no estoque, no quadro nem no faturamento
    assert [v["id"] for v in ti.get("/vendas").json()] == [venda_sistema["id"]]
    assert all(not v["importado"] for v in ti.get("/veiculos").json())
    painel = ti.get("/painel").json()
    assert sum(m["total"]["vendas"] for m in painel["meses"]) == 1  # só a do sistema
    detalhe = ti.get(f"/vendas/{v_carne.id}").json()
    assert detalhe["importada"] is True
    r = ti.post(f"/vendas/{v_carne.id}/cancelar", json={"motivo": "teste"})
    assert r.status_code == 409 and "importada" in r.json()["detail"]
    r = ti.get(f"/vendas/{v_carne.id}/documentos/contrato")
    assert r.status_code == 409


def test_depois_da_primeira_o_que_aparece_entra_sozinho(ti, asaas_falso, db):
    cid, inst, _ = carne_recente(asaas_falso, "Beltrano Ilustrativo", "Biz 125 2019")
    ti.post("/asaas-historico/sincronizar")
    assert importadas(db) == []  # a primeira vez é pela tela, com conferência
    ti.post("/asaas-historico/importacao", json={"chaves": [inst]})
    (venda,) = importadas(db)
    eu = ti.get("/auth/eu").json()["id"]

    # no Asaas: mais uma parcela no carnê e um carnê novo de outro cliente
    asaas_falso._cobranca(5, cid, 500.0, hoje() + timedelta(days=140), None, inst)
    carne_recente(asaas_falso, "Ciclano Ilustrativo", "Moto Yamaha Factor 150 2022")
    ti.post("/asaas-historico/sincronizar")

    primeira, segunda = importadas(db)
    assert (
        primeira.id == venda.id and len(primeira.cobranca.parcelas) == 5 and primeira.valor == 2500
    )
    assert segunda.veiculo.marca == "Yamaha" and segunda.vendedor_id == eu
    assert segunda.registrada_por_id is None  # trazida pelo sistema


def test_conciliacao_confere_as_importadas_sem_cancelar_avulsas(ti, financeiro, asaas_falso, db):
    cid, inst, ids = carne_recente(asaas_falso, "Fulano Ilustrativo", "CG 160 2020")
    a1 = avulsa(asaas_falso, cid, dias=-3)
    a2 = avulsa(asaas_falso, cid, dias=20, descricao="Outra taxa")
    ti.post("/asaas-historico/sincronizar")
    ti.post("/asaas-historico/importacao", json={})
    asaas_falso.pagar(ids[1], dia=hoje().isoformat())
    asaas_falso.pagar(a1["id"], dia=hoje().isoformat())

    r = financeiro.post("/cobranca/conciliar")
    assert r.status_code == 200, r.text
    assert r.json()["erros"] == []
    carne, soltas = importadas(db)
    assert carne.cobranca.parcelas[1].situacao == SituacaoParcela.paga
    por_id = {p.asaas_id: p.situacao for p in soltas.cobranca.parcelas}
    assert por_id == {a1["id"]: SituacaoParcela.paga, a2["id"]: SituacaoParcela.aberta}
