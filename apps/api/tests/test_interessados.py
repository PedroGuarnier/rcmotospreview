"""Interessados: a combinação com o estoque, os avisos, a compra e quem vê o quê (pela API)."""

from datetime import UTC, date, datetime, timedelta
from decimal import Decimal

import pytest
from sqlalchemy import func, select

from app import interessados
from app.models import (
    AnotacaoInteressado,
    AuditLog,
    AvisoInteressado,
    Interessado,
    Perfil,
    Situacao,
    SituacaoInteressado,
    TipoVeiculo,
    Veiculo,
)
from app.tempo import hoje
from tests.conftest import cliente_logado, criar_usuario, nova_venda, novo_veiculo

# ---------- a regra (função pura)


def _i(**campos) -> Interessado:
    base = dict(nome="Fulano", telefone="86999990000", situacao=SituacaoInteressado.novo)
    base.update(campos)
    i = Interessado(**base)
    i.marcas = campos.get("marcas", [])
    i.modelos = campos.get("modelos", [])
    return i


def _v(**campos) -> Veiculo:
    base = dict(
        id=1,
        tipo=TipoVeiculo.moto,
        marca="Honda",
        modelo="CG 160 Fan",
        ano_modelo=2022,
        preco_venda=Decimal("14900"),
        situacao=Situacao.a_venda,
    )
    base.update(campos)
    return Veiculo(**base)


@pytest.mark.parametrize(
    ("interesse", "veiculo"),
    [
        (dict(marcas=["Honda"], modelos=["CG 160"]), {}),
        (dict(modelos=["cg160"]), {}),  # escrito junto
        (dict(modelos=["Honda CG"]), {}),  # marca dentro do modelo
        (dict(modelos=["Fan"], tipo=TipoVeiculo.moto), {}),
        (dict(marcas=["honda"], preco_max=Decimal("15000")), {}),
        (dict(marcas=["VW"]), dict(tipo=TipoVeiculo.carro, marca="Volkswagen", modelo="Gol 1.6")),
        (dict(marcas=["Honda"], ano_min=2020, ano_max=2022), {}),
        (dict(preco_min=Decimal("14000"), preco_max=Decimal("14900")), {}),  # nas bordas
        (dict(marcas=["Yamaha", "Honda"]), {}),  # qualquer uma das marcas
        (dict(modelos=["Biz", "CG"]), {}),  # qualquer um dos modelos
        (dict(marcas=["Citroën"]), dict(tipo=TipoVeiculo.carro, marca="Citroen", modelo="C3")),
    ],
)
def test_combina(interesse, veiculo):
    assert interessados.combina(_i(**interesse), _v(**veiculo), set())


@pytest.mark.parametrize(
    ("interesse", "veiculo"),
    [
        (dict(marcas=["Yamaha"]), {}),
        (dict(modelos=["CG 125"]), {}),  # número diferente
        (dict(modelos=["Biz"]), {}),
        (dict(tipo=TipoVeiculo.carro, marcas=["Honda"]), {}),  # Honda carro ≠ Honda moto
        (dict(marcas=["Honda"], preco_max=Decimal("14899.99")), {}),
        (dict(marcas=["Honda"], preco_min=Decimal("15000")), {}),
        (dict(marcas=["Honda"], ano_min=2023), {}),
        (dict(marcas=["Honda"], ano_max=2021), {}),
        (dict(marcas=["Honda"], ano_min=2020), dict(ano_modelo=None)),  # sem ano: não arrisca
        (dict(tipo=TipoVeiculo.moto), {}),  # só o tipo: combinaria com tudo
        ({}, {}),
        (dict(marcas=["Honda"]), dict(situacao=Situacao.preparacao)),  # não está à venda
        (dict(marcas=["Honda"], situacao=SituacaoInteressado.comprou), {}),
        (dict(marcas=["Honda"], situacao=SituacaoInteressado.desistiu), {}),
    ],
)
def test_nao_combina(interesse, veiculo):
    assert not interessados.combina(_i(**interesse), _v(**veiculo), set())


def test_veiculo_marcado_combina_sempre_que_volta_a_venda():
    i = _i(tipo=TipoVeiculo.carro)  # sem critério, e de outro tipo
    assert interessados.combina(i, _v(id=7), {7})
    assert not interessados.combina(i, _v(id=8), {7})


