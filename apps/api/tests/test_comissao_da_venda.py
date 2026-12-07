"""Vendedor e comissão da venda: % definida na venda, troca de vendedor, venda sem comissão,
pagamento com data e o que cada perfil vê."""

from datetime import timedelta

from app.models import Perfil, RegraComissao
from app.tempo import hoje
from tests.conftest import cliente_logado, criar_usuario, nova_venda, novo_veiculo

# lucro das vendas destes testes: 14500 − 11500 = 3000


def test_comissao_definida_na_venda_vale_so_para_ela(dono, usuario_vendedor):
    v = novo_veiculo(dono)
    venda = nova_venda(
        dono,
        v["id"],
        vendedor_id=usuario_vendedor.id,
        comissao={"regra": "percentual_venda", "valor": "2"},
    )
    assert venda["comissao"]["regra"] == "percentual_venda"
    assert venda["comissao"]["valor"] == "290.00"  # 2% de 14500
    # a regra do vendedor continua a mesma: a próxima venda usa 10% do lucro
    outra = nova_venda(
        dono, novo_veiculo(dono, placa="XYZ9A87")["id"], vendedor_id=usuario_vendedor.id
    )
    assert outra["comissao"]["valor"] == "300.00"


def test_venda_sem_comissao_e_previa(dono, usuario_vendedor):
    v = novo_veiculo(dono)
    corpo = {
        "veiculo_id": v["id"],
        "cliente_novo": {"nome": "Maria"},
        "valor": "14500",
        "forma": "a_vista",
        "vendedor_id": usuario_vendedor.id,
    }
    previa = dono.post(
        "/vendas/previa", json={**corpo, "comissao": {"regra": "valor_fixo", "valor": "150"}}
    )
    assert previa.json()["comissao"] == "150.00"
    venda = nova_venda(dono, v["id"], vendedor_id=usuario_vendedor.id, comissao=None)
    assert venda["comissao"] is None


def test_so_dono_e_gerente_definem_a_comissao(dono, financeiro, usuario_vendedor, vendedor):
    v = novo_veiculo(dono)
    corpo = {
        "veiculo_id": v["id"],
        "cliente_novo": {"nome": "Maria"},
        "valor": "14500",
        "forma": "a_vista",
        "comissao": {"regra": "percentual_lucro", "valor": "50"},
    }
    r = vendedor.post("/vendas", json=corpo)
    assert r.status_code == 403
    # sem o campo, o vendedor registra normalmente (vale a regra dele, que ele não vê)
    sem = {k: c for k, c in corpo.items() if k != "comissao"}
    registrada = vendedor.post("/vendas", json=sem)
    assert registrada.status_code == 201 and registrada.json()["comissao"] is None
    assert dono.get(f"/vendas/{registrada.json()['id']}").json()["comissao"]["valor"] == "300.00"

    r = dono.post(
        "/vendas", json={**corpo, "comissao": {"regra": "percentual_lucro", "valor": "101"}}
    )
    assert r.status_code == 422

    venda_id = registrada.json()["id"]
    corpo_troca = {"vendedor_id": usuario_vendedor.id, "comissao": None}
    assert vendedor.put(f"/vendas/{venda_id}/vendedor", json=corpo_troca).status_code == 403
    assert financeiro.put(f"/vendas/{venda_id}/vendedor", json=corpo_troca).status_code == 403


