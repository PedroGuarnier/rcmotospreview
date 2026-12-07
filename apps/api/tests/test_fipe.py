"""Tabela FIPE com transporte falso: cache do mês, falha, limite e o veículo guardando o valor.
Nenhum teste chama a API de verdade."""

import json
from datetime import date
from decimal import Decimal

import httpx
import pytest
from sqlalchemy import func, select

from app import fipe
from app.models import AuditLog, FipeCache, TipoVeiculo
from tests.conftest import novo_veiculo

BASE = "/fipe/api/v1/motos"
RESPOSTAS = {
    f"{BASE}/marcas": [{"codigo": "80", "nome": "HONDA"}, {"codigo": "101", "nome": "YAMAHA"}],
    f"{BASE}/marcas/80/modelos": {
        "modelos": [
            {"codigo": 12257, "nome": "BIZ 125 EX KUROMI"},
            {"codigo": 11239, "nome": "BIZ 125 ES/ 125 ES FLEX"},
            {"codigo": 7467, "nome": "BIZ 110i"},
        ],
        "anos": [],
    },
    f"{BASE}/marcas/80/modelos/11239/anos": [
        {"codigo": "32000-1", "nome": "32000 Gasolina"},
        {"codigo": "2021-1", "nome": "2021 Gasolina"},
    ],
    f"{BASE}/marcas/80/modelos/12257/anos": [{"codigo": "2026-1", "nome": "2026 Gasolina"}],
    f"{BASE}/marcas/80/modelos/11239/anos/2021-1": {
        "TipoVeiculo": 2,
        "Valor": "R$ 14.729,00",
        "Marca": "HONDA",
        "Modelo": "BIZ 125 ES/ 125 ES FLEX",
        "AnoModelo": 2021,
        "Combustivel": "Gasolina",
        "CodigoFipe": "811080-8",
        "MesReferencia": "dezembro de 2026",
        "SiglaCombustivel": "G",
    },
}


class FipeFalsa:
    def __init__(self) -> None:
        self.chamadas: list[str] = []
        self.modo = "ok"  # ok | erro | limite | timeout

    def __call__(self, request: httpx.Request) -> httpx.Response:
        caminho = request.url.path
        self.chamadas.append(caminho)
        if self.modo == "timeout":
            raise httpx.ConnectTimeout("sem resposta", request=request)
        if self.modo == "erro":
            return httpx.Response(502, text="bad gateway")
        if self.modo == "limite":
            return httpx.Response(429, headers={"x-ratelimit-reset": "120"}, text="limite")
        if caminho not in RESPOSTAS:
            return httpx.Response(
                404, json={"error": "failed to locate the information on fipe.org"}
            )
        return httpx.Response(200, content=json.dumps(RESPOSTAS[caminho]))


@pytest.fixture
def falsa():
    api = FipeFalsa()
    fipe.usar_transporte(httpx.MockTransport(api))
    yield api
    fipe.usar_transporte(None)


def _mes(monkeypatch, ano: int, mes: int):
    monkeypatch.setattr(fipe, "hoje", lambda: date(ano, mes, 10))


def test_marca_modelo_ano_e_valor(dono, falsa):
    r = dono.get("/fipe/moto/marcas")
    assert r.status_code == 200, r.text
    assert r.json()["itens"][0] == {"codigo": "80", "nome": "HONDA"}
    assert r.json()["desatualizado"] is False
    modelos = dono.get("/fipe/moto/marcas/80/modelos").json()["itens"]
    assert {"codigo": "11239", "nome": "BIZ 125 ES/ 125 ES FLEX"} in modelos
    anos = dono.get("/fipe/moto/marcas/80/modelos/11239/anos").json()["itens"]
    assert anos[0] == {"codigo": "32000-1", "nome": "Zero km Gasolina"}
    valor = dono.get("/fipe/moto/marcas/80/modelos/11239/anos/2021-1").json()
    assert Decimal(valor["valor"]) == Decimal("14729.00")
    assert valor["codigo_fipe"] == "811080-8"
    assert valor["mes_referencia"] == "dezembro de 2026"
    assert valor["chave"] == "moto:80:11239:2021-1"
    assert valor["descricao"] == "HONDA BIZ 125 ES/ 125 ES FLEX 2021 Gasolina"
    # a chave refaz a mesma consulta
    assert dono.get("/fipe/valor", params={"chave": valor["chave"]}).json()["valor"] == "14729.00"


def test_cache_do_mes_nao_chama_a_api_de_novo(dono, falsa, db, monkeypatch):
    _mes(monkeypatch, 2026, 12)
    for _ in range(3):
        assert dono.get("/fipe/moto/marcas").status_code == 200
    assert falsa.chamadas == ["/fipe/api/v1/motos/marcas"]
    guardado = db.scalar(select(FipeCache))
    assert (guardado.chave, guardado.mes) == ("motos/marcas", "2026-12")
    # cache técnico: nada no audit log
    assert db.scalar(select(func.count(AuditLog.id)).where(AuditLog.entidade.like("%fipe%"))) == 0
    # mês novo: a tabela mudou, busca de novo
    _mes(monkeypatch, 2027, 1)
    dono.get("/fipe/moto/marcas")
    assert len(falsa.chamadas) == 2
    db.expire_all()
    assert db.scalar(select(FipeCache.mes)) == "2027-01"


@pytest.mark.parametrize("modo", ["erro", "timeout", "limite"])
def test_falha_usa_o_cache_antigo_marcado(dono, falsa, monkeypatch, modo):
    _mes(monkeypatch, 2026, 11)
    dono.get("/fipe/moto/marcas/80/modelos/11239/anos/2021-1")
    _mes(monkeypatch, 2026, 12)
    falsa.modo = modo
    r = dono.get("/fipe/moto/marcas/80/modelos/11239/anos/2021-1")
    assert r.status_code == 200
    assert r.json()["desatualizado"] is True and r.json()["valor"] == "14729.00"