def test_resumo_e_mensagem_pronta():
    i = _i(
        nome="João da Silva",
        tipo=TipoVeiculo.moto,
        marcas=["Honda"],
        modelos=["Biz"],
        ano_min=2020,
        preco_max=Decimal("13000"),
    )
    assert interessados.resumo_interesse(i) == "moto Honda Biz, de 2020 em diante, até R$ 13.000"
    v = _v(id=12, modelo="Biz 125", ano_modelo=2021, cor="Branca", km=22000)
    v.preco_venda = Decimal("12900")
    texto = interessados.mensagem_pronta(i, v)
    assert texto.startswith("Olá, João! Aqui é da RC Motos.")
    assert "Chegou na loja a Honda Biz 125 2021, branca, 22.000 km, por R$ 12.900." in texto
    assert "estava procurando moto Honda Biz" in texto
    assert interessados.slug_veiculo(v) == "12-honda-biz-125-2021"
    link = interessados.link_whatsapp("86999990000", "Olá!")
    assert link == "https://wa.me/5586999990000?text=Ol%C3%A1%21"


# ---------- pela API


@pytest.fixture
def vendedor2():
    return cliente_logado(
        criar_usuario(Perfil.vendedor, email="vendedor2@teste.com", nome="Ana Vendedora")
    )


def _criar(api, **campos):
    corpo = {"nome": "João Interessado", "telefone": "(86) 99911-0001", **campos}
    r = api.post("/interessados", json=corpo)
    assert r.status_code == 201, r.text
    return r.json()


def _avisos(db):
    db.expire_all()
    return db.scalars(select(AvisoInteressado).order_by(AvisoInteressado.id)).all()


BIZ = dict(marca="Honda", modelo="Biz 125", ano_modelo=2021, preco_venda="12900.00", placa=None)


def test_veiculo_a_venda_que_combina_gera_aviso_para_o_responsavel(
    dono, vendedor, usuario_vendedor, db
):
    i = _criar(
        dono,
        tipo="moto",
        marcas=["Honda"],
        modelos=["Biz"],
        preco_max="13000",
        responsavel_id=usuario_vendedor.id,
    )
    outro = _criar(dono, nome="Sem critério", telefone="86999110009", tipo="moto")

    # chega uma CG (não combina) e uma Biz cara (não combina)
    novo_veiculo(dono, placa=None)
    novo_veiculo(dono, **{**BIZ, "preco_venda": "15900.00"})
    assert _avisos(db) == []

    # chega a Biz no preço: aviso pendente, com mensagem e link do WhatsApp
    biz = novo_veiculo(dono, **BIZ)
    [aviso] = _avisos(db)
    assert (aviso.interessado_id, aviso.veiculo_id, aviso.status) == (
        i["id"],
        biz["id"],
        "pendente",
    )
    assert "Aqui é Vendedor, da RC Motos." in aviso.mensagem

    r = vendedor.get("/interessados/retornos")
    assert r.status_code == 200
    [saida] = r.json()["avisos"]
    assert saida["veiculo"]["id"] == biz["id"]
    assert saida["link_whatsapp"].startswith("https://wa.me/5586999110001?text=Ol%C3%A1")

    # o interessado sem critério não recebeu nada
    assert all(a.interessado_id != outro["id"] for a in _avisos(db))


def test_aviso_sai_por_qualquer_caminho_e_uma_vez_so(dono, db):
    _criar(dono, modelos=["Biz"])
    biz = novo_veiculo(dono, **{**BIZ, "situacao": "preparacao"})
    assert _avisos(db) == []

    # tela (PATCH) põe à venda
    r = dono.patch(f"/veiculos/{biz['id']}", json={"situacao": "a_venda"})
    assert r.status_code == 200, r.text
    assert len(_avisos(db)) == 1

    # vai e volta: não repete
    dono.patch(f"/veiculos/{biz['id']}", json={"situacao": "preparacao"})
    dono.patch(f"/veiculos/{biz['id']}", json={"situacao": "a_venda"})
    assert len(_avisos(db)) == 1

    # mudar outro campo de veículo já à venda não avisa de novo
    dono.patch(f"/veiculos/{biz['id']}", json={"cor": "Preta"})
    assert len(_avisos(db)) == 1


def test_venda_cancelada_volta_a_venda_e_avisa(dono, db):
    biz = novo_veiculo(dono, **BIZ)
    venda = nova_venda(dono, biz["id"])
    i = _criar(dono, nome="Chegou tarde", telefone="86999110005", modelos=["Biz 125"])
    assert _avisos(db) == []
    r = dono.post(f"/vendas/{venda['id']}/cancelar", json={"motivo": "Desistiu"})
    assert r.status_code == 200, r.text
    [aviso] = _avisos(db)
    assert aviso.interessado_id == i["id"]


