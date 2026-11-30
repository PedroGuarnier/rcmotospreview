"""Régua de cobrança: cada etapa no dia certo, pausas, horário comercial e idempotência.

"Hoje" é parâmetro da régua: os testes andam no calendário sem esperar.
"""

from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

import pytest
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError

from app import regua
from app.canais import Mensagem, ResultadoEnvio
from app.models import DisparoRegua, EventoCobranca, Parcela
from app.tempo import hoje
from tests.asaas_falso import gerar_cpf
from tests.conftest import novo_veiculo
from tests.test_cobranca import asaas_falso, venda_parcelada, webhook  # noqa: F401

FUSO = ZoneInfo("America/Fortaleza")
TODOS_OS_DIAS = {"dias_semana": [0, 1, 2, 3, 4, 5, 6], "hora_inicio": 9, "hora_fim": 18}


@pytest.fixture
def cenario(dono, asaas_falso, db):  # noqa: F811
    """Venda em 3x, régua todos os dias. Devolve (venda, parcela 1, vencimento da 1ª)."""
    assert dono.put("/cobranca/regua/horario", json=TODOS_OS_DIAS).status_code == 200
    venda = venda_parcelada(dono)
    parcela = db.scalar(select(Parcela).where(Parcela.venda_id == venda["id"], Parcela.numero == 1))
    return venda, parcela, parcela.vencimento


def rodar(db, dia: date) -> list[regua.Disparo]:
    db.expire_all()
    return regua.rodar_regua(db, dia)


def etapas(disparos) -> list[tuple[str, int, str]]:
    return [(d.parcela, d.etapa_dias, d.status) for d in disparos]


def test_cada_etapa_no_seu_dia_uma_vez_so(cenario, db):
    venda, parcela, venc = cenario
    assert rodar(db, venc - timedelta(days=4)) == []

    d = rodar(db, venc - timedelta(days=3))
    assert etapas(d) == [("1/3", -3, "registrado")]
    texto = d[0].texto
    assert texto.startswith("Olá, Cliente! Aqui é da RC Motos.")
    assert "vence em 3 dias" in texto
    assert "R$ 3.000,00" in texto
    assert venc.strftime("%d/%m/%Y") in texto
    assert "00020126PIX-" in texto  # Pix copia e cola do Asaas
    assert "https://sandbox.asaas.com/i/" in texto

    assert rodar(db, venc - timedelta(days=3)) == []  # mesma etapa não dispara de novo
    assert rodar(db, venc - timedelta(days=1)) == []  # ainda é a vez do D−3, que já foi

    d = rodar(db, venc)
    assert etapas(d) == [("1/3", 0, "registrado")]
    assert "vence hoje" in d[0].texto
    assert rodar(db, venc + timedelta(days=1)) == []
    d = rodar(db, venc + timedelta(days=2))
    assert etapas(d) == [("1/3", 2, "registrado")]
    assert "venceu há 2 dias" in d[0].texto
    assert etapas(rodar(db, venc + timedelta(days=5))) == [("1/3", 5, "registrado")]
    d = rodar(db, venc + timedelta(days=7))
    assert etapas(d) == [("1/3", 7, "ligacao_pendente")]
    db.refresh(parcela)
    assert parcela.ligacao_pendente
    d = rodar(db, venc + timedelta(days=15))
    assert etapas(d) == [("1/3", 15, "alerta")]
    assert "há 15 dias" in d[0].texto
    assert rodar(db, venc + timedelta(days=20)) == []  # nada novo (a 2ª ainda não chegou)

    assert db.scalar(select(func.count(DisparoRegua.id))) == 6
    tipos = db.scalars(select(EventoCobranca.tipo).where(EventoCobranca.origem == "regua")).all()
    assert tipos.count("regua_mensagem") == 4
    assert tipos.count("regua_ligacao") == 1
    assert tipos.count("regua_alerta_interno") == 1


