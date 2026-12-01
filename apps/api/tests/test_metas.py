"""Metas mensais por vendedor: definição pelo dono, progresso, cópia e visibilidade por perfil."""

from app.despesas import somar_meses
from app.models import Perfil, RegraComissao
from app.tempo import hoje
from tests.conftest import cliente_logado, criar_usuario, nova_venda, novo_veiculo


def _mes(dia) -> str:
    return dia.strftime("%Y-%m")


def test_meta_progresso_e_visibilidade(dono, gerente, financeiro, vendedor, usuario_vendedor):
    mes = hoje().replace(day=1)
    outro = criar_usuario(
        Perfil.vendedor,
        "vendedor2@teste.com",
        nome="Ana",
        comissao_regra=RegraComissao.valor_fixo,
        comissao_valor=150,
    )
    api_outro = cliente_logado(outro)

    # só o dono define
    meta = {"quantidade": 4, "faturamento": "60000", "quantidade_moto": 3, "quantidade_carro": 1}
    caminho = f"/metas/{usuario_vendedor.id}/{_mes(mes)}"
    assert gerente.put(caminho, json=meta).status_code == 403
    assert vendedor.put(caminho, json=meta).status_code == 403
    r = dono.put(caminho, json=meta)
    assert r.status_code == 200, r.text
    assert r.json()["percentual"] == "0.0" and r.json()["batida"] is False
    dono.put(f"/metas/{outro.id}/{_mes(mes)}", json={"quantidade": 1})

    # vendas do mês: 2 motos do vendedor (uma cancelada não conta) e 1 carro da Ana
    for placa, valor in (("AAA1A11", "15000"), ("BBB2B22", "15000.50")):
        moto = novo_veiculo(dono, placa=placa)
        nova_venda(dono, moto["id"], valor=valor, vendedor_id=usuario_vendedor.id)
    cancelada = novo_veiculo(dono, placa="CCC3C33")
    venda = nova_venda(dono, cancelada["id"], vendedor_id=usuario_vendedor.id)
    dono.post(f"/vendas/{venda['id']}/cancelar", json={"motivo": "desistiu"})
    carro = novo_veiculo(dono, tipo="carro", placa="DDD4D44", valor_compra="20000")
    nova_venda(dono, carro["id"], valor="25000", vendedor_id=outro.id)

    r = gerente.get("/metas")
    assert r.status_code == 200, r.text
    dados = r.json()
    assert dados["mes"] == _mes(mes) and dados["dias_passados"] == hoje().day
    assert [m["vendedor"]["nome"] for m in dados["metas"]] == ["Ana", "Vendedor"]  # mais adiantada
    ana, carlos = dados["metas"]
    assert ana["batida"] is True and ana["percentual"] == "100.0"
    assert carlos["realizado"] == {"quantidade": 2, "faturamento": "30000.50"}
    assert carlos["realizado_moto"] == {"quantidade": 2, "faturamento": "30000.50"}
    assert carlos["realizado_carro"] == {"quantidade": 0, "faturamento": "0.00"}
    assert carlos["percentuais"] == {
        "quantidade": "50.0",
        "faturamento": "50.0",  # 30000,50 de 60000 = 50,0008%
        "quantidade_moto": "66.7",
        "quantidade_carro": "0.0",
    }
    assert carlos["percentual"] == "0.0" and carlos["batida"] is False
    assert dados["sem_meta"] == []  # todo vendedor tem meta
    assert [p["nome"] for p in dados["outros_sem_meta"]] == ["Dono", "Gerente"]  # também vendem

    # o vendedor vê só a própria
    minha = vendedor.get("/metas/minha").json()
    assert minha["meta"]["vendedor"]["id"] == usuario_vendedor.id
    assert api_outro.get("/metas/minha").json()["meta"]["vendedor"]["nome"] == "Ana"
    assert vendedor.get("/metas").status_code == 403
    historico = vendedor.get(f"/metas/historico?vendedor_id={outro.id}").json()
    assert historico["vendedor"]["id"] == usuario_vendedor.id  # pediu o da Ana, veio o próprio
    assert gerente.get(f"/metas/historico?vendedor_id={outro.id}").json()["vendedor"]["nome"] == (
        "Ana"
    )
    # o financeiro não acompanha metas; sem meta, a "minha" vem vazia
    assert financeiro.get("/metas").status_code == 403
    assert financeiro.get("/metas/minha").json()["meta"] is None