def test_quem_compra_vira_comprou_e_liga_ao_cliente(dono, db):
    i = _criar(dono, modelos=["CG"], telefone="(86) 99999-0001")
    v = novo_veiculo(dono)
    venda = nova_venda(dono, v["id"])  # comprador com o mesmo WhatsApp
    db.expire_all()
    salvo = db.get(Interessado, i["id"])
    assert salvo.situacao == SituacaoInteressado.comprou
    assert salvo.cliente_id == venda["cliente"]["id"]
    assert salvo.proximo_contato is None
    assert f"venda nº {venda['id']}" in salvo.anotacoes[0].texto
    ficha = dono.get(f"/clientes/{venda['cliente']['id']}/ficha").json()
    assert [x["id"] for x in ficha["interessados"]] == [i["id"]]
    assert ficha["compras"][0]["venda_id"] == venda["id"]


def test_detalhe_mostra_o_que_combina_agora_e_os_interessados_do_veiculo(dono, db):
    biz = novo_veiculo(dono, **BIZ)
    i = _criar(dono, modelos=["Biz"], preco_max="13000")
    d = dono.get(f"/interessados/{i['id']}").json()
    assert [v["id"] for v in d["combinam_agora"]] == [biz["id"]]
    assert d["sem_criterio"] is False
    [quem] = dono.get(f"/veiculos/{biz['id']}/interessados").json()
    assert (quem["id"], quem["motivo"]) == (i["id"], "combina")

    # interesse sem critério: avisa na tela
    vazio = _criar(dono, nome="Vazio", telefone="86999110008")
    assert dono.get(f"/interessados/{vazio['id']}").json()["sem_criterio"] is True


def test_anotacao_retorno_e_situacao(dono, db):
    i = _criar(dono, modelos=["Biz"], proximo_contato=str(hoje() - timedelta(days=2)))
    lista = dono.get("/interessados?retorno=true").json()
    assert [x["id"] for x in lista["interessados"]] == [i["id"]]
    assert lista["interessados"][0]["dias_atraso"] == 2

    amanha = str(hoje() + timedelta(days=1))
    r = dono.post(
        f"/interessados/{i['id']}/anotacoes",
        json={"texto": "Liguei, pediu fotos.", "proximo_contato": amanha},
    )
    assert r.status_code == 201, r.text
    d = r.json()
    assert d["situacao"] == "em_contato"  # o primeiro contato tira do "novo"
    assert d["proximo_contato"] == amanha
    assert d["anotacoes"][0]["texto"] == "Liguei, pediu fotos."
    assert d["anotacoes"][0]["autor_nome"] == "Dono"
    assert d["ultimo_contato_em"] is not None
    assert dono.get("/interessados?retorno=true").json()["interessados"] == []

    r = dono.patch(f"/interessados/{i['id']}", json={"situacao": "desistiu"})
    assert r.json()["proximo_contato"] is None  # encerrado: sem retorno
    assert r.json()["anotacoes"][0]["texto"] == "Situação: em contato → desistiu."
    assert dono.get("/interessados").json()["total"] == 0  # padrão: só os ativos
    assert dono.get("/interessados?situacao=todos").json()["total"] == 1


def test_validacoes(dono):
    r = dono.post("/interessados", json={"nome": "X", "telefone": "123"})
    assert r.status_code == 422
    r = dono.post(
        "/interessados",
        json={"nome": "X", "telefone": "86999990000", "ano_min": 2022, "ano_max": 2020},
    )
    assert r.status_code == 422
    r = dono.post(
        "/interessados",
        json={"nome": "X", "telefone": "86999990000", "preco_min": "20000", "preco_max": "10000"},
    )
    assert r.status_code == 422
    r = dono.post(
        "/interessados", json={"nome": "X", "telefone": "86999990000", "veiculo_ids": [999]}
    )
    assert r.status_code == 404
    i = _criar(dono, marcas=["Honda", "honda ", "Yamaha"])
    assert i["marcas"] == ["Honda", "Yamaha"]


