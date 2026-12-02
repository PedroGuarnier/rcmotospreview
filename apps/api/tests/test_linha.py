"""Linha do veículo: etapas e dias na etapa, quadro, débitos (alertas, custo, bloqueio de
"à venda" em todos os caminhos), transferência (lembretes com datas simuladas, alerta do dia 30,
notificação), gravame (aviso na quitação do carnê, uma vez só), RENAVE, permissões e audit log.

"Hoje" é parâmetro dos avisos: os testes andam no calendário sem esperar.
"""

from datetime import UTC, datetime, timedelta
from decimal import Decimal
from zoneinfo import ZoneInfo

import pytest
from sqlalchemy import func, select, update

from app import linha
from app.canais import Mensagem, ResultadoEnvio
from app.models import (
    AuditLog,
    AvisoLinha,
    CustoVeiculo,
    EtapaVeiculo,
    Veiculo,
)
from app.tempo import hoje
from tests.asaas_falso import gerar_cpf
from tests.conftest import nova_venda, novo_veiculo
from tests.test_assistente_conversa import Conversa
from tests.test_cobranca import asaas_falso, venda_parcelada, webhook  # noqa: F401

FUSO = ZoneInfo("America/Fortaleza")
TODOS_OS_DIAS = {"dias_semana": [0, 1, 2, 3, 4, 5, 6], "hora_inicio": 9, "hora_fim": 18}


class CanalFalso:
    nome = "registro"

    def __init__(self) -> None:
        self.enviadas: list[Mensagem] = []

    def enviar(self, mensagem: Mensagem) -> ResultadoEnvio:
        self.enviadas.append(mensagem)
        return ResultadoEnvio("registrado", "Só registrada (teste).")


def rodar(db, dia, **extra) -> list[linha.Aviso]:
    db.expire_all()
    return linha.rodar_avisos(db, dia, **extra)


def debito(api, veiculo_id, **campos) -> dict:
    corpo = {
        "tipo": "ipva",
        "descricao": "IPVA 2026",
        "valor": "410.00",
        "prazo": (hoje() + timedelta(days=20)).isoformat(),
        **campos,
    }
    r = api.post(f"/veiculos/{veiculo_id}/debitos", json=corpo)
    assert r.status_code == 201, r.text
    return r.json()


def tipos(linha_out: dict) -> list[str]:
    return [p["tipo"] for p in linha_out["pendencias"]]


def coluna(quadro: dict, situacao: str) -> list[dict]:
    return next(c["cartoes"] for c in quadro["colunas"] if c["situacao"] == situacao)


# ---------- etapas e quadro


def test_entrada_em_cada_etapa_fica_registrada(dono, db):
    v = novo_veiculo(dono, situacao="compra")
    assert dono.patch(f"/veiculos/{v['id']}", json={"situacao": "documentacao"}).status_code == 200
    assert dono.patch(f"/veiculos/{v['id']}", json={"situacao": "a_venda"}).status_code == 200
    nova_venda(dono, v["id"])
    etapas = dono.get(f"/veiculos/{v['id']}/linha").json()["etapas"]
    assert [e["situacao"] for e in etapas] == ["compra", "documentacao", "a_venda", "vendido"]
    assert all(e["usuario_nome"] == "Dono" for e in etapas)
    # Mudar para a mesma etapa não cria entrada nova
    dono.patch(f"/veiculos/{v['id']}", json={"situacao": "vendido"})
    assert db.scalar(select(func.count(EtapaVeiculo.id))) == 4


def test_quadro_colunas_dias_na_etapa_e_parados(dono, db):
    novo = novo_veiculo(dono, placa="AAA1A11", situacao="preparacao")
    velho = novo_veiculo(dono, placa="BBB2B22", situacao="preparacao")
    db.execute(
        update(Veiculo)
        .where(Veiculo.id == velho["id"])
        .values(situacao_desde=datetime.now(UTC) - timedelta(days=50))
    )
    db.commit()
    q = dono.get("/linha/quadro").json()
    assert [c["situacao"] for c in q["colunas"]] == [
        "compra",
        "documentacao",
        "preparacao",
        "a_venda",
        "vendido",
        "pos_venda",
        "concluido",
    ]
    cartoes = coluna(q, "preparacao")
    assert [c["id"] for c in cartoes] == [velho["id"], novo["id"]]  # parado há mais tempo antes
    assert cartoes[0]["dias_na_etapa"] == 50 and cartoes[0]["parado"] is True
    assert cartoes[1]["dias_na_etapa"] == 0 and cartoes[1]["parado"] is False
    assert q["dias_parado_alerta"] == 45
    assert dono.get("/linha/quadro", params={"busca": "BBB2"}).json()["colunas"][2]["total"] == 1