@pytest.mark.parametrize("modo", ["erro", "timeout", "limite"])
def test_falha_sem_cache_responde_503_sem_travar(dono, falsa, modo):
    falsa.modo = modo
    r = dono.get("/fipe/moto/marcas")
    assert r.status_code == 503
    assert "FIPE" in r.json()["detail"]
    # o cadastro do veículo segue sem a FIPE
    assert (
        dono.post(
            "/veiculos",
            json={"tipo": "moto", "marca": "Honda", "modelo": "Biz", "valor_compra": "9000"},
        ).status_code
        == 201
    )


def test_limite_para_de_chamar_a_api(dono, falsa):
    falsa.modo = "limite"
    assert dono.get("/fipe/moto/marcas").status_code == 503
    falsa.modo = "ok"
    # bloqueado depois do 429: não insiste (a API gratuita tem limite diário)
    assert dono.get("/fipe/carro/marcas").status_code == 503
    assert len(falsa.chamadas) == 1


def test_nao_encontrado_e_codigo_invalido(dono, falsa):
    assert dono.get("/fipe/moto/marcas/999/modelos").status_code == 404
    assert len(falsa.chamadas) == 1
    for url in (
        "/fipe/moto/marcas/abc/modelos",
        "/fipe/moto/marcas/80/modelos/1;drop/anos",
        "/fipe/moto/marcas/80/modelos/11239/anos/2021",
        "/fipe/valor?chave=moto:80:11239",
    ):
        assert dono.get(url).status_code == 404, url
    assert len(falsa.chamadas) == 1  # código inválido nem chega à API
    assert dono.get("/fipe/aviao/marcas").status_code == 422


def test_precisa_de_login(anonimo, vendedor, falsa):
    assert anonimo.get("/fipe/moto/marcas").status_code == 401
    # de valores, o vendedor vê só o preço de vitrine (07/12/2026); a troca é com o gerente
    assert vendedor.get("/fipe/moto/marcas").status_code == 403


def test_ler_valor():
    assert fipe.ler_valor("R$ 14.729,00") == Decimal("14729.00")
    assert fipe.ler_valor("R$ 1.234.567,89") == Decimal("1234567.89")
    assert fipe.ler_valor(None) is None
    assert fipe.ler_valor("—") is None


def test_procurar_por_texto(db, falsa):
    achado = fipe.procurar(db, TipoVeiculo.moto, "Honda", "Biz 125", 2021)
    assert achado["codigo_fipe"] == "811080-8" and achado["valor"] == Decimal("14729.00")
    assert fipe.procurar(db, TipoVeiculo.moto, "Suzuki", "Yes", 2020) is None
    assert fipe.procurar(db, TipoVeiculo.moto, "Honda", "Biz 125", 1999) is None


def test_veiculo_guarda_a_avaliacao(dono, vendedor):
    fipe_ok = {
        "fipe_codigo": "811080-8",
        "fipe_valor": "14729.00",
        "fipe_referencia": "dezembro de 2026",
        "fipe_descricao": "HONDA BIZ 125 ES/ 125 ES FLEX 2021 Gasolina",
        "fipe_chave": "moto:80:11239:2021-1",
    }
    v = novo_veiculo(dono, **fipe_ok)
    assert {k: v[k] for k in fipe_ok} == fipe_ok
    assert vendedor.get(f"/veiculos/{v['id']}").json()["fipe_valor"] is None  # só vitrine
    r = dono.patch(f"/veiculos/{v['id']}", json={"fipe_codigo": "abc"})
    assert r.status_code == 422
    r = dono.patch(f"/veiculos/{v['id']}", json={"fipe_chave": "moto:80"})
    assert r.status_code == 422
    vazio = dict.fromkeys(fipe_ok)
    r = dono.patch(f"/veiculos/{v['id']}", json=vazio)
    assert r.status_code == 200 and r.json()["fipe_valor"] is None


def test_assistente_responde_valor_fipe(db, falsa):
    """A ferramenta da IA ("quanto vale uma Biz 125 2021 na FIPE?"), com o mesmo cache."""
    from app.ia import ferramentas
    from app.models import Perfil
    from tests.conftest import criar_usuario

    assert "consultar_fipe" not in [
        f.nome for f in ferramentas.disponiveis(criar_usuario(Perfil.vendedor))
    ]
    vendedor = criar_usuario(Perfil.gerente, "gerente-fipe@teste.local")
    texto, erro = ferramentas.executar(
        db,
        vendedor,
        "consultar_fipe",
        {"tipo": "moto", "marca": "Honda", "modelo": "Biz 125", "ano": 2021},
    )
    assert not erro
    resultado = json.loads(texto)
    assert resultado["valor_fipe"] == "R$ 14.729,00"
    assert resultado["mes_de_referencia"] == "dezembro de 2026"
    texto, erro = ferramentas.executar(
        db, vendedor, "consultar_fipe", {"tipo": "moto", "marca": "Honda", "modelo": "XYZ"}
    )
    assert erro and "Não achei" in json.loads(texto)["erro"]
    falsa.modo = "erro"
    fipe.usar_transporte(httpx.MockTransport(falsa))
    texto, erro = ferramentas.executar(
        db, vendedor, "consultar_fipe", {"tipo": "carro", "marca": "Fiat", "modelo": "Uno"}
    )
    assert erro and "FIPE" in json.loads(texto)["erro"]