def test_copiar_do_mes_anterior_historico_e_validacoes(dono, usuario_vendedor):
    mes = hoje().replace(day=1)
    anterior, proximo = somar_meses(mes, -1), somar_meses(mes, 1)
    gerente = criar_usuario(Perfil.gerente, "g2@teste.com", nome="Gerente que vende")
    financeiro = criar_usuario(Perfil.financeiro, "f2@teste.com")
    inativo = criar_usuario(Perfil.vendedor, "inativo@teste.com", ativo=False)

    # mês anterior com meta e uma venda (fora da meta deste mês)
    dono.put(
        f"/metas/{usuario_vendedor.id}/{_mes(anterior)}",
        json={"quantidade": 1, "faturamento_moto": "14000"},
    )
    moto = novo_veiculo(dono)
    nova_venda(dono, moto["id"], vendedor_id=usuario_vendedor.id, data_venda=anterior.isoformat())
    dono.put(f"/metas/{gerente.id}/{_mes(mes)}", json={"quantidade": 9})

    assert dono.get(f"/metas?mes={_mes(mes)}").json()["pode_copiar"] is True
    r = dono.post("/metas/copiar", json={"mes": _mes(mes)})
    assert r.status_code == 200, r.text
    copiadas = {m["vendedor"]["id"]: m for m in r.json()["metas"]}
    assert copiadas[usuario_vendedor.id]["quantidade"] == 1
    assert copiadas[usuario_vendedor.id]["faturamento_moto"] == "14000.00"
    assert copiadas[usuario_vendedor.id]["realizado"]["quantidade"] == 0
    assert copiadas[gerente.id]["quantidade"] == 9  # quem já tinha meta não é sobrescrito
    assert r.json()["pode_copiar"] is False  # já copiadas
    # de novo: não duplica
    assert len(dono.post("/metas/copiar", json={"mes": _mes(mes)}).json()["metas"]) == 2
    r = dono.post("/metas/copiar", json={"mes": _mes(somar_meses(mes, 3))})
    assert r.status_code == 422  # mês anterior sem metas

    # histórico: mês anterior batido (1 venda de 14500 ≥ 14000), deste mês em andamento
    historico = dono.get(f"/metas/historico?vendedor_id={usuario_vendedor.id}").json()
    assert [m["mes"] for m in historico["meses"]] == [_mes(mes), _mes(anterior)]
    assert historico["meses"][1]["batida"] is True
    assert historico["meses"][1]["percentuais"] == {
        "quantidade": "100.0",
        "faturamento_moto": "103.6",
    }

    # validações
    vazio = {"quantidade": 0, "faturamento": "0"}
    assert dono.put(f"/metas/{usuario_vendedor.id}/{_mes(proximo)}", json=vazio).status_code == 422
    assert (
        dono.put(f"/metas/{financeiro.id}/{_mes(mes)}", json={"quantidade": 1}).status_code == 422
    )
    assert dono.put(f"/metas/{inativo.id}/{_mes(mes)}", json={"quantidade": 1}).status_code == 422
    assert (
        dono.put(f"/metas/{usuario_vendedor.id}/2026-13", json={"quantidade": 1}).status_code == 422
    )
    assert (
        dono.put(f"/metas/{usuario_vendedor.id}/{_mes(mes)}", json={"quantidade": -1}).status_code
        == 422
    )

    # mês futuro: dias_passados = 0; excluir
    dono.put(f"/metas/{usuario_vendedor.id}/{_mes(proximo)}", json={"quantidade": 3})
    assert dono.get(f"/metas?mes={_mes(proximo)}").json()["dias_passados"] == 0
    assert dono.delete(f"/metas/{usuario_vendedor.id}/{_mes(proximo)}").status_code == 204
    assert dono.delete(f"/metas/{usuario_vendedor.id}/{_mes(proximo)}").status_code == 404
