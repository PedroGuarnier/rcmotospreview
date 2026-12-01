"""Site: "Me avise quando chegar" (POST /publico/avise-me) — validação, consentimento, limite,
armadilha para robô e nada vazando na resposta."""

from decimal import Decimal

import pytest
from sqlalchemy import func, select

from app.models import AnotacaoInteressado, AuditLog, Interessado, OrigemInteressado
from app.rotas import publico, publico_interesse
from app.tempo import hoje
from tests.conftest import novo_veiculo

PEDIDO = {
    "nome": "Clara Visitante",
    "whatsapp": "(86) 98888-7777",
    "procura": "Biz 125 até 13 mil",
    "consentimento": True,
}


@pytest.fixture(autouse=True)
def _limite_zerado():
    publico._acessos.clear()
    publico_interesse._pedidos_recentes.clear()
    yield
    publico._acessos.clear()
    publico_interesse._pedidos_recentes.clear()


def _pedir(cliente, **campos):
    return cliente.post("/publico/avise-me", json={**PEDIDO, **campos})


def _total(db):
    db.expire_all()
    return db.scalar(select(func.count(Interessado.id)))


def test_pedido_vira_interessado_do_site(anonimo, db):
    r = _pedir(anonimo)
    assert r.status_code == 200
    assert r.json() == {"recebido": True}  # e mais nada
    [i] = db.scalars(select(Interessado)).all()
    assert (i.nome, i.telefone, i.origem) == ("Clara Visitante", "86988887777", "site")
    assert i.responsavel_id is None  # todos os vendedores veem
    assert i.proximo_contato == hoje()  # entra nos retornos de hoje
    assert i.consentimento_em is not None and "política de privacidade" in i.consentimento_texto
    # o texto livre virou critério (e ficou guardado como foi escrito)
    assert i.tipo == "moto" and i.marcas == ["Honda"] and i.modelos == ["Biz 125"]
    assert i.preco_max == Decimal("13000.00")
    assert "“Biz 125 até 13 mil”" in i.observacao
    # no histórico: criado pelo site (sem usuário) e sem o telefone inteiro
    linha = db.scalar(select(AuditLog).where(AuditLog.entidade == "interessado"))
    assert linha.usuario_id is None and linha.alteracoes["telefone"] == "•••7777"


def test_consentimento_e_obrigatorio(anonimo, db):
    r = _pedir(anonimo, consentimento=False)
    assert r.status_code == 422
    assert "concorda" in r.json()["detail"]
    corpo = {k: v for k, v in PEDIDO.items() if k != "consentimento"}
    assert anonimo.post("/publico/avise-me", json=corpo).status_code == 422
    assert _total(db) == 0


@pytest.mark.parametrize(
    "campos",
    [
        {"whatsapp": "123"},
        {"whatsapp": ""},
        {"nome": ""},
        {"nome": "x" * 121},
        {"procura": "  "},
        {"procura": "x" * 501},
        {"tipo": "aviao"},
        {"veiculo_id": 0},
        {"admin": True},  # campo que não existe
        # consentimento explícito: só o booleano true (nada de "true", 1 ou "sim")
        {"consentimento": "true"},
        {"consentimento": 1},
        {"consentimento": "sim"},
        {"nome": "\x00\x01"},  # só caractere de controle: vazio
    ],
)
def test_validacao(anonimo, db, campos):
    assert _pedir(anonimo, **campos).status_code == 422
    assert _total(db) == 0


def test_armadilha_para_robo(anonimo, db):
    r = _pedir(anonimo, site="https://spam.example")
    assert r.status_code == 200 and r.json() == {"recebido": True}  # o robô não percebe
    assert _total(db) == 0


def test_limite_por_minuto(anonimo, db):
    for n in range(5):
        assert _pedir(anonimo, whatsapp=f"8698888000{n}").status_code == 200
    r = _pedir(anonimo, whatsapp="86988880009")
    assert r.status_code == 429
    assert _total(db) == 5
    # outra conexão segue podendo pedir
    assert (
        anonimo.post(
            "/publico/avise-me",
            json={**PEDIDO, "whatsapp": "86988880010"},
            headers={"x-forwarded-for": "198.51.100.7"},
        ).status_code
        == 200
    )


def test_mesmo_whatsapp_nao_duplica_nem_revela_que_existia(anonimo, db):
    primeiro = _pedir(anonimo)
    segundo = _pedir(anonimo, procura="Pop 110")
    assert primeiro.json() == segundo.json() == {"recebido": True}
    assert _total(db) == 1
    textos = db.scalars(select(AnotacaoInteressado.texto)).all()
    assert textos == ["Pediu de novo. Pelo site: “Pop 110”"]


def test_no_anuncio_o_interesse_vem_do_veiculo(anonimo, dono, db):
    v = novo_veiculo(dono, marca="Yamaha", modelo="Factor 150", placa=None)
    r = _pedir(anonimo, procura="Quero uma parecida", veiculo_id=v["id"])
    assert r.status_code == 200
    i = db.scalar(select(Interessado))
    assert (i.tipo, i.marcas, i.modelos) == ("moto", ["Yamaha"], ["Factor"])
    assert "Yamaha Factor 150 2022" in i.observacao
    # veículo que não está à venda: o pedido vale, só sem o interesse do anúncio
    dono.patch(f"/veiculos/{v['id']}", json={"situacao": "preparacao"})
    r = _pedir(anonimo, whatsapp="86977776666", procura="algo bom", veiculo_id=v["id"])
    assert r.status_code == 200
    novo = db.scalar(select(Interessado).where(Interessado.telefone == "86977776666"))
    assert novo.marcas == [] and "anúncio" not in novo.observacao


def test_pedido_do_site_aparece_para_a_equipe(anonimo, vendedor, db):
    _pedir(anonimo, tipo="carro", procura="Onix até 60 mil")
    r = vendedor.get("/interessados/retornos").json()
    [i] = r["retornos"]
    assert i["origem"] == OrigemInteressado.site and i["responsavel"] is None
    assert i["dias_atraso"] == 0


def test_caractere_de_controle_nao_derruba_a_rota(anonimo, db):
    """NUL no texto era erro 500 (o Postgres recusa NUL): agora sai antes de gravar."""
    r = _pedir(anonimo, nome="Cla\x00ra", procura="Biz\x00 125\x07", site="\x00")
    assert r.status_code == 200 and r.json() == {"recebido": True}
    i = db.scalar(select(Interessado))
    assert i.nome == "Clara" and "\x00" not in i.observacao


def test_teto_geral_vale_mesmo_trocando_o_endereco(anonimo, db):
    """Quem troca o X-Forwarded-For a cada pedido escapa do limite por conexão, mas não do teto
    da loja inteira."""
    teto = publico_interesse.LIMITE_GERAL_POR_MINUTO
    respostas = [
        anonimo.post(
            "/publico/avise-me",
            json={**PEDIDO, "whatsapp": f"869{n:08d}"},
            headers={"x-forwarded-for": f"203.0.113.{n}"},
        ).status_code
        for n in range(teto + 2)
    ]
    assert respostas[:teto] == [200] * teto
    assert respostas[teto:] == [429, 429]
    assert _total(db) == teto
