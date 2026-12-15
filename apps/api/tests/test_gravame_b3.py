"""Gravame pela API da B3: prévia, registro, baixa na quitação, cancelamento e consulta.

Nenhum teste chama a B3 de verdade: `b3_falsa` injeta um httpx.MockTransport (tests/b3_falso.py)
e o Asaas é o falso de sempre. Dados ilustrativos.
"""

from datetime import timedelta

import httpx
import pytest
from sqlalchemy import func, select

from app import b3
from app.config import obter_config
from app.models import AuditLog, AvisoLinha, MunicipioTom, OperacaoB3, PosVenda
from app.tempo import hoje
from tests.asaas_falso import gerar_cpf
from tests.b3_falso import CNPJ_LOJA, B3Falsa
from tests.conftest import novo_veiculo
from tests.test_cobranca import asaas_falso, webhook  # noqa: F401

CHASSI = "9C2KC2210NR000001"  # ilustrativo
CONFIG_B3 = {
    "b3_url": "https://api-revolucaosng-cert.b3.com.br",
    "b3_client_id": "cliente-de-teste",
    "b3_client_secret": "segredo-de-teste",
    "b3_chave": "chave-de-teste",
    "b3_certificado": "/nao/existe.crt",
    "b3_certificado_chave": "/nao/existe.key",
    "b3_credor_nome": "RC Motos Ilustrativa Ltda",
    "b3_credor_cnpj": CNPJ_LOJA,
    "b3_credor_logradouro": "Avenida Ilustrativa",
    "b3_credor_numero": "100",
    "b3_credor_bairro": "Centro",
    "b3_credor_uf": "PI",
    "b3_credor_municipio_tom": "1219",
    "b3_credor_cep": "64000000",
    "b3_credor_telefone": "86999990000",
    "b3_cidade_liberacao": "Teresina",
    "b3_uf_licenciamento": "PI",
}


@pytest.fixture
def b3_falsa(monkeypatch):
    falsa = B3Falsa()
    config = obter_config()
    for campo, valor in CONFIG_B3.items():
        monkeypatch.setattr(config, campo, valor)
    b3.usar_transporte(httpx.MockTransport(falsa.responder))
    yield falsa
    b3.usar_transporte(None)


def venda_com_gravame(api, *, chassi=CHASSI, placa="ABC1D23", cpf=None, cidade="Teresina"):
    v = novo_veiculo(api, placa=placa, chassi=chassi, renavam="12345678901")
    r = api.post(
        "/vendas",
        json={
            "veiculo_id": v["id"],
            "cliente_novo": {
                "nome": "Cliente Ilustrativo da Silva",
                "telefone": "(86) 99999-0001",
                "cpf_cnpj": cpf or gerar_cpf(123456789),
                "cep": "64001-000",
                "logradouro": "Rua das Flores",
                "numero": "12",
                "bairro": "Centro",
                "cidade": cidade,
                "uf": "PI",
            },
            "valor": "14500.00",
            "forma": "parcelado_loja",
            "entrada": "5500.00",
            "numero_parcelas": 3,
            "valor_parcela": "3000.00",
            "primeiro_vencimento": (hoje() + timedelta(days=10)).isoformat(),
        },
    )
    assert r.status_code == 201, r.text
    return r.json()


def url(venda, acao=""):
    return f"/linha/vendas/{venda['id']}/gravame/b3" + (f"/{acao}" if acao else "")


def test_desligada_sem_configuracao_mostra_o_que_falta(dono, asaas_falso):  # noqa: F811
    venda = venda_com_gravame(dono)
    r = dono.get(url(venda))
    assert r.status_code == 200, r.text
    out = r.json()
    assert out["configurado"] is False and "B3_URL" in out["falta_configurar"]
    assert out["pode_registrar"] is False
    # a prévia já mostra o que vai e o que falta da venda (o endereço da loja vem do servidor)
    assert any(f.startswith("Loja") for f in out["previa"]["faltando"])
    r = dono.post(url(venda, "registrar"), json={"municipio_tom": 1219})
    assert r.status_code == 409 and "não está ligada" in r.json()["detail"]