def test_trocar_vendedor_e_ajustar_comissao(dono, gerente, usuario_vendedor):
    outra = criar_usuario(
        Perfil.vendedor,
        "joana@teste.local",
        comissao_regra=RegraComissao.valor_fixo,
        comissao_valor=200,
    )
    v = novo_veiculo(dono)
    venda = nova_venda(dono, v["id"], vendedor_id=usuario_vendedor.id)
    assert venda["comissao"]["valor"] == "300.00"

    r = gerente.put(
        f"/vendas/{venda['id']}/vendedor",
        json={"vendedor_id": outra.id, "comissao": {"regra": "valor_fixo", "valor": "200"}},
    )
    assert r.status_code == 200, r.text
    venda = r.json()
    assert venda["vendedor"]["id"] == outra.id
    assert venda["comissao"]["valor"] == "200.00"
    # a comissão foi para a Joana
    rel = dono.get("/comissoes").json()
    assert [i["vendedor"]["id"] for i in rel["itens"]] == [outra.id]
    assert rel["itens"][0]["veiculo_id"] == v["id"]

    # tirar a comissão: a venda aparece em "vendas sem comissão"
    r = dono.put(
        f"/vendas/{venda['id']}/vendedor", json={"vendedor_id": outra.id, "comissao": None}
    )
    assert r.json()["comissao"] is None
    rel = dono.get("/comissoes").json()
    assert rel["itens"] == []
    assert [s["venda_id"] for s in rel["vendas_sem_comissao"]] == [venda["id"]]
    assert rel["vendas_sem_comissao"][0]["lucro"] == "3000.00"

    # lançar de novo pela tela de Comissões
    r = dono.put(
        f"/vendas/{venda['id']}/vendedor",
        json={"vendedor_id": outra.id, "comissao": {"regra": "percentual_lucro", "valor": "5"}},
    )
    assert r.json()["comissao"]["valor"] == "150.00"
    assert dono.get("/comissoes").json()["vendas_sem_comissao"] == []

    # o histórico registra a troca
    eventos = dono.get("/historico?entidade=venda").json()
    assert any("vendedor_id" in (e.get("alteracoes") or {}) for e in eventos)


def test_comissao_paga_nao_muda_e_vendedor_desativado_nao_entra(dono, usuario_vendedor):
    v = novo_veiculo(dono)
    venda = nova_venda(dono, v["id"], vendedor_id=usuario_vendedor.id)
    inativo = criar_usuario(Perfil.vendedor, "inativo@teste.local", ativo=False)
    r = dono.put(
        f"/vendas/{venda['id']}/vendedor", json={"vendedor_id": inativo.id, "comissao": None}
    )
    assert r.status_code == 422

    assert dono.post(f"/comissoes/{venda['comissao']['id']}/pagar").status_code == 200
    r = dono.put(
        f"/vendas/{venda['id']}/vendedor",
        json={
            "vendedor_id": usuario_vendedor.id,
            "comissao": {"regra": "valor_fixo", "valor": "1"},
        },
    )
    assert r.status_code == 409
    assert "já foi paga" in r.json()["detail"]


def test_pagar_comissao_com_data(dono, financeiro, usuario_vendedor):
    v = novo_veiculo(dono)
    ontem = hoje() - timedelta(days=3)
    venda = nova_venda(dono, v["id"], vendedor_id=usuario_vendedor.id, data_venda=ontem.isoformat())
    cid = venda["comissao"]["id"]
    amanha = (hoje() + timedelta(days=1)).isoformat()
    assert financeiro.post(f"/comissoes/{cid}/pagar", json={"data": amanha}).status_code == 422
    antes = (ontem - timedelta(days=1)).isoformat()
    assert financeiro.post(f"/comissoes/{cid}/pagar", json={"data": antes}).status_code == 422
    r = financeiro.post(f"/comissoes/{cid}/pagar", json={"data": ontem.isoformat()})
    assert r.status_code == 200
    assert r.json()["paga_em"][:10] == ontem.isoformat()


def test_veiculo_mostra_vendedor_e_comissao_conforme_o_perfil(dono, usuario_vendedor, vendedor):
    v = novo_veiculo(dono)
    nova_venda(dono, v["id"], vendedor_id=usuario_vendedor.id)
    detalhe = dono.get(f"/veiculos/{v['id']}").json()["venda"]
    assert detalhe["comissao_visivel"] is True
    assert detalhe["comissao"]["valor"] == "300.00"
    # o próprio vendedor não acompanha a venda nem a comissão (07/12/2026)
    assert vendedor.get(f"/veiculos/{v['id']}").json().get("venda") is None

    # outro vendedor não vê a venda (nem a comissão)
    outro = cliente_logado(criar_usuario(Perfil.vendedor, "outro@teste.local"))
    assert outro.get(f"/veiculos/{v['id']}").json().get("venda") is None


def test_regra_do_vendedor_so_para_quem_define(dono, vendedor, usuario_vendedor):
    lista = {u["id"]: u for u in dono.get("/usuarios/vendedores").json()}
    assert lista[usuario_vendedor.id]["comissao_regra"] == "percentual_lucro"
    assert lista[usuario_vendedor.id]["comissao_valor"] == "10.00"
    lista = {u["id"]: u for u in vendedor.get("/usuarios/vendedores").json()}
    assert set(lista[usuario_vendedor.id]) == {"id", "nome"}