def test_mover_pelo_quadro_segue_as_regras_da_edicao(dono, vendedor, financeiro):
    v = novo_veiculo(dono, situacao="preparacao", preco_venda=None)
    cartao = coluna(dono.get("/linha/quadro").json(), "preparacao")[0]
    assert "preço" in cartao["bloqueio_a_venda"]
    r = dono.patch(f"/veiculos/{v['id']}", json={"situacao": "a_venda"})
    assert r.status_code == 422
    # Vendedor e financeiro veem o quadro, mas não movem
    assert vendedor.get("/linha/quadro").status_code == 200
    assert financeiro.get("/linha/quadro").status_code == 200
    assert vendedor.patch(f"/veiculos/{v['id']}", json={"situacao": "compra"}).status_code == 403
    assert dono.patch(f"/veiculos/{v['id']}", json={"situacao": "compra"}).status_code == 200
    assert coluna(dono.get("/linha/quadro").json(), "compra")[0]["id"] == v["id"]


# ---------- débitos


def test_debito_aberto_bloqueia_a_venda_na_tela_e_no_quadro(dono, db):
    v = novo_veiculo(dono, situacao="documentacao")
    d = debito(dono, v["id"])
    assert d["bloqueio_a_venda"].startswith("Veículo com débito em aberto não vai à venda")
    assert "IPVA 2026" in d["bloqueio_a_venda"]
    r = dono.patch(f"/veiculos/{v['id']}", json={"situacao": "a_venda"})
    assert r.status_code == 409
    assert "débito em aberto" in r.json()["detail"]
    cartao = coluna(dono.get("/linha/quadro").json(), "documentacao")[0]
    assert "débito em aberto" in cartao["bloqueio_a_venda"]
    assert "debito" in [p["tipo"] for p in cartao["pendencias"]]
    # Pago, libera
    debito_id = d["debitos"][0]["id"]
    assert dono.post(f"/veiculos/{v['id']}/debitos/{debito_id}/pagar", json={}).status_code == 200
    assert dono.patch(f"/veiculos/{v['id']}", json={"situacao": "a_venda"}).status_code == 200


def test_debito_aberto_bloqueia_a_venda_pelo_assistente(dono, db):
    v = novo_veiculo(dono, modelo="Biz 125", placa="BIZ1A25", cor="Branca", situacao="preparacao")
    debito(dono, v["id"], tipo="licenciamento", descricao="Licenciamento 2026")
    r = Conversa(dono).dizer("põe a Biz 125 branca à venda")
    assert "débito em aberto" in r["resposta"] and "Licenciamento 2026" in r["resposta"]
    assert r["acao"] != "confirmar"

    # Débito lançado entre a confirmação e o "sim": a gravação também recusa
    outro = novo_veiculo(dono, modelo="XRE 300", placa="XRE3A00", situacao="preparacao")
    conversa = Conversa(dono)
    assert conversa.dizer("põe a XRE 300 à venda")["acao"] == "confirmar"
    debito(dono, outro["id"])
    r = conversa.dizer("sim")
    assert "Não consegui salvar" in r["resposta"] and "débito em aberto" in r["resposta"]
    db.expire_all()
    assert db.get(Veiculo, outro["id"]).situacao == "preparacao"


def test_debito_lancado_com_o_veiculo_ja_a_venda_avisa_e_marca(dono):
    v = novo_veiculo(dono)  # à venda
    d = debito(dono, v["id"])
    assert "à venda e agora tem débito em aberto" in d["aviso"]
    assert d["pendencias"][0]["tipo"] == "debito_a_venda"
    assert d["pendencias"][0]["gravidade"] == "vermelho"


def test_debito_pago_vira_custo_e_reabrir_desfaz(dono, db):
    v = novo_veiculo(dono, situacao="documentacao")
    d = debito(dono, v["id"])["debitos"][0]
    r = dono.post(
        f"/veiculos/{v['id']}/debitos/{d['id']}/pagar",
        json={"pago_em": (hoje() - timedelta(days=1)).isoformat()},
    )
    pago = r.json()["debitos"][0]
    assert pago["situacao"] == "pago" and pago["custo_automatico"] is True
    veiculo = dono.get(f"/veiculos/{v['id']}").json()
    assert veiculo["total_custos"] == "410.00"
    assert veiculo["custos"][0]["tipo"] == "debito"
    assert veiculo["custos"][0]["descricao"] == "IPVA 2026 (débito pago)"
    assert veiculo["custos"][0]["data"] == (hoje() - timedelta(days=1)).isoformat()
    # O custo do débito não sai pela lista de custos: reabre-se o débito
    custo_id = veiculo["custos"][0]["id"]
    r = dono.delete(f"/veiculos/{v['id']}/custos/{custo_id}")
    assert r.status_code == 409 and "reabra o débito" in r.json()["detail"]
    assert dono.post(f"/veiculos/{v['id']}/debitos/{d['id']}/pagar", json={}).status_code == 409
    r = dono.post(f"/veiculos/{v['id']}/debitos/{d['id']}/reabrir")
    assert r.json()["debitos"][0]["situacao"] == "aberto"
    assert dono.get(f"/veiculos/{v['id']}").json()["total_custos"] == "0.00"
    assert (
        dono.post(
            f"/veiculos/{v['id']}/debitos/{d['id']}/pagar",
            json={"pago_em": (hoje() + timedelta(days=1)).isoformat()},
        ).status_code
        == 422
    )