def test_previa_completa_e_registro(dono, financeiro, asaas_falso, b3_falsa, db):  # noqa: F811
    venda = venda_com_gravame(dono)
    out = financeiro.get(url(venda)).json()
    assert out["configurado"] is True and out["homologacao"] is True
    # Comprador de Teresina, a cidade da loja: o código TOM vem da configuração
    assert out["sugestoes"]["municipio_tom"] == 1219
    assert out["sugestoes"]["numero_contrato"] == f"RC{venda['id']:06d}"
    assert out["previa"]["faltando"] == [] and out["pode_registrar"] is True
    textos = {i["rotulo"]: i["valor"] for g in out["previa"]["grupos"] for i in g["itens"]}
    assert textos["Chassi"] == CHASSI and textos["Parcelas"] == "3 × R$ 3.000,00"
    assert "•••" in textos["CPF/CNPJ"]  # documento mascarado na tela

    r = financeiro.post(url(venda, "registrar"), json=out["sugestoes"])
    assert r.status_code == 200, r.text
    out = r.json()
    assert out["apontamento"] == b3_falsa.proximo and out["situacao"] == "registrado"
    assert out["situacao_b3"] == "ATIVO" and out["previa"] is None
    assert out["pode_baixar"] is False  # carnê em aberto
    assert out["pode_cancelar"] is True

    metodo, caminho, corpo = b3_falsa.chamadas[-1]
    d = corpo["data"]
    assert caminho.endswith("/transacoes/inclusoes")
    assert d["veiculo"] == {
        "numChassi": CHASSI,
        "indRemarcacao": 0,
        "numAnoFabricacao": 2022,
        "numAnoModelo": 2022,
        "indVeiculoNovo": 0,
        "siglaUfLicenciamento": "PI",
        "siglaUfPlaca": "PI",
        "numPlaca": "ABC1D23",
        "numRenavam": "12345678901",
    }
    assert d["credor"]["numDocumento"] == CNPJ_LOJA
    assert d["credor"]["nome"] == "RC MOTOS ILUSTRATIVA LTDA"
    assert d["financiado"]["nome"] == "CLIENTE ILUSTRATIVO DA SILVA"
    assert d["financiado"]["indTipoDocumento"] == 1
    assert d["financiado"]["codMunicipioEndereco"] == 1219
    assert d["financiado"]["numDddTelefone"] == "86"
    c = d["contrato"]
    assert c["codTipoApontamento"] == 3 and c["valPrincipal"] == 9000.0
    assert c["valParcela"] == 3000.0 and c["nomeCidadeLiberacao"] == "TERESINA"
    assert c["dtVencimentoPrimeiraParcela"] == (hoje() + timedelta(days=10)).isoformat()
    assert c["numDocumentoRecebedor"] == CNPJ_LOJA

    pos = db.scalar(select(PosVenda).where(PosVenda.venda_id == venda["id"]))
    assert pos.gravame_plataforma == "B3" and pos.gravame_registrado_em == hoje()
    assert pos.gravame_contrato == f"RC{venda['id']:06d}"
    assert db.scalar(select(func.count(OperacaoB3.id))) == 1
    assert db.scalar(select(MunicipioTom.codigo).where(MunicipioTom.cidade == "TERESINA")) == 1219
    assert db.scalar(select(func.count(AuditLog.id)).where(AuditLog.entidade == "pos_venda")) >= 1
    # Linha do veículo mostra o apontamento
    linha_out = dono.get(f"/veiculos/{venda['veiculo']['id']}/linha").json()
    assert linha_out["pos_venda"]["gravame_b3_apontamento"] == out["apontamento"]
    assert linha_out["pos_venda"]["gravame_b3_se_aplica"] is True
    # Não registra duas vezes
    r = financeiro.post(url(venda, "registrar"), json=out["sugestoes"])
    assert r.status_code == 409


def test_falta_dado_nao_chama_a_b3(dono, asaas_falso, b3_falsa):  # noqa: F811
    v = novo_veiculo(dono, placa="ABC1D23")  # sem chassi nem RENAVAM
    r = dono.post(
        "/vendas",
        json={
            "veiculo_id": v["id"],
            "cliente_novo": {
                "nome": "Cliente Sem Endereco",
                "cpf_cnpj": gerar_cpf(555),
                "telefone": "(86) 99999-0002",
            },
            "valor": "14500.00",
            "forma": "parcelado_loja",
            "entrada": "5500.00",
            "numero_parcelas": 3,
            "valor_parcela": "3000.00",
            "primeiro_vencimento": (hoje() + timedelta(days=10)).isoformat(),
        },
    )
    venda = r.json()
    out = dono.get(url(venda)).json()
    faltando = out["previa"]["faltando"]
    assert "Veículo: chassi" in faltando and "Veículo: RENAVAM (veículo emplacado)" in faltando
    assert "Comprador: CEP" in faltando and "Comprador: código TOM do município" in faltando
    r = dono.post(url(venda, "registrar"), json={})
    assert r.status_code == 422 and "Falta preencher" in r.json()["detail"]
    assert b3_falsa.chamadas == []