@pytest.mark.parametrize(
    ("texto", "esperado"),
    [
        # faixa de anos: a faixa toda (antes ficava só o último ano como mínimo)
        ("Fan 160 de 2018 a 2021", {"ano_min": 2018, "ano_max": 2021}),
        ("CG 160 2019 ou 2020", {"ano_min": 2019, "ano_max": 2020}),
        ("Biz 125 2021 até 13 mil", {"ano_min": 2021, "preco_max": Decimal("13000")}),
        # palavra fora do catálogo não vira marca (nunca combinaria com nada)
        ("qualquer coisa até R$ 15.000,00", {"marcas": None, "preco_max": Decimal("15000")}),
        # entrada não é teto de preço
        ("carro com entrada de 5 mil", {"tipo": TipoVeiculo.carro, "preco_max": None}),
        ("Onix 2019, entrada de 5 mil, até 60 mil", {"preco_max": Decimal("60000")}),
    ],
)
def test_o_que_procura_vira_criterio(texto, esperado):
    campos = interessados.interpretar_procura(texto, dia=date(2026, 12, 1))
    for chave, valor in esperado.items():
        assert campos.get(chave) == valor, (texto, campos)


def test_texto_estranho_e_data_absurda(dono):
    """NUL no nome, na anotação ou na busca era erro 500; 01/01/1900 no retorno virava "atrasado
    46 mil dias" no topo da lista de todo mundo."""
    i = _criar(dono, nome="Jo\x00ão", observacao="quer\x00 Biz")
    assert i["nome"] == "João" and i["observacao"] == "quer Biz"
    r = dono.post(f"/interessados/{i['id']}/anotacoes", json={"texto": "ligou\x00"})
    assert r.status_code == 201 and r.json()["anotacoes"][0]["texto"] == "ligou"
    assert dono.get("/interessados", params={"busca": "Jo\x00"}).status_code == 200
    for corpo in ({"proximo_contato": "1900-01-01"}, {"proximo_contato": "2999-01-01"}):
        assert dono.patch(f"/interessados/{i['id']}", json=corpo).status_code == 422
        r = dono.post("/interessados", json={"nome": "X", "telefone": "86999990000", **corpo})
        assert r.status_code == 422
    r = dono.post(
        f"/interessados/{i['id']}/anotacoes",
        json={"texto": "ok", "proximo_contato": "1900-01-01"},
    )
    assert r.status_code == 422


# ---------- permissões (pela API)


def test_vendedor_ve_os_proprios_e_os_sem_responsavel(dono, vendedor, vendedor2, usuario_vendedor):
    meu = _criar(dono, nome="Meu", responsavel_id=usuario_vendedor.id)
    livre = _criar(dono, nome="Livre", telefone="86999110002", responsavel_id=None)
    do_outro = _criar(vendedor2, nome="Da Ana", telefone="86999110003")
    assert do_outro["responsavel"]["nome"] == "Ana Vendedora"  # sem dizer: quem cadastrou

    ids = {x["id"] for x in vendedor.get("/interessados").json()["interessados"]}
    assert ids == {meu["id"], livre["id"]}
    assert vendedor.get(f"/interessados/{do_outro['id']}").status_code == 404
    assert vendedor.patch(f"/interessados/{do_outro['id']}", json={"nome": "X"}).status_code == 404
    r = vendedor.post(f"/interessados/{do_outro['id']}/anotacoes", json={"texto": "oi"})
    assert r.status_code == 404
    # dono e gerente veem todos
    assert dono.get("/interessados").json()["total"] == 3


def test_vendedor_so_assume_para_si(dono, vendedor, vendedor2, usuario_vendedor):
    livre = _criar(dono, nome="Livre", responsavel_id=None)
    outro_vendedor = criar_usuario(Perfil.vendedor, email="v3@teste.com")
    r = vendedor.post(
        "/interessados",
        json={"nome": "X", "telefone": "86999990000", "responsavel_id": outro_vendedor.id},
    )
    assert r.status_code == 403
    r = vendedor.patch(f"/interessados/{livre['id']}", json={"responsavel_id": outro_vendedor.id})
    assert r.status_code == 403
    r = vendedor.patch(f"/interessados/{livre['id']}", json={"responsavel_id": usuario_vendedor.id})
    assert r.status_code == 200 and r.json()["responsavel"]["id"] == usuario_vendedor.id
    # agora é dele: a outra vendedora deixa de ver
    assert vendedor2.get(f"/interessados/{livre['id']}").status_code == 404
    # o dono atribui a qualquer um que atenda; financeiro não atende interessados
    financeiro = criar_usuario(Perfil.financeiro)
    r = dono.patch(f"/interessados/{livre['id']}", json={"responsavel_id": financeiro.id})
    assert r.status_code == 422
    r = dono.patch(f"/interessados/{livre['id']}", json={"responsavel_id": outro_vendedor.id})
    assert r.status_code == 200
    assert vendedor.get(f"/interessados/{livre['id']}").status_code == 404