def test_debito_ja_lancado_como_custo_nao_duplica(dono, db):
    v = novo_veiculo(dono, situacao="documentacao")
    r = dono.post(
        f"/veiculos/{v['id']}/custos",
        json={"tipo": "debito", "descricao": "IPVA pago no despachante", "valor": "410.00"},
    )
    custo_id = r.json()["custos"][0]["id"]
    manutencao = dono.post(
        f"/veiculos/{v['id']}/custos",
        json={"tipo": "manutencao", "descricao": "Óleo", "valor": "80.00"},
    ).json()["custos"][1]["id"]
    d = debito(dono, v["id"])["debitos"][0]
    url = f"/veiculos/{v['id']}/debitos/{d['id']}/pagar"
    assert dono.post(url, json={"custo_id": manutencao}).status_code == 422
    r = dono.post(url, json={"custo_id": custo_id})
    assert r.status_code == 200
    assert r.json()["debitos"][0]["custo_id"] == custo_id
    assert r.json()["debitos"][0]["custo_automatico"] is False
    assert db.scalar(select(func.count(CustoVeiculo.id))) == 2
    assert dono.get(f"/veiculos/{v['id']}").json()["total_custos"] == "490.00"
    # Reabrir só desliga: o custo lançado à mão continua
    dono.post(f"/veiculos/{v['id']}/debitos/{d['id']}/reabrir")
    assert db.scalar(select(func.count(CustoVeiculo.id))) == 2


def test_debito_pago_depois_da_venda_refaz_o_lucro(dono):
    v = novo_veiculo(dono)
    venda = nova_venda(dono, v["id"])
    assert venda["lucro"] == "3000.00"
    d = debito(dono, v["id"])["debitos"][0]
    dono.post(f"/veiculos/{v['id']}/debitos/{d['id']}/pagar", json={})
    assert dono.get(f"/vendas/{venda['id']}").json()["lucro"] == "2590.00"


def test_editar_e_excluir_debito(dono):
    v = novo_veiculo(dono, situacao="documentacao")
    d = debito(dono, v["id"])["debitos"][0]
    url = f"/veiculos/{v['id']}/debitos/{d['id']}"
    r = dono.patch(url, json={"valor": "450.00", "descricao": "IPVA 2026 (com juros)"})
    assert r.json()["debitos"][0]["valor"] == "450.00"
    dono.post(f"{url}/pagar", json={})
    assert dono.patch(url, json={"valor": "1.00"}).status_code == 409
    assert dono.delete(url).status_code == 409
    dono.post(f"{url}/reabrir")
    assert dono.delete(url).json()["debitos"] == []


def test_alertas_de_debito_em_15_7_e_0_dias_uma_vez_cada(dono, db):
    v = novo_veiculo(dono, situacao="documentacao")
    prazo = hoje() + timedelta(days=20)
    debito(dono, v["id"], prazo=prazo.isoformat())
    assert rodar(db, prazo - timedelta(days=16)) == []
    d = rodar(db, prazo - timedelta(days=15))
    assert [(a.tipo, a.para, a.status) for a in d] == [("debito", "equipe", "alerta")]
    assert "vence em 15 dias" in d[0].texto and "R$ 410,00" in d[0].texto
    assert "não vai à venda" in d[0].texto
    assert rodar(db, prazo - timedelta(days=15)) == []  # idempotente
    assert rodar(db, prazo - timedelta(days=10)) == []
    d = rodar(db, prazo - timedelta(days=7))
    assert len(d) == 1 and "vence em 7 dias" in d[0].texto
    assert rodar(db, prazo - timedelta(days=1)) == []
    d = rodar(db, prazo)
    assert len(d) == 1 and "vence hoje" in d[0].texto
    assert rodar(db, prazo + timedelta(days=3)) == []
    assert db.scalar(select(func.count(AvisoLinha.id))) == 3
    # Os alertas aparecem no painel (pendências) e na linha do veículo
    avisos = dono.get("/linha/pendencias").json()["avisos"]
    assert len(avisos) == 3 and {a["tipo"] for a in avisos} == {"debito"}
    assert len(dono.get(f"/veiculos/{v['id']}/linha").json()["avisos"]) == 3