def test_recusa_da_b3_fica_registrada(dono, asaas_falso, b3_falsa, db):  # noqa: F811
    venda = venda_com_gravame(dono)
    b3_falsa.recusar_com = (422, 57, "CNPJ do credor diferente do autenticado")
    r = dono.post(url(venda, "registrar"), json={"municipio_tom": 1219})
    assert r.status_code == 422
    assert "CNPJ do credor" in r.json()["detail"] and "(código 57)" in r.json()["detail"]
    op = db.scalar(select(OperacaoB3))
    assert op.sucesso is False and op.codigo == 57 and op.tipo == "inclusao"
    pos = db.scalar(select(PosVenda).where(PosVenda.venda_id == venda["id"]))
    assert pos is None or pos.gravame_b3_apontamento is None
    # indisponível: pede para tentar de novo
    b3_falsa.recusar_com = (503, 31, "Erro de processamento")
    r = dono.post(url(venda, "registrar"), json={"municipio_tom": 1219})
    assert r.status_code == 503
    out = dono.get(url(venda)).json()
    assert [o["codigo"] for o in out["operacoes"]] == [31, 57]


def test_token_reaproveitado_e_renovado_no_401(dono, asaas_falso, b3_falsa):  # noqa: F811
    venda = venda_com_gravame(dono)
    assert dono.post(url(venda, "consultar")).status_code == 200
    assert dono.post(url(venda, "consultar")).status_code == 200
    assert b3_falsa.tokens == 1
    b3_falsa.token_vencido_uma_vez = True
    assert dono.post(url(venda, "consultar")).status_code == 200
    assert b3_falsa.tokens == 2


def test_quitacao_avisa_baixa_na_b3_e_baixa_pelo_sistema(
    dono,
    anonimo,
    asaas_falso,  # noqa: F811
    b3_falsa,
    db,
):
    venda = venda_com_gravame(dono)
    out = dono.post(url(venda, "registrar"), json={"municipio_tom": 1219}).json()
    assert dono.post(url(venda, "baixar")).status_code == 409  # carnê em aberto
    for numero in (1, 2, 3):
        pagamento = asaas_falso.pagar(asaas_falso.da_parcela(numero)["id"])
        webhook(anonimo, f"evt_{numero}", "PAYMENT_RECEIVED", pagamento)
    aviso = db.scalar(select(AvisoLinha))
    assert "fazer a baixa do gravame na B3" in aviso.texto
    out = dono.get(url(venda)).json()
    assert out["situacao"] == "baixa_pendente" and out["pode_baixar"] is True
    r = dono.post(url(venda, "baixar"))
    assert r.status_code == 200, r.text
    out = r.json()
    assert out["situacao"] == "baixado" and out["situacao_b3"] == "BAIXADO"
    _, caminho, corpo = b3_falsa.chamadas[-1]
    assert caminho.endswith("/transacoes/baixas")
    assert corpo["data"]["dadosValidacao"]["numApontamento"] == out["apontamento"]
    assert corpo["data"]["dadosValidacao"]["numChassiVeiculo"] == CHASSI
    linha_out = dono.get(f"/veiculos/{venda['veiculo']['id']}/linha").json()
    assert "gravame" not in [p["tipo"] for p in linha_out["pendencias"]]


def test_cancelar_registro_e_venda_cancelada(dono, asaas_falso, b3_falsa, db):  # noqa: F811
    venda = venda_com_gravame(dono)
    dono.post(url(venda, "registrar"), json={"municipio_tom": 1219})
    r = dono.post(url(venda, "cancelar"))
    assert r.status_code == 200, r.text
    out = r.json()
    assert out["apontamento"] is None and out["situacao"] == "sem_gravame"
    assert out["situacao_b3"] == "CANCELADO" and out["previa"] is not None
    # registra de novo depois do cancelamento
    out = dono.post(url(venda, "registrar"), json={"municipio_tom": 1219}).json()
    assert out["apontamento"] is not None
    # venda cancelada com gravame ativo: a linha do veículo aponta e o cancelamento na B3 vale
    r = dono.post(f"/vendas/{venda['id']}/cancelar", json={"motivo": "Desistência"})
    assert r.status_code == 200, r.text
    linha_out = dono.get(f"/veiculos/{venda['veiculo']['id']}/linha").json()
    assert linha_out["pos_venda"] is None
    pendente = linha_out["gravame_b3_cancelada"]
    assert pendente["venda_id"] == venda["id"] and pendente["apontamento"] == out["apontamento"]
    out = dono.get(url(venda)).json()
    assert out["venda_cancelada"] is True and out["pode_cancelar"] is True
    assert out["pode_registrar"] is False and out["pode_baixar"] is True  # passado o prazo
    assert dono.post(url(venda, "cancelar")).status_code == 200
    linha_out = dono.get(f"/veiculos/{venda['veiculo']['id']}/linha").json()
    assert linha_out["gravame_b3_cancelada"] is None