def test_etapa_perdida_dispara_no_dia_seguinte_mas_atropelada_nao(cenario, db):
    _, _, venc = cenario
    # A régua não rodou no D+2: dispara no D+3 (ainda é a vez dela)
    assert etapas(rodar(db, venc + timedelta(days=3))) == [("1/3", 2, "registrado")]
    # Primeira execução já no D+16: só o alerta interno, sem rajada das anteriores
    assert etapas(rodar(db, venc + timedelta(days=16))) == [("1/3", 15, "alerta")]


def test_parcela_paga_nao_recebe_nada(cenario, db, anonimo, asaas_falso):  # noqa: F811
    _, parcela, venc = cenario
    pagamento = asaas_falso.pagar(parcela.asaas_id)
    webhook(anonimo, "evt_pago", "PAYMENT_RECEIVED", pagamento)
    assert rodar(db, venc + timedelta(days=2)) == []


def test_promessa_pausa_e_quebrada_retoma(cenario, db, dono):
    _, parcela, venc = cenario
    # Simula o dia: promessa feita no D+1 até o D+6
    parcela.promessa_ate = venc + timedelta(days=6)
    db.commit()
    assert rodar(db, venc + timedelta(days=2)) == []
    assert rodar(db, venc + timedelta(days=5)) == []
    # Passou a promessa sem pagamento: a régua volta na etapa da vez
    assert etapas(rodar(db, venc + timedelta(days=7))) == [("1/3", 7, "ligacao_pendente")]


@pytest.mark.parametrize("pausa", ["humano", "contestacao", "optout"])
def test_pausas_param_mensagem_mas_nao_o_alerta_interno(cenario, db, dono, pausa):
    venda, parcela, venc = cenario
    if pausa == "humano":
        dono.post(f"/cobranca/vendas/{venda['id']}/pausar", json={"motivo": "Dono assumiu"})
    elif pausa == "contestacao":
        dono.post(f"/cobranca/parcelas/{parcela.id}/contestacao", json={"motivo": "Diz que pagou"})
    else:
        dono.post(f"/cobranca/clientes/{venda['cliente']['id']}/optout", json={"ativo": True})
    assert rodar(db, venc) == []
    assert rodar(db, venc + timedelta(days=7)) == []  # ligação também pausa
    assert etapas(rodar(db, venc + timedelta(days=15))) == [("1/3", 15, "alerta")]


def test_retomar_a_regua_volta_na_etapa_da_vez(cenario, db, dono):
    venda, _, venc = cenario
    dono.post(f"/cobranca/vendas/{venda['id']}/pausar", json={})
    assert rodar(db, venc + timedelta(days=2)) == []
    dono.post(f"/cobranca/vendas/{venda['id']}/retomar")
    assert etapas(rodar(db, venc + timedelta(days=3))) == [("1/3", 2, "registrado")]


def test_horario_comercial_e_dias_uteis(dono, asaas_falso, db):  # noqa: F811
    venda_parcelada(dono)
    parcela = db.scalar(select(Parcela).where(Parcela.numero == 1))
    # Horário padrão: seg a sex, 9h às 18h
    vencimento = parcela.vencimento
    # Acha uma segunda e um sábado para o D0 cair neles
    segunda = vencimento + timedelta(days=(7 - vencimento.weekday()) % 7)
    sabado = segunda + timedelta(days=5)
    parcela.vencimento = segunda
    db.commit()

    cedo = datetime.combine(segunda, datetime.min.time(), FUSO).replace(hour=8, minute=59)
    assert regua.rodar_regua(db, segunda, momento=cedo) == []
    tarde = cedo.replace(hour=18, minute=0)
    assert regua.rodar_regua(db, segunda, momento=tarde) == []
    horario = cedo.replace(hour=10)
    assert [d.etapa_dias for d in regua.rodar_regua(db, segunda, momento=horario)] == [0]

    # Sábado não roda; feriado configurado também não
    assert (
        regua.rodar_regua(
            db,
            sabado,
            momento=horario.replace(day=sabado.day, month=sabado.month, year=sabado.year),
        )
        == []
    )
    terca = segunda + timedelta(days=1)
    dono.put(
        "/cobranca/regua/horario",
        json={
            "dias_semana": [0, 1, 2, 3, 4],
            "hora_inicio": 9,
            "hora_fim": 18,
            "feriados": [terca.isoformat()],
        },
    )
    db.expire_all()
    assert regua.rodar_regua(db, terca) == []  # feriado
    cfg = regua.configuracao(db)
    assert not regua.dia_util(cfg, terca)
    assert regua.dia_util(cfg, terca + timedelta(days=1))


