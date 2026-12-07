"""Histórico do Asaas (07/12/2026): espelho de tudo o que está na conta, inclusive de antes do
sistema. Só leitura no Asaas; por enquanto só a conta de TI vê (chave no usuário)."""

import re
from datetime import date, timedelta
from pathlib import Path

import httpx
import pytest
from sqlalchemy import func, select, update

from app import asaas, historico_asaas
from app.config import obter_config
from app.models import AsaasCobrancaEspelho, AsaasSincronizacao, AuditLog, Perfil
from app.tempo import agora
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


def test_so_quem_tem_a_chave_ve(dono, ti, financeiro, asaas_falso):
    for api in (dono, financeiro):
        assert "asaas.historico" not in api.get("/auth/eu").json()["permissoes"]
        assert api.get("/asaas-historico/resumo").status_code == 403
        assert api.get("/asaas-historico/clientes").status_code == 403
        assert api.get("/asaas-historico/cobrancas").status_code == 403
        assert api.post("/asaas-historico/sincronizar").status_code == 403
    assert "asaas.historico" in ti.get("/auth/eu").json()["permissoes"]
    assert ti.get("/asaas-historico/resumo").status_code == 200

    # quem gere a equipe liga e desliga a chave
    eu_dono = dono.get("/auth/eu").json()
    r = dono.patch(f"/usuarios/{eu_dono['id']}", json={"acesso_historico_asaas": True})
    assert r.status_code == 200 and r.json()["acesso_historico_asaas"] is True
    assert dono.get("/asaas-historico/resumo").status_code == 200
    dono.patch(f"/usuarios/{eu_dono['id']}", json={"acesso_historico_asaas": False})
    assert dono.get("/asaas-historico/resumo").status_code == 403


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
    permitidos = {"models.py", "historico_asaas.py"}
    for arquivo in raiz.rglob("*.py"):
        if arquivo.name in permitidos:
            continue
        texto = arquivo.read_text(encoding="utf-8")
        for nome in ("AsaasCobrancaEspelho", "AsaasCliente", "AsaasSincronizacao"):
            assert not re.search(rf"\b{nome}\b", texto), f"{arquivo.relative_to(raiz)} cita {nome}"
