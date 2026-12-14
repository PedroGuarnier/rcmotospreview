"""Cruzamento do BNDV com o Asaas (app/cruzamento.py): o mesmo cliente dos dois lados e a
compra do BNDV ligada ao carnê do Asaas. Dados inventados (ilustrativos)."""

from datetime import date, datetime, timedelta
from decimal import Decimal

from sqlalchemy import select

from app import cobranca as C
from app import cruzamento
from app.models import (
    Cliente,
    Cobranca,
    CompraAnterior,
    FormaPagamento,
    Perfil,
    Situacao,
    StatusCobranca,
    TipoVeiculo,
    Veiculo,
    Venda,
)
from app.tempo import hoje
from tests.conftest import criar_usuario
from tests.test_bndv import CAB_CLIENTES, CAB_VEICULOS, _cliente, _xlsx
from tests.test_historico_asaas import asaas_falso, carne_recente, importadas, ti  # noqa: F401

ZERO = Decimal("0")
FULANO, BELTRANA = "Fulano Ilustrativo", "Beltrana Ilustrativa"


def _planilhas(clientes, vendidos):
    return [
        ("arquivos", ("c.xlsx", _xlsx({"Clientes": [CAB_CLIENTES, *clientes]}), "application/x")),
        ("arquivos", ("v.xlsx", _xlsx({"Veículos": [CAB_VEICULOS, *vendidos]}), "application/x")),
    ]


def _vendido(n, placa, veiculo, dia: date, comprador):
    d = datetime(dia.year, dia.month, dia.day)
    return [n, d - timedelta(days=20), placa, veiculo, "Vendido", d, comprador, "x"]