def test_debito_cadastrado_em_cima_do_prazo_nao_manda_alertas_atrasados(dono, db):
    v = novo_veiculo(dono, situacao="documentacao")
    debito(dono, v["id"], prazo=(hoje() + timedelta(days=3)).isoformat())
    d = rodar(db, hoje())
    assert len(d) == 1 and "vence em 3 dias" in d[0].texto  # só o de 7 dias, não o de 15


def test_prazo_do_debito_adiado_rearma_os_alertas(dono, db):
    v = novo_veiculo(dono, situacao="documentacao")
    d = debito(dono, v["id"], prazo=(hoje() + timedelta(days=5)).isoformat())["debitos"][0]
    assert len(rodar(db, hoje())) == 1
    novo_prazo = hoje() + timedelta(days=40)
    dono.patch(f"/veiculos/{v['id']}/debitos/{d['id']}", json={"prazo": novo_prazo.isoformat()})
    assert rodar(db, hoje()) == []
    assert len(rodar(db, novo_prazo - timedelta(days=15))) == 1


def test_debito_pago_nao_alerta(dono, db):
    v = novo_veiculo(dono, situacao="documentacao")
    d = debito(dono, v["id"], prazo=hoje().isoformat())["debitos"][0]
    dono.post(f"/veiculos/{v['id']}/debitos/{d['id']}/pagar", json={})
    assert rodar(db, hoje()) == []


# ---------- transferência


@pytest.fixture
def todos_os_dias(dono):
    assert dono.put("/cobranca/regua/horario", json=TODOS_OS_DIAS).status_code == 200


def test_lembretes_da_transferencia_nos_dias_10_20_25_e_alerta_no_30(dono, db, todos_os_dias):
    v = novo_veiculo(dono)
    venda = nova_venda(dono, v["id"])
    d0 = hoje()
    canal = CanalFalso()
    assert rodar(db, d0 + timedelta(days=9), canal=canal) == []
    d = rodar(db, d0 + timedelta(days=10), canal=canal)
    assert [(a.para, a.status) for a in d] == [("comprador", "registrado")]
    prazo = (d0 + timedelta(days=30)).strftime("%d/%m/%Y")
    assert d[0].texto.startswith("Olá, Maria! Aqui é da RC Motos.")
    assert prazo in d[0].texto and "Honda CG 160 Fan" in d[0].texto
    assert rodar(db, d0 + timedelta(days=10), canal=canal) == []  # uma vez só
    assert rodar(db, d0 + timedelta(days=15), canal=canal) == []
    d = rodar(db, d0 + timedelta(days=20), canal=canal)
    assert len(d) == 1 and "vence em 10 dias" in d[0].texto and "ABC1D23" in d[0].texto
    d = rodar(db, d0 + timedelta(days=25), canal=canal)
    assert len(d) == 1 and "faltam 5 dias" in d[0].texto
    assert rodar(db, d0 + timedelta(days=29), canal=canal) == []
    d = rodar(db, d0 + timedelta(days=30), canal=canal)
    assert [(a.para, a.status) for a in d] == [("equipe", "alerta")]
    assert "Prazo de transferência vencido" in d[0].texto
    assert rodar(db, d0 + timedelta(days=40), canal=canal) == []

    assert [m.assunto for m in canal.enviadas] == ["transferencia"] * 3
    assert {m.telefone for m in canal.enviadas} == {"86999990001"}
    assert all(m.venda_id == venda["id"] and m.parcela_id is None for m in canal.enviadas)
    gravados = db.scalars(select(AvisoLinha).order_by(AvisoLinha.id)).all()
    assert [(a.para, a.canal, a.status) for a in gravados] == [
        ("comprador", "registro", "registrado"),
        ("comprador", "registro", "registrado"),
        ("comprador", "registro", "registrado"),
        ("equipe", "interno", "alerta"),
    ]


def test_transferencia_feita_para_os_lembretes(dono, db, todos_os_dias):
    v = novo_veiculo(dono)
    venda = nova_venda(dono, v["id"])
    canal = CanalFalso()
    assert len(rodar(db, hoje() + timedelta(days=10), canal=canal)) == 1
    r = dono.put(
        f"/linha/vendas/{venda['id']}/transferencia",
        json={"transferido_em": hoje().isoformat(), "observacao": "Comprador mandou o CRLV."},
    )
    assert r.status_code == 200
    assert r.json()["pos_venda"]["transferido_em"] == hoje().isoformat()
    assert "transferencia" not in tipos(r.json())
    assert rodar(db, hoje() + timedelta(days=20), canal=canal) == []
    assert rodar(db, hoje() + timedelta(days=30), canal=canal) == []
    futura = (hoje() + timedelta(days=1)).isoformat()
    r = dono.put(f"/linha/vendas/{venda['id']}/transferencia", json={"transferido_em": futura})
    assert r.status_code == 422