def test_perfis_sem_acesso(dono, financeiro, vendedor, gerente, anonimo):
    i = _criar(dono)
    assert anonimo.get("/interessados").status_code == 401
    assert anonimo.get("/interessados/retornos").status_code == 401
    assert financeiro.get("/interessados").status_code == 403
    assert financeiro.get(f"/interessados/{i['id']}").status_code == 403
    assert financeiro.get("/interessados/retornos").status_code == 403
    # excluir: só quem gere (dono e gerente)
    livre = _criar(dono, nome="Livre", telefone="86999110002", responsavel_id=None)
    assert vendedor.delete(f"/interessados/{livre['id']}").status_code == 403
    assert gerente.delete(f"/interessados/{livre['id']}").status_code == 204
    me = dono.get("/auth/eu").json()["permissoes"]
    assert {"interessados.ver", "interessados.gerir"} <= set(me)
    assert "interessados.ver" in vendedor.get("/auth/eu").json()["permissoes"]
    assert "interessados.gerir" not in vendedor.get("/auth/eu").json()["permissoes"]


def test_avisos_e_retornos_respeitam_quem_ve(dono, vendedor, vendedor2, usuario_vendedor, db):
    _criar(dono, modelos=["Biz"], responsavel_id=usuario_vendedor.id, proximo_contato=str(hoje()))
    novo_veiculo(dono, **BIZ)
    [aviso] = _avisos(db)
    r2 = vendedor2.get("/interessados/retornos").json()
    assert r2["avisos"] == [] and r2["retornos"] == []
    assert (
        vendedor2.post(f"/interessados/avisos/{aviso.id}", json={"status": "enviado"}).status_code
        == 404
    )
    r = vendedor.get("/interessados/retornos").json()
    assert len(r["avisos"]) == 1 and len(r["retornos"]) == 1

    r = vendedor.post(f"/interessados/avisos/{aviso.id}", json={"status": "enviado"})
    assert r.status_code == 200 and r.json()["status"] == "enviado"
    assert vendedor.get("/interessados/retornos").json()["avisos"] == []
    assert (
        vendedor.post(f"/interessados/avisos/{aviso.id}", json={"status": "descartado"}).status_code
        == 409
    )
    db.expire_all()
    textos = db.scalars(select(AnotacaoInteressado.texto)).all()
    assert any(t.startswith("Avisado pelo WhatsApp: chegou Honda Biz 125") for t in textos)


def test_historico_guarda_so_o_final_do_telefone(dono, db):
    i = _criar(dono, telefone="(86) 99911-4321")
    dono.patch(f"/interessados/{i['id']}", json={"telefone": "86999995678"})
    linhas = db.scalars(select(AuditLog).where(AuditLog.entidade == "interessado")).all()
    criou = next(linha for linha in linhas if linha.acao == "criou")
    alterou = next(linha for linha in linhas if linha.acao == "alterou")
    assert criou.alteracoes["telefone"] == "•••4321"
    assert alterou.alteracoes["telefone"] == {"de": "•••4321", "para": "•••5678"}
    assert "999114321" not in str([linha.alteracoes for linha in linhas])


def test_retencao_apaga_so_quem_nao_comprou_e_esta_parado(dono, db):
    parado = _criar(dono, nome="Parado")
    recente = _criar(dono, nome="Recente", telefone="86999110002")
    comprou = _criar(dono, nome="Comprou", telefone="86999110003")
    antigo = datetime.now(UTC) - timedelta(days=400)
    db.execute(
        Interessado.__table__.update()
        .where(Interessado.id.in_([parado["id"], comprou["id"]]))
        .values(atualizado_em=antigo, ultimo_contato_em=None)
    )
    db.execute(
        Interessado.__table__.update()
        .where(Interessado.id == comprou["id"])
        .values(situacao="comprou")
    )
    db.commit()
    assert interessados.apagar_antigos(db, hoje(), meses=12) == 1
    restantes = set(db.scalars(select(Interessado.id)))
    assert restantes == {recente["id"], comprou["id"]}
    excluiu = db.scalar(
        select(func.count(AuditLog.id)).where(
            AuditLog.entidade == "interessado", AuditLog.acao == "excluiu"
        )
    )
    assert excluiu == 1