def test_disparo_e_unico_no_banco(cenario, db):
    _, parcela, venc = cenario
    rodar(db, venc)
    disparo = db.scalar(select(DisparoRegua))
    db.add(
        DisparoRegua(
            parcela_id=parcela.id,
            etapa_id=disparo.etapa_id,
            dia=venc,
            acao=disparo.acao,
            canal="registro",
            status="registrado",
            texto="duplicado",
        )
    )
    with pytest.raises(IntegrityError):
        db.commit()
    db.rollback()


def test_duas_execucoes_ao_mesmo_tempo_uma_espera(cenario):
    with regua.trava() as primeira:
        with regua.trava() as segunda:
            assert primeira and not segunda
    with regua.trava() as depois:
        assert depois


def test_cliente_sem_telefone_fica_registrado(dono, asaas_falso, db):  # noqa: F811
    dono.put("/cobranca/regua/horario", json=TODOS_OS_DIAS)
    v = novo_veiculo(dono)
    venc = hoje() + timedelta(days=10)
    r = dono.post(
        "/vendas",
        json={
            "veiculo_id": v["id"],
            "cliente_novo": {"nome": "Cliente Teste RC Sem Fone", "cpf_cnpj": gerar_cpf(4242)},
            "valor": "3000",
            "forma": "parcelado_loja",
            "numero_parcelas": 2,
            "valor_parcela": "1500",
            "primeiro_vencimento": venc.isoformat(),
        },
    )
    assert r.status_code == 201
    parcela = db.scalar(select(Parcela).where(Parcela.numero == 1))
    assert etapas(rodar(db, parcela.vencimento)) == [("1/2", 0, "sem_telefone")]


def test_canal_recebe_a_mensagem(cenario, db):
    _, _, venc = cenario

    class CanalFalso:
        nome = "falso"
        enviadas: list[Mensagem] = []

        def enviar(self, mensagem):
            self.enviadas.append(mensagem)
            return ResultadoEnvio("enviado", "ok")

    canal = CanalFalso()
    disparos = regua.rodar_regua(db, venc, canal=canal)
    assert [d.status for d in disparos] == ["enviado"]
    assert canal.enviadas[0].telefone == "86999990001"
    assert "vence hoje" in canal.enviadas[0].texto


# ---------- configuração e simulação