def test_mensagem_ao_comprador_respeita_o_horario_comercial(dono, db):
    # Horário padrão: seg a sex, 9h às 18h. O alerta interno sai a qualquer hora.
    v = novo_veiculo(dono)
    nova_venda(dono, v["id"])
    dia = hoje() + timedelta(days=10)
    while dia.weekday() > 4:
        dia += timedelta(days=1)
    canal = CanalFalso()
    noite = datetime(dia.year, dia.month, dia.day, 20, tzinfo=FUSO)
    assert rodar(db, dia, momento=noite, canal=canal) == []
    manha = datetime(dia.year, dia.month, dia.day, 10, tzinfo=FUSO)
    assert len(rodar(db, dia, momento=manha, canal=canal)) == 1  # ainda é a vez do dia 10
    vencido = hoje() + timedelta(days=30)
    d = rodar(db, vencido, momento=datetime(2026, 1, 1, 23, tzinfo=FUSO), canal=canal)
    assert [a.para for a in d] == ["equipe"]


def test_comprador_sem_telefone_fica_registrado(dono, db, todos_os_dias):
    v = novo_veiculo(dono)
    nova_venda(dono, v["id"], cliente_novo={"nome": "Sem Telefone"})
    d = rodar(db, hoje() + timedelta(days=10), canal=CanalFalso())
    assert d[0].status == "sem_telefone"


def test_simulacao_nao_grava_nada(dono, db, todos_os_dias):
    v = novo_veiculo(dono, situacao="documentacao")
    debito(dono, v["id"])
    nova_venda(dono, novo_veiculo(dono, placa="AAA1A11")["id"])
    avisos = linha.simular(db, hoje(), hoje() + timedelta(days=31))
    assert [a.tipo for a in avisos].count("transferencia") == 4
    assert [a.tipo for a in avisos].count("debito") == 3
    assert {a.status for a in avisos if a.para == "comprador"} == {"simulado"}
    assert db.scalar(select(func.count(AvisoLinha.id))) == 0


def test_lembretes_editaveis_pelo_dono(dono, gerente, db, todos_os_dias):
    assert gerente.get("/linha/configuracao").status_code == 403
    cfg = dono.get("/linha/configuracao").json()
    assert [e["dias"] for e in cfg["etapas"]] == [10, 20, 25, 30]
    assert cfg["canal"] == "registro"
    dez = cfg["etapas"][0]
    url = f"/linha/transferencia/etapas/{dez['id']}"
    r = dono.patch(url, json={"texto": "Oi {primeiro_nome}, prazo {nada}"})
    assert r.status_code == 422 and "{nada}" in r.json()["detail"]
    assert dono.patch(url, json={"dias": 20}).status_code == 409
    alerta = cfg["etapas"][-1]
    r = dono.patch(f"/linha/transferencia/etapas/{alerta['id']}", json={"dias": 15})
    assert r.status_code == 422
    r = dono.patch(url, json={"texto": "Oi {primeiro_nome}! Prazo: {prazo}.", "dias": 5})
    assert r.status_code == 200
    v = novo_veiculo(dono)
    nova_venda(dono, v["id"])
    d = rodar(db, hoje() + timedelta(days=5), canal=CanalFalso())
    prazo = (hoje() + timedelta(days=30)).strftime("%d/%m/%Y")
    assert d[0].texto == f"Oi Maria! Prazo: {prazo}."
    r = dono.patch(f"/linha/transferencia/etapas/{cfg['etapas'][1]['id']}", json={"ativa": False})
    assert r.json()["etapas"][1]["ativa"] is False
    assert rodar(db, hoje() + timedelta(days=20), canal=CanalFalso()) == []
    assert (
        db.scalar(select(func.count(AuditLog.id)).where(AuditLog.entidade == "etapa_transferencia"))
        >= 2
    )


# ---------- notificação extrajudicial


