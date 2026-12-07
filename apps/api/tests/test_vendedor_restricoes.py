"""Vendedor (07/12/2026, pedido da loja): não vê o quadro, de valores só a vitrine, registra
a venda e não acompanha mais nada depois; o que ele consulta fica no Histórico."""

from datetime import timedelta

from sqlalchemy import select, update

from app.models import AuditLog
from tests.conftest import novo_veiculo


def _consultas(api) -> list[dict]:
    return api.get("/historico?entidade=consulta").json()


def test_quadro_so_para_quem_acompanha_a_linha(dono, gerente, financeiro, vendedor):
    for api in (dono, gerente, financeiro):
        assert api.get("/linha/quadro").status_code == 200
    assert vendedor.get("/linha/quadro").status_code == 403
    v = novo_veiculo(dono)
    assert vendedor.get(f"/veiculos/{v['id']}/linha").status_code == 403  # débitos têm valores
    assert financeiro.get(f"/veiculos/{v['id']}/linha").status_code == 200
    perms = vendedor.get("/auth/eu").json()["permissoes"]
    assert "quadro.ver" not in perms and "vendas.acompanhar" not in perms
    assert "vendas.registrar" in perms  # registrar continua


def test_fichas_abertas_pelo_vendedor_vao_para_o_historico(dono, vendedor, usuario_vendedor, db):
    v = novo_veiculo(dono)
    cliente = dono.post(
        "/clientes", json={"nome": "Maria Cliente", "cpf_cnpj": "52998224725"}
    ).json()
    interessado = vendedor.post(
        "/interessados", json={"nome": "João Interessado", "telefone": "86999990000"}
    )
    assert interessado.status_code == 201, interessado.text

    assert vendedor.get(f"/veiculos/{v['id']}").status_code == 200
    assert vendedor.get(f"/clientes/{cliente['id']}/ficha").status_code == 200
    assert vendedor.get(f"/interessados/{interessado.json()['id']}").status_code == 200

    eventos = _consultas(dono)
    assert [e["acao"] for e in eventos] == ["abriu"] * 3
    assert all(e["usuario_id"] == usuario_vendedor.id for e in eventos)
    resumos = [e["resumo"] for e in eventos]
    assert resumos[0] == "Abriu a ficha do interessado João Interessado"
    assert resumos[1] == "Abriu a ficha do cliente Maria Cliente"
    assert resumos[2].startswith("Abriu a ficha do veículo ")
    assert eventos[2]["entidade_id"] == v["id"]

    # a tela recarrega: a mesma ficha em menos de 10 minutos não repete
    vendedor.get(f"/veiculos/{v['id']}")
    assert len(_consultas(dono)) == 3
    # passados os 10 minutos, registra de novo
    db.execute(
        update(AuditLog)
        .where(AuditLog.entidade == "consulta")
        .values(criado_em=AuditLog.criado_em - timedelta(minutes=11))
    )
    db.commit()
    vendedor.get(f"/veiculos/{v['id']}")
    assert len(_consultas(dono)) == 4

    # o dono (e a gerência) não são rastreados
    dono.get(f"/veiculos/{v['id']}")
    dono.get(f"/clientes/{cliente['id']}/ficha")
    assert len(_consultas(dono)) == 4


def test_mensagens_ao_assistente_vao_para_o_historico_sem_cpf(dono, vendedor, db):
    for _ in range(2):  # pergunta repetida também conta
        r = vendedor.post(
            "/assistente/mensagem", json={"mensagem": "  cliente 529.982.247-25 tem moto?  "}
        )
        assert r.status_code == 200, r.text
    eventos = _consultas(dono)
    assert [e["acao"] for e in eventos] == ["enviou", "enviou"]
    assert eventos[0]["resumo"] == "Escreveu ao assistente: “cliente ••• tem moto?”"
    assert "529" not in str(eventos)

    dono.post("/assistente/mensagem", json={"mensagem": "quantas motos temos?"})
    assert len(_consultas(dono)) == 2
    assert db.scalar(select(AuditLog).where(AuditLog.resumo.contains("quantas motos"))) is None


def test_vendedor_registra_venda_e_nao_acompanha_depois(dono, vendedor):
    v = novo_veiculo(dono)
    r = vendedor.post(
        "/vendas",
        json={
            "veiculo_id": v["id"],
            "cliente_novo": {"nome": "Comprador"},
            "valor": "14500",
            "pagamentos": [{"tipo": "entrada", "valor": "14500", "meio": "pix"}],
        },
    )
    assert r.status_code == 201, r.text
    venda = r.json()  # a confirmação na hora
    assert venda["lucro"] is None and venda["comissao"] is None
    assert vendedor.get(f"/vendas/{venda['id']}").status_code == 404
    assert vendedor.get("/vendas").status_code == 403
    assert vendedor.get("/comissoes").status_code == 403
    assert vendedor.get("/metas/minha").status_code == 403
    assert vendedor.get(f"/veiculos/{v['id']}").json()["venda"] is None
    assert vendedor.get("/fipe/motos/marcas").status_code == 403
    # o registro da venda (criação) está no Histórico com o vendedor como autor
    assert any(
        e["entidade"] == "venda" and e["acao"] == "criou" for e in dono.get("/historico").json()
    )