def test_regua_padrao_e_edicao_pelo_dono(dono):
    r = dono.get("/cobranca/regua").json()
    assert [e["dias"] for e in r["etapas"]] == [-3, 0, 2, 5, 7, 15]
    assert [e["acao"] for e in r["etapas"]][-2:] == ["ligacao", "alerta_interno"]
    assert r["horario"] == {
        "dias_semana": [0, 1, 2, 3, 4],
        "hora_inicio": 9,
        "hora_fim": 18,
        "feriados": [],
    }
    assert "pix" in r["variaveis"]
    assert r["canal"] == "registro"

    d2 = next(e for e in r["etapas"] if e["dias"] == 2)
    r = dono.patch(
        f"/cobranca/regua/etapas/{d2['id']}", json={"texto": "Oi {primeiro_nome}, {xyz}"}
    )
    assert r.status_code == 422
    assert "{xyz}" in r.json()["detail"]
    r = dono.patch(f"/cobranca/regua/etapas/{d2['id']}", json={"dias": 5})
    assert r.status_code == 409
    r = dono.patch(
        f"/cobranca/regua/etapas/{d2['id']}",
        json={"dias": 3, "texto": "Oi {primeiro_nome}: {valor}"},
    )
    assert r.status_code == 200
    assert [e["dias"] for e in r.json()["etapas"]] == [-3, 0, 3, 5, 7, 15]
    r = dono.post(
        "/cobranca/regua/etapas",
        json={
            "dias": 30,
            "nome": "Último aviso",
            "acao": "alerta_interno",
            "texto": "{nome} 30 dias",
        },
    )
    assert r.status_code == 201
    nova = next(e for e in r.json()["etapas"] if e["dias"] == 30)
    assert dono.delete(f"/cobranca/regua/etapas/{nova['id']}").status_code == 200
    r = dono.put(
        "/cobranca/regua/horario", json={"dias_semana": [0], "hora_inicio": 18, "hora_fim": 9}
    )
    assert r.status_code == 422


def test_etapa_que_ja_disparou_nao_e_excluida(cenario, db, dono):
    _, _, venc = cenario
    rodar(db, venc)
    etapa = db.scalar(select(DisparoRegua.etapa_id))
    assert dono.delete(f"/cobranca/regua/etapas/{etapa}").status_code == 409
    r = dono.patch(f"/cobranca/regua/etapas/{etapa}", json={"ativa": False})
    assert r.status_code == 200


def test_texto_editado_vale_no_proximo_disparo(cenario, db, dono):
    _, _, venc = cenario
    etapa = next(e for e in dono.get("/cobranca/regua").json()["etapas"] if e["dias"] == 0)
    dono.patch(
        f"/cobranca/regua/etapas/{etapa['id']}",
        json={
            "texto": "{primeiro_nome}, parcela {numero}/{total_parcelas}: "
            "{valor} {situacao_vencimento}."
        },
    )
    assert rodar(db, venc)[0].texto == "Cliente, parcela 1/3: R$ 3.000,00 vence hoje."


def test_simulacao_mostra_e_nao_grava(cenario, db, dono):
    _, _, venc = cenario
    r = dono.post(
        "/cobranca/regua/simular",
        json={
            "desde": (venc - timedelta(days=5)).isoformat(),
            "ate": (venc + timedelta(days=20)).isoformat(),
        },
    )
    assert r.status_code == 200, r.text
    primeira = [(d["etapa_dias"], d["status"]) for d in r.json() if d["parcela"] == "1/3"]
    assert primeira == [
        (-3, "simulado"),
        (0, "simulado"),
        (2, "simulado"),
        (5, "simulado"),
        (7, "ligacao_pendente"),
        (15, "alerta"),
    ]
    assert r.json()[0]["dia"] == (venc - timedelta(days=3)).isoformat()
    # Nada ficou no banco
    assert db.scalar(select(func.count(DisparoRegua.id))) == 0
    db.expire_all()
    assert not db.scalar(select(Parcela).where(Parcela.numero == 1)).ligacao_pendente


def test_simulacao_recusada_em_producao_e_para_quem_nao_e_dono(dono, financeiro, monkeypatch):
    from app.config import obter_config

    corpo = {"ate": "2026-12-31"}
    assert financeiro.post("/cobranca/regua/simular", json=corpo).status_code == 403
    monkeypatch.setattr(obter_config(), "ambiente", "producao")
    assert dono.post("/cobranca/regua/simular", json=corpo).status_code == 403


def test_simulacao_pelo_comando(cenario, capsys):
    from app import tarefas

    _, _, venc = cenario
    tarefas.main(
        ["--simular-ate", (venc + timedelta(days=2)).isoformat(), "--desde", venc.isoformat()]
    )
    saida = capsys.readouterr().out
    assert "simulação: nada foi gravado" in saida
    assert "Vence hoje (D+0): seria enviada" in saida
    assert "venceu há 2 dias" in saida