def test_notificacao_preenchida_com_os_dados_da_venda(dono, vendedor):
    v = novo_veiculo(dono, chassi="9BWZZZ377VT004251", renavam="123456789", cor="Vermelha")
    venda = nova_venda(
        dono,
        v["id"],
        data_venda=(hoje() - timedelta(days=35)).isoformat(),
        cliente_novo={
            "nome": "João da Silva",
            "cpf_cnpj": gerar_cpf(123456789),
            "endereco": "Rua A, 10, Teresina",
        },
    )
    r = dono.get(f"/linha/vendas/{venda['id']}/notificacao")
    assert r.status_code == 200
    n = r.json()
    assert n["provisorio"] is True
    assert n["modelo"].startswith("MODELO PROVISÓRIO — substituir pelo modelo do advogado")
    assert "{comprador}" in n["modelo"] and "{cnpj}" in n["modelo"]
    assert n["vencido"] is True
    valores = n["valores"]
    assert valores["comprador"] == "João da Silva"
    assert valores["cpf"] == "123.456.789-09"
    assert valores["endereco_comprador"] == "Rua A, 10, Teresina"
    assert valores["placa"] == "ABC-1D23"
    assert valores["chassi"] == "9BWZZZ377VT004251"
    assert valores["renavam"] == "00123456789"
    assert valores["veiculo"] == "Honda CG 160 Fan 2022/2022"
    assert valores["data_venda"] == (hoje() - timedelta(days=35)).strftime("%d/%m/%Y")
    assert valores["prazo"] == (hoje() - timedelta(days=5)).strftime("%d/%m/%Y")
    assert valores["dias_vencido"] == "5"
    assert "cnpj" in n["variaveis"] and "loja" in n["variaveis"]  # a página preenche (LOJA_*)
    assert vendedor.get(f"/linha/vendas/{venda['id']}/notificacao").status_code == 403


def test_modelo_da_notificacao_vem_da_biblioteca(dono, gerente, vendedor, db):
    url = "/configuracoes/modelos"
    assert (
        vendedor.post(url, json={"tipo": "notificacao", "nome": "x", "texto": "x"}).status_code
        == 403
    )
    r = gerente.post(
        url,
        json={
            "tipo": "notificacao",
            "nome": "Advogado",
            "texto": "Notificamos {comprador} sobre {inventada}.",
        },
    )
    assert r.status_code == 422 and "{inventada}" in r.json()["detail"]
    r = gerente.post(
        url,
        json={
            "tipo": "notificacao",
            "nome": "Advogado",
            "texto": "NOTIFICAÇÃO\n{loja} notifica {comprador} ({cpf}).",
            "padrao": True,
        },
    )
    assert r.status_code == 201 and r.json()["padrao"] is True
    v = novo_veiculo(dono)
    venda = nova_venda(dono, v["id"])
    n = dono.get(f"/linha/vendas/{venda['id']}/notificacao").json()
    assert n["modelo"].startswith("NOTIFICAÇÃO") and n["provisorio"] is False
    assert [o["nome"] for o in n["opcoes"]] == ["Advogado", "Provisório do sistema"]
    # o provisório continua disponível na emissão
    n = dono.get(f"/linha/vendas/{venda['id']}/notificacao?provisorio=true").json()
    assert n["provisorio"] is True and n["modelo_id"] is None
    # voltar ao provisório
    gerente.post(f"{url}/tipos/notificacao/provisorio")
    n = dono.get(f"/linha/vendas/{venda['id']}/notificacao").json()
    assert n["provisorio"] is True
    assert (
        db.scalar(select(func.count(AuditLog.id)).where(AuditLog.entidade == "modelo_documento"))
        >= 2
    )


# ---------- gravame