def test_cancelamento_fora_do_prazo(dono, asaas_falso, b3_falsa, db):  # noqa: F811
    venda = venda_com_gravame(dono)
    dono.post(url(venda, "registrar"), json={"municipio_tom": 1219})
    pos = db.scalar(select(PosVenda).where(PosVenda.venda_id == venda["id"]))
    pos.gravame_registrado_em = hoje() - timedelta(days=31)
    db.commit()
    assert dono.get(url(venda)).json()["pode_cancelar"] is False
    r = dono.post(url(venda, "cancelar"))
    assert r.status_code == 409 and "baixa" in r.json()["detail"]


def test_consulta_adota_gravame_da_loja_feito_fora(dono, asaas_falso, b3_falsa, db):  # noqa: F811
    cpf = gerar_cpf(777)
    venda = venda_com_gravame(dono, cpf=cpf)
    b3_falsa.apontamentos[CHASSI] = {
        "numApontamento": 99887766,
        "descStatus": "ATIVO",
        "codDetalheTransacao": 3,
        "dtInclusao": (hoje() - timedelta(days=2)).isoformat(),
        "dtFechamento": None,
        "credor": {"nome": "RC MOTOS ILUSTRATIVA LTDA", "numDocumento": CNPJ_LOJA},
        "financiado": {"nome": "X", "numDocumento": cpf},
        "contrato": {"dadosContrato": {"numContrato": "CT123"}},
    }
    r = dono.post(url(venda, "consultar"))
    assert r.status_code == 200, r.text
    out = r.json()
    assert "agora acompanhado aqui" in out["mensagem"]
    assert out["apontamento"] == 99887766 and out["situacao"] == "registrado"
    pos = db.scalar(select(PosVenda).where(PosVenda.venda_id == venda["id"]))
    assert pos.gravame_contrato == "CT123"
    assert pos.gravame_registrado_em == hoje() - timedelta(days=2)


def test_consulta_de_gravame_de_outro_credor_nao_adota(dono, asaas_falso, b3_falsa):  # noqa: F811
    venda = venda_com_gravame(dono)
    b3_falsa.apontamentos[CHASSI] = {
        "numApontamento": 11112222,
        "descStatus": "ATIVO",
        "codDetalheTransacao": 3,
        "credor": {"nome": "BANCO", "numDocumento": "99999999000191"},
        "financiado": {"numDocumento": None},
    }
    out = dono.post(url(venda, "consultar")).json()
    assert "outro credor" in out["mensagem"] and out["apontamento"] is None
    # sem gravame nenhum
    b3_falsa.apontamentos.clear()
    out = dono.post(url(venda, "consultar")).json()
    assert out["mensagem"] == "A B3 não tem gravame para este veículo."
    assert out["situacao_b3"] == "SEM GRAVAME"


def test_so_parcelado_na_loja_e_quem_pode(
    dono,
    vendedor,
    usuario_vendedor,
    asaas_falso,  # noqa: F811
    b3_falsa,
):
    v = novo_veiculo(dono, placa="AAA1A11", chassi="9C2KC2210NR000002")
    financiada = dono.post(
        "/vendas",
        json={
            "veiculo_id": v["id"],
            "cliente_novo": {"nome": "Comprador Banco", "telefone": "(86) 99999-0003"},
            "valor": "14500.00",
            "forma": "financiado_banco",
            "banco": "Banco Ilustrativo",
        },
    ).json()
    assert dono.get(url(financiada)).status_code == 422
    venda = venda_com_gravame(dono)
    assert vendedor.get(url(venda)).status_code == 403
    assert vendedor.post(url(venda, "registrar"), json={}).status_code == 403


def test_texto_no_padrao_da_b3():
    from app.gravame_b3 import placa_b3, telefone_b3, texto

    assert texto("  São  João do Piauí ", 25, so_letras_e_numeros=True) == "SAO JOAO DO PIAUI"
    assert texto("Rua Ação, nº 5 – fundos", 30) == "RUA ACAO, NO 5 FUNDOS"
    assert placa_b3("abc-1d23") == "ABC1D23" and placa_b3("AB12") is None
    assert telefone_b3("+55 (86) 99999-0001") == ("86", "999990001")