def test_carne_do_asaas_ganha_a_compra_do_bndv(ti, asaas_falso, db):  # noqa: F811
    cid1, _, _ = carne_recente(asaas_falso, "Fulano Ilustrativo", "Mensalidade")
    cid2, _, _ = carne_recente(asaas_falso, "Beltrana Ilustrativa", "Moto CG placa QRS1A23")
    cpf1 = asaas_falso.clientes[cid1]["cpfCnpj"]
    cpf2 = asaas_falso.clientes[cid2]["cpfCnpj"]
    ti.post("/asaas-historico/sincronizar")
    r = ti.post("/asaas-historico/importacao", json={})
    assert r.status_code == 200, r.text
    assert r.json()["ligadas_bndv"] == 0  # ainda não há BNDV

    v1, v2 = importadas(db)
    assert v1.veiculo.marca == "Não informada" and v1.veiculo.placa is None
    dia1 = v1.data_venda - timedelta(days=10)  # carnê criado 10 dias depois da venda
    r = ti.post(
        "/bndv/importar",
        files=_planilhas(
            [_cliente("FULANO ILUSTRATIVO", cpf1), _cliente("Beltrana Ilustrativa", cpf2)],
            [
                _vendido(1, "ABC1D23", "Yamaha FACTOR 150 ED FACTOR 150 ED", dia1, FULANO),
                # compra antiga do mesmo cliente: fora da janela, não liga
                _vendido(2, "DEF2G34", "Honda POP 110I", dia1 - timedelta(days=400), FULANO),
                # pela placa (a descrição do Asaas trazia a placa), mesmo fora da janela
                _vendido(3, "QRS1A23", "Honda CG 160 FAN", dia1 - timedelta(days=200), BELTRANA),
            ],
        ),
    )  # fmt: skip
    assert r.status_code == 200, r.text
    resumo = r.json()
    assert resumo["clientes_novos"] == 0  # os mesmos clientes, pelo CPF
    assert resumo["compras_ligadas_asaas"] == 2

    db.expire_all()
    assert len(db.scalars(select(Cliente)).all()) == 2
    v1, v2 = importadas(db)
    assert (v1.veiculo.placa, v1.veiculo.marca, v1.veiculo.modelo) == (
        "ABC1D23",
        "Yamaha",
        "FACTOR 150 ED",
    )
    assert "Compra no BNDV" in v1.veiculo.observacoes
    assert v2.veiculo.placa == "QRS1A23"
    ligadas = {c.placa: c.venda_id for c in db.scalars(select(CompraAnterior))}
    assert ligadas == {"ABC1D23": v1.id, "DEF2G34": None, "QRS1A23": v2.id}
    assert v1.valor == Decimal("2000.00")  # nada de valor muda

    # a ficha mostra o carnê para quem vê a venda importada; para os outros, não
    ficha = ti.get(f"/clientes/{v1.cliente_id}/ficha").json()
    assert {a["placa"]: a["venda_id"] for a in ficha["compras_anteriores"]} == {
        "ABC1D23": v1.id,
        "DEF2G34": None,
    }
    from tests.conftest import cliente_logado

    gerente = cliente_logado(criar_usuario(Perfil.gerente))
    r = gerente.get(f"/clientes/{v1.cliente_id}/ficha")
    assert r.status_code == 200, r.text
    assert all(a["venda_id"] is None for a in r.json()["compras_anteriores"])

    # importar de novo não liga duas vezes
    assert cruzamento.cruzar(db) == 0

    # na lista de Vendas: as compras do BNDV, cada uma com o seu carnê (uma vez só)
    r = ti.get("/vendas/anteriores")
    assert r.status_code == 200, r.text
    itens = {i["placa"]: i for i in r.json()}
    assert set(itens) == {"ABC1D23", "DEF2G34", "QRS1A23"}
    assert all(i["origem"] == "bndv" for i in itens.values())
    assert itens["ABC1D23"]["venda_id"] == v1.id and itens["ABC1D23"]["carne"]["parcelas"] == 4
    assert itens["DEF2G34"]["venda_id"] is None and itens["DEF2G34"]["carne"] is None
    # o mês da compra do BNDV traz o carnê junto (a data é a do BNDV)
    r = ti.get(f"/vendas/anteriores?mes={dia1:%Y-%m}")
    assert [(i["placa"], i["venda_id"]) for i in r.json()] == [("ABC1D23", v1.id)]
    # quem não vê as importadas vê o histórico do BNDV, sem o carnê
    r = gerente.get("/vendas/anteriores")
    assert r.status_code == 200, r.text
    assert len(r.json()) == 3 and all(i["venda_id"] is None for i in r.json())
    vendedor = cliente_logado(criar_usuario(Perfil.vendedor))
    assert vendedor.get("/vendas/anteriores").status_code == 403
    # a lista do sistema continua sem as de antes do sistema
    assert ti.get("/vendas").json() == []


def test_cliente_sem_documento_e_achado_pelo_nome(ti, asaas_falso, db):  # noqa: F811
    db.add(Cliente(nome="Fulano Ilustrativo", telefone="86911112222"))
    db.commit()
    cid, _, _ = carne_recente(asaas_falso, "fulano ilustrativo", "Mensalidade")
    ti.post("/asaas-historico/sincronizar")
    ti.post("/asaas-historico/importacao", json={})
    db.expire_all()
    clientes = db.scalars(select(Cliente)).all()
    assert len(clientes) == 1
    assert clientes[0].cpf_cnpj == asaas_falso.clientes[cid]["cpfCnpj"]  # ganha o documento
    assert clientes[0].telefone == "86911112222"  # não sobrescreve
    assert clientes[0].asaas_id == cid

    # sem compra do BNDV, o carnê aparece sozinho na lista de Vendas (data aproximada)
    (venda,) = importadas(db)
    itens = ti.get("/vendas/anteriores").json()
    assert [(i["origem"], i["venda_id"], i["data_aproximada"]) for i in itens] == [
        ("asaas", venda.id, True)
    ]