def test_aviso_de_baixa_do_gravame_na_ultima_parcela_uma_vez_so(
    dono,
    financeiro,
    anonimo,
    asaas_falso,  # noqa: F811
    db,
):
    venda = venda_parcelada(dono)
    r = financeiro.put(
        f"/linha/vendas/{venda['id']}/gravame",
        json={
            "situacao": "registrado",
            "contrato": "B3-2026-0001",
            "registrado_em": hoje().isoformat(),
        },
    )
    assert r.status_code == 200, r.text
    pos = r.json()["pos_venda"]
    assert pos["gravame_situacao"] == "registrado" and pos["gravame_plataforma"] == "B3"
    assert pos["tem_carne"] is True and pos["carne_quitado"] is False

    def pagar(numero: int, evento: str):
        pagamento = asaas_falso.pagar(asaas_falso.da_parcela(numero)["id"])
        assert webhook(anonimo, evento, "PAYMENT_RECEIVED", pagamento).status_code == 200

    pagar(1, "evt_1")
    pagar(2, "evt_2")
    assert db.scalar(select(func.count(AvisoLinha.id))) == 0
    pagar(3, "evt_3")
    avisos = db.scalars(select(AvisoLinha)).all()
    assert [(a.tipo, a.para, a.venda_id) for a in avisos] == [("gravame", "equipe", venda["id"])]
    assert "fazer a baixa do gravame na Tecnobank" in avisos[0].texto
    assert "B3-2026-0001" in avisos[0].texto
    linha_out = dono.get(f"/veiculos/{venda['veiculo']['id']}/linha").json()
    assert linha_out["pos_venda"]["gravame_situacao"] == "baixa_pendente"
    assert linha_out["pos_venda"]["carne_quitado"] is True
    assert "gravame" in tipos(linha_out)
    painel = dono.get("/linha/pendencias").json()
    assert any(p["tipo"] == "gravame" for p in painel["pendencias"])
    # O mesmo pagamento de novo (outro evento) e a conciliação não avisam de novo
    pagar(3, "evt_3b")
    assert dono.post("/cobranca/conciliar").status_code == 200
    assert db.scalar(select(func.count(AvisoLinha.id))) == 1
    # Baixa feita na Tecnobank: some a pendência
    r = financeiro.put(
        f"/linha/vendas/{venda['id']}/gravame",
        json={"situacao": "baixado", "contrato": "B3-2026-0001"},
    )
    assert r.json()["pos_venda"]["gravame_baixado_em"] == hoje().isoformat()
    assert "gravame" not in tipos(r.json())
    assert (
        db.scalar(
            select(func.count(AuditLog.id)).where(
                AuditLog.entidade == "pos_venda", AuditLog.veiculo_id == venda["veiculo"]["id"]
            )
        )
        >= 3
    )


def test_gravame_registrado_depois_da_quitacao_ja_fica_para_baixar(
    dono,
    anonimo,
    asaas_falso,  # noqa: F811
    db,
):
    venda = venda_parcelada(dono, parcelas=2)
    for numero in (1, 2):
        pagamento = asaas_falso.pagar(asaas_falso.da_parcela(numero)["id"])
        webhook(anonimo, f"evt_{numero}", "PAYMENT_RECEIVED", pagamento)
    assert db.scalar(select(func.count(AvisoLinha.id))) == 0  # sem gravame registrado
    r = dono.put(f"/linha/vendas/{venda['id']}/gravame", json={"situacao": "registrado"})
    assert r.json()["pos_venda"]["gravame_situacao"] == "baixa_pendente"
    assert db.scalar(select(func.count(AvisoLinha.id))) == 1


def test_gravame_so_em_venda_com_alienacao(dono):
    v = novo_veiculo(dono)
    venda = nova_venda(dono, v["id"])  # à vista
    r = dono.put(f"/linha/vendas/{venda['id']}/gravame", json={"situacao": "registrado"})
    assert r.status_code == 422
    v2 = novo_veiculo(dono, placa="AAA1A11")
    financiada = nova_venda(dono, v2["id"], forma="financiado_banco", banco="Banco X")
    r = dono.put(
        f"/linha/vendas/{financiada['id']}/gravame",
        json={"situacao": "registrado", "credor": "Banco X"},
    )
    pos = r.json()["pos_venda"]
    assert pos["gravame_situacao"] == "registrado" and pos["tem_carne"] is False


# ---------- RENAVE


def test_renave_entrada_e_saida(dono, vendedor):
    v = novo_veiculo(dono)
    assert "renave_entrada" in tipos(dono.get(f"/veiculos/{v['id']}/linha").json())
    url = f"/veiculos/{v['id']}/renave"
    corpo = {"feita_em": hoje().isoformat(), "protocolo": "RNV-123"}
    assert vendedor.put(f"{url}/entrada", json=corpo).status_code == 403
    r = dono.put(f"{url}/entrada", json=corpo)
    assert r.json()["renave"]["entrada_em"] == hoje().isoformat()
    assert r.json()["renave"]["entrada_protocolo"] == "RNV-123"
    assert "renave_entrada" not in tipos(r.json())
    assert dono.put(f"{url}/saida", json=corpo).status_code == 409  # sem venda
    nova_venda(dono, v["id"])
    linha_out = dono.get(f"/veiculos/{v['id']}/linha").json()
    assert "renave_saida" in tipos(linha_out)
    assert any(
        p["tipo"] == "renave_saida" for p in dono.get("/linha/pendencias").json()["pendencias"]
    )
    r = dono.put(f"{url}/saida", json={"feita_em": hoje().isoformat()})
    assert r.json()["renave"]["saida_em"] == hoje().isoformat()
    assert "renave_saida" not in tipos(r.json())


# ---------- permissões, pendências e audit log


