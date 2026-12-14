"""Lista de clientes: a tela de A a Z pede todos; a busca da venda nova fica nos 30 primeiros."""


def test_lista_todos_em_ordem_alfabetica(dono, vendedor):
    for i in range(32):
        r = dono.post("/clientes", json={"nome": f"Cliente {i:02d} (ilustrativo)"})
        assert r.status_code == 201, r.text

    assert len(dono.get("/clientes").json()) == 30
    todos = dono.get("/clientes", params={"todos": "true"}).json()
    assert len(todos) == 32
    nomes = [c["nome"] for c in todos]
    assert nomes == sorted(nomes)

    achados = dono.get("/clientes", params={"busca": "Cliente 1", "todos": "true"}).json()
    assert len(achados) == 10
    # quem vê a lista (vendedor também tem clientes.ver) recebe o mesmo
    assert len(vendedor.get("/clientes", params={"todos": "true"}).json()) == 32
