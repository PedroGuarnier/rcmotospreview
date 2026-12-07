"""Valor de compra a informar e a escolha de mostrar o preço no site, por veículo."""

from tests.conftest import nova_venda, novo_veiculo


def test_veiculo_sem_valor_de_compra_vai_a_venda_mas_nao_vende(dono, vendedor, anonimo):
    v = novo_veiculo(dono, valor_compra=None, situacao="preparacao")
    assert v["valor_compra"] is None and v["custo_total"] is None
    assert v["falta_valor_compra"] is True and v["lucro_previsto"] is None
    # o vendedor vê o aviso, não o valor
    visto = vendedor.get(f"/veiculos/{v['id']}").json()
    assert visto["falta_valor_compra"] is True and visto["valor_compra"] is None

    # vai à venda e aparece no site (decisão da loja, 07/12/2026), mas não é vendido
    r = dono.patch(f"/veiculos/{v['id']}", json={"situacao": "a_venda"})
    assert r.status_code == 200 and r.json()["situacao"] == "a_venda"
    assert v["id"] in [p["id"] for p in anonimo.get("/publico/veiculos").json()["veiculos"]]
    r = dono.post(
        "/vendas",
        json={
            "veiculo_id": v["id"],
            "cliente_novo": {"nome": "Maria Compradora", "telefone": "(86) 99999-0001"},
            "valor": "14500.00",
            "forma": "a_vista",
        },
    )
    assert r.status_code == 422 and "valor de compra" in r.json()["detail"]
    r = dono.post("/veiculos", json={**_basico(), "valor_compra": None, "situacao": "a_venda"})
    assert r.status_code == 201

    # editar outro campo com o valor ainda em branco funciona (o formulário manda null)
    r = dono.patch(f"/veiculos/{v['id']}", json={"km": 1000, "valor_compra": None})
    assert r.status_code == 200 and r.json()["km"] == 1000

    # informado o valor, vai à venda e vende normalmente, com o lucro certo
    r = dono.patch(f"/veiculos/{v['id']}", json={"valor_compra": "10000.00"})
    assert r.status_code == 200, r.text
    assert r.json()["falta_valor_compra"] is False and r.json()["lucro_previsto"] == "4900.00"
    # o valor informado não se apaga
    r = dono.patch(f"/veiculos/{v['id']}", json={"valor_compra": None})
    assert r.status_code == 422
    venda = nova_venda(dono, v["id"])
    assert venda["lucro"] == "4500.00"


def _basico() -> dict:
    return {"tipo": "moto", "marca": "Honda", "modelo": "Pop 110i", "preco_venda": "11900.00"}


def test_preco_no_site_so_com_a_chave_ligada(dono, anonimo):
    v = novo_veiculo(dono)
    assert v["mostrar_preco"] is False
    assert anonimo.get(f"/publico/veiculos/{v['id']}").json()["preco"] is None
    assert "14900" not in anonimo.get("/publico/veiculos").text

    r = dono.patch(f"/veiculos/{v['id']}", json={"mostrar_preco": True})
    assert r.status_code == 200 and r.json()["mostrar_preco"] is True
    assert anonimo.get(f"/publico/veiculos/{v['id']}").json()["preco"] == "14900.00"
    assert anonimo.get("/publico/veiculos").json()["veiculos"][0]["preco"] == "14900.00"
    assert dono.patch(f"/veiculos/{v['id']}", json={"mostrar_preco": None}).status_code == 422

    # a troca fica no histórico (audit log)
    assert any("mostrar_preco" in str(e) for e in dono.get(f"/veiculos/{v['id']}/historico").json())


def test_vendedor_nao_muda_a_chave(dono, vendedor):
    v = novo_veiculo(dono)
    assert vendedor.patch(f"/veiculos/{v['id']}", json={"mostrar_preco": True}).status_code == 403