def test_quem_ve_e_quem_mexe(dono, gerente, financeiro, vendedor, db):
    v = novo_veiculo(dono)
    venda = nova_venda(dono, v["id"], data_venda=(hoje() - timedelta(days=35)).isoformat())
    debito(dono, v["id"])
    # Vendedor: vê a linha e o quadro, sem pós-venda nem valores; não mexe
    lv = vendedor.get(f"/veiculos/{v['id']}/linha").json()
    assert lv["pos_venda"] is None and lv["debitos"][0]["valor"] is None
    assert "transferencia" not in tipos(lv)
    assert (
        vendedor.post(
            f"/veiculos/{v['id']}/debitos",
            json={
                "tipo": "multa",
                "descricao": "Multa",
                "valor": "100",
                "prazo": hoje().isoformat(),
            },
        ).status_code
        == 403
    )
    corpo = {"transferido_em": hoje().isoformat()}
    assert vendedor.put(f"/linha/vendas/{venda['id']}/transferencia", json=corpo).status_code == 403
    # Financeiro: pós-venda sim, débitos não (e sem valor de custo)
    lf = financeiro.get(f"/veiculos/{v['id']}/linha").json()
    assert lf["pos_venda"]["dias_para_o_prazo"] == -5
    assert lf["debitos"][0]["valor"] is None
    assert "transferencia" in tipos(lf)
    assert (
        financeiro.post(
            f"/veiculos/{v['id']}/debitos/{lf['debitos'][0]['id']}/pagar", json={}
        ).status_code
        == 403
    )
    # Gerente: tudo da linha, menos a configuração
    lg = gerente.get(f"/veiculos/{v['id']}/linha").json()
    assert lg["debitos"][0]["valor"] == "410.00"
    assert gerente.put(f"/linha/vendas/{venda['id']}/transferencia", json=corpo).status_code == 200
    eu = financeiro.get("/auth/eu").json()["permissoes"]
    assert "linha.pos_venda" in eu
    assert "linha.pos_venda" not in vendedor.get("/auth/eu").json()["permissoes"]


def test_pendencias_do_painel(dono, db):
    v1 = novo_veiculo(dono, situacao="documentacao", placa="AAA1A11")
    debito(dono, v1["id"], prazo=(hoje() + timedelta(days=5)).isoformat())
    v2 = novo_veiculo(dono, situacao="documentacao", placa="BBB2B22")
    debito(dono, v2["id"], prazo=(hoje() + timedelta(days=60)).isoformat())  # longe: fora
    v3 = novo_veiculo(dono, placa="CCC3C33")
    nova_venda(dono, v3["id"], data_venda=(hoje() - timedelta(days=33)).isoformat())
    v4 = novo_veiculo(dono, placa="DDD4D44")
    nova_venda(dono, v4["id"], data_venda=(hoje() - timedelta(days=2)).isoformat())  # longe
    p = dono.get("/linha/pendencias").json()["pendencias"]
    por_tipo = {(x["tipo"], x["veiculo_id"]): x for x in p}
    assert por_tipo[("debito", v1["id"])]["gravidade"] == "laranja"
    assert ("debito", v2["id"]) not in por_tipo
    transf = por_tipo[("transferencia", v3["id"])]
    assert transf["gravidade"] == "vermelho" and "venceu há 3 dias" in transf["titulo"]
    assert ("transferencia", v4["id"]) not in por_tipo
    assert p[0]["gravidade"] == "vermelho"  # mais graves primeiro
    assert {"renave_entrada", "renave_saida"} <= {x["tipo"] for x in p}


def test_audit_log_da_linha(dono, db):
    v = novo_veiculo(dono, situacao="documentacao")
    d = debito(dono, v["id"])["debitos"][0]
    dono.post(f"/veiculos/{v['id']}/debitos/{d['id']}/pagar", json={})
    dono.put(f"/veiculos/{v['id']}/renave/entrada", json={"feita_em": hoje().isoformat()})
    linhas = db.scalars(
        select(AuditLog).where(AuditLog.veiculo_id == v["id"]).order_by(AuditLog.id)
    ).all()
    acoes = [(a.acao, a.entidade) for a in linhas]
    assert ("criou", "debito") in acoes
    assert ("alterou", "debito") in acoes
    assert ("criou", "custo") in acoes  # o custo do débito pago
    assert ("alterou", "veiculo") in acoes  # RENAVE
    pago = next(a for a in linhas if a.acao == "alterou" and a.entidade == "debito")
    assert pago.alteracoes["situacao"] == {"de": "aberto", "para": "pago"}
    assert pago.usuario_nome == "Dono" and pago.resumo == "débito: IPVA 2026"
    historico = dono.get(f"/veiculos/{v['id']}/historico").json()
    assert any(e["entidade"] == "debito" for e in historico)
    assert Decimal(dono.get(f"/veiculos/{v['id']}").json()["total_custos"]) == Decimal("410")