def test_bndv_com_documento_acha_o_cliente_sem_documento(dono, db):
    from tests.asaas_falso import gerar_cpf

    db.add(Cliente(nome="Beltrana Ilustrativa"))
    db.commit()
    cpf = gerar_cpf(4242)
    r = dono.post("/bndv/importar", files=_planilhas([_cliente("Beltrana Ilustrativa", cpf)], []))
    assert r.status_code == 200, r.text
    assert r.json()["clientes_novos"] == 0 and r.json()["clientes_completados"] == 1
    assert r.json()["compras_ligadas_asaas"] == 0  # o dono não vê as importadas (não liberadas)
    db.expire_all()
    assert [c.cpf_cnpj for c in db.scalars(select(Cliente))] == [cpf]


# ---------- regras da ligação (direto no banco)


def _importada(db, cliente, dia, uid, *, parcelamento="inst-1", placa=None):
    veiculo = Veiculo(
        tipo=TipoVeiculo.moto,
        marca="Não informada",
        modelo="Mensalidade",
        placa=placa,
        situacao=Situacao.vendido,
        importado=True,
    )
    venda = Venda(
        veiculo=veiculo,
        cliente=cliente,
        vendedor_id=uid,
        data_venda=dia,
        valor=Decimal("1000"),
        forma=FormaPagamento.parcelado_loja,
        valor_compra=ZERO,
        total_custos=ZERO,
        lucro=ZERO,
        importada=True,
    )
    cobranca = Cobranca(
        venda=venda,
        referencia=C.nova_referencia(),
        status=StatusCobranca.criada,
        asaas_parcelamento_id=parcelamento,
    )
    db.add_all([veiculo, venda, cobranca])
    db.flush()
    return venda


def _compra(db, cliente, dia, placa=None):
    c = CompraAnterior(
        cliente_id=cliente.id,
        comprador=cliente.nome,
        placa=placa,
        veiculo="Honda BIZ 125",
        data_venda=dia,
    )
    db.add(c)
    db.flush()
    return c


def test_na_duvida_nao_liga(db):
    uid = criar_usuario(Perfil.dono).id
    ana = Cliente(nome="Ana Ilustrativa")
    db.add(ana)
    db.flush()
    dia = hoje() - timedelta(days=100)
    venda = _importada(db, ana, dia, uid)
    antes = _compra(db, ana, dia - timedelta(days=5))
    depois = _compra(db, ana, dia + timedelta(days=5))
    assert cruzamento.cruzar(db) == 0  # duas compras à mesma distância
    assert antes.venda_id is None and depois.venda_id is None

    # outro cliente com compra na data não conta
    beto = Cliente(nome="Beto Ilustrativo")
    db.add(beto)
    db.flush()
    _compra(db, beto, dia)
    assert cruzamento.cruzar(db) == 0

    # cobranças avulsas só ligam pela placa
    avulsas = _importada(db, beto, dia, uid, parcelamento=None)
    assert cruzamento.cruzar(db) == 0
    avulsas.veiculo.placa = "XYZ9K87"
    certa = _compra(db, beto, dia - timedelta(days=300), placa="XYZ9K87")
    assert cruzamento.cruzar(db) == 1
    assert certa.venda_id == avulsas.id
    assert venda.veiculo.marca == "Não informada"


def test_duas_compras_dois_carnes_cada_um_com_a_sua(db):
    uid = criar_usuario(Perfil.dono).id
    ana = Cliente(nome="Ana Ilustrativa")
    db.add(ana)
    db.flush()
    d1, d2 = hoje() - timedelta(days=400), hoje() - timedelta(days=380)
    v1 = _importada(db, ana, d1 + timedelta(days=3), uid, parcelamento="inst-a")
    v2 = _importada(db, ana, d2 + timedelta(days=2), uid, parcelamento="inst-b")
    c1 = _compra(db, ana, d1, placa="AAA1B11")
    c2 = _compra(db, ana, d2, placa="BBB2C22")
    assert cruzamento.cruzar(db) == 2
    assert (c1.venda_id, c2.venda_id) == (v1.id, v2.id)
    assert (v1.veiculo.placa, v2.veiculo.placa) == ("AAA1B11", "BBB2C22")
    assert v1.veiculo.marca == "Honda" and v1.veiculo.modelo == "BIZ 125"
