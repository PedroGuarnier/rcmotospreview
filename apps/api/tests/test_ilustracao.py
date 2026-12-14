"""Ilustração (desenho) do veículo e a carga do estoque por planilha."""

import io
import shutil
from decimal import Decimal
from pathlib import Path

import pytest
from PIL import Image
from sqlalchemy import select

from app import estoque_inicial
from app.config import obter_config
from app.models import Situacao, Veiculo
from tests.conftest import novo_veiculo


def _desenho(formato: str = "PNG") -> bytes:
    """Desenho com fundo transparente (canto vazio) e um miolo pintado."""
    img = Image.new("RGBA", (400, 288), (0, 0, 0, 0))
    for x in range(100, 300):
        for y in range(80, 200):
            img.putpixel((x, y), (236, 208, 47, 255))
    saida = io.BytesIO()
    img.save(saida, formato)
    return saida.getvalue()


def _enviar(api, veiculo_id: int, dados: bytes, nome: str = "moto.png"):
    return api.put(
        f"/veiculos/{veiculo_id}/ilustracao", files={"arquivo": (nome, dados, "image/png")}
    )


def test_ilustracao_mantem_transparencia_e_aparece_no_site(dono, anonimo):
    v = novo_veiculo(dono)
    r = _enviar(dono, v["id"], _desenho("WEBP"), "moto.webp")
    assert r.status_code == 200, r.text
    url = r.json()["ilustracao_url"]
    assert url.endswith(".png") and r.json()["fotos"] == []

    servida = Image.open(io.BytesIO(dono.get(url).content))
    assert servida.format == "PNG" and servida.mode == "RGBA"
    assert servida.getpixel((0, 0))[3] == 0  # o fundo continua transparente
    assert servida.getpixel((200, 140)) == (236, 208, 47, 255)

    # lista do estoque, catálogo e página do veículo no site
    assert dono.get("/veiculos").json()[0]["ilustracao_url"] == url
    catalogo = anonimo.get("/publico/veiculos").json()["veiculos"]
    assert catalogo[0]["ilustracao_url"] == url
    assert anonimo.get(f"/publico/veiculos/{v['id']}").json()["ilustracao_url"] == url


def test_trocar_e_remover_apagam_o_arquivo_antigo(dono):
    v = novo_veiculo(dono)
    primeira = _enviar(dono, v["id"], _desenho()).json()["ilustracao_url"]
    segunda = _enviar(dono, v["id"], _desenho()).json()["ilustracao_url"]
    assert primeira != segunda  # nome novo: nenhum cache mostra o desenho antigo
    assert dono.get(primeira).status_code == 404
    assert dono.get(segunda).status_code == 200

    r = dono.delete(f"/veiculos/{v['id']}/ilustracao")
    assert r.status_code == 200 and r.json()["ilustracao_url"] is None
    assert dono.get(segunda).status_code == 404
    assert dono.delete(f"/veiculos/{v['id']}/ilustracao").status_code == 404

    # a troca fica no histórico (audit log pelo ORM)
    eventos = dono.get(f"/veiculos/{v['id']}/historico").json()
    assert any("ilustracao" in str(e) for e in eventos)


def test_excluir_veiculo_apaga_a_ilustracao(dono):
    v = novo_veiculo(dono)
    url = _enviar(dono, v["id"], _desenho()).json()["ilustracao_url"]
    assert dono.delete(f"/veiculos/{v['id']}").status_code == 204
    assert dono.get(url).status_code == 404


def test_ilustracao_permissao_e_arquivo_invalido(dono, gerente, vendedor):
    v = novo_veiculo(dono)
    assert _enviar(vendedor, v["id"], _desenho()).status_code == 403
    assert vendedor.delete(f"/veiculos/{v['id']}/ilustracao").status_code == 403
    assert _enviar(dono, v["id"], b"nao e imagem").status_code == 422
    assert _enviar(gerente, v["id"], _desenho()).status_code == 200


# ---------- Escolha do que aparece sem foto ----------


def test_escolha_da_ilustracao(dono, anonimo, vendedor):
    v = novo_veiculo(dono, ilustracao_escolha="moto-scooter")
    assert v["ilustracao_escolha"] == "moto-scooter"
    assert anonimo.get(f"/publico/veiculos/{v['id']}").json()["ilustracao_escolha"] == (
        "moto-scooter"
    )

    # silhueta de carro em moto: recusa (no cadastro e na edição)
    r = dono.post("/veiculos", json={**_sem_placa(), "ilustracao_escolha": "carro-suv"})
    assert r.status_code == 422
    r = dono.patch(f"/veiculos/{v['id']}", json={"ilustracao_escolha": "carro-suv"})
    assert r.status_code == 422
    # valor fora da lista: recusa; nulo: não mexe
    assert (
        dono.patch(f"/veiculos/{v['id']}", json={"ilustracao_escolha": "foguete"}).status_code
        == 422
    )
    r = dono.patch(f"/veiculos/{v['id']}", json={"ilustracao_escolha": None, "km": 100})
    assert r.status_code == 200 and r.json()["ilustracao_escolha"] == "moto-scooter"

    # trocou para carro: a silhueta de moto volta para a automática
    r = dono.patch(f"/veiculos/{v['id']}", json={"tipo": "carro"})
    assert r.status_code == 200 and r.json()["ilustracao_escolha"] == "automatica"

    # "nenhuma": o site não recebe o desenho enviado; a área da equipe continua vendo
    url = _enviar(dono, v["id"], _desenho()).json()["ilustracao_url"]
    assert anonimo.get(f"/publico/veiculos/{v['id']}").json()["ilustracao_url"] == url
    r = dono.patch(f"/veiculos/{v['id']}", json={"ilustracao_escolha": "nenhuma"})
    assert r.status_code == 200 and r.json()["ilustracao_url"] == url
    publico = anonimo.get(f"/publico/veiculos/{v['id']}").json()
    assert publico["ilustracao_escolha"] == "nenhuma" and publico["ilustracao_url"] is None

    # só quem edita o estoque escolhe
    r = vendedor.patch(f"/veiculos/{v['id']}", json={"ilustracao_escolha": "automatica"})
    assert r.status_code == 403
    eventos = dono.get(f"/veiculos/{v['id']}/historico").json()
    assert any("ilustracao_escolha" in str(e) for e in eventos)


def _sem_placa() -> dict:
    from tests.conftest import VEICULO

    return {**VEICULO, "placa": None}


# ---------- Carga do estoque por planilha ----------

CABECALHO = (
    "ilustracao;marca;modelo;ano_fabricacao;ano_modelo;cor;km;placa;valor_compra;"
    "preco_venda;observacoes\n"
)


@pytest.fixture
def pasta(tmp_path: Path) -> Path:
    (tmp_path / "ilustracoes").mkdir()
    (tmp_path / "ilustracoes" / "pop.webp").write_bytes(_desenho("WEBP"))
    return tmp_path


def _planilha(pasta: Path, *linhas: str) -> Path:
    caminho = pasta / "estoque.csv"
    caminho.write_text(CABECALHO + "\n".join(linhas) + "\n", encoding="utf-8")
    return caminho


@pytest.mark.parametrize(
    ("texto", "esperado"),
    [
        ("R$ 12.500,00", Decimal("12500.00")),
        ("12500", Decimal("12500")),
        ("12.500", Decimal("12500")),
        ("9800,5", Decimal("9800.5")),
        ("", None),
    ],
)
def test_valor_da_planilha(texto, esperado):
    assert estoque_inicial.valor(texto) == esperado


def test_planilha_sem_valores_entra_a_venda_sem_preco_no_site(pasta, dono, anonimo, db, capsys):
    caminho = _planilha(pasta, "pop.webp;Honda;Pop 110i;;2025;Branca;;;;11.900,00;")
    assert estoque_inicial.executar(caminho, gravar=True) == 0
    assert "falta valor de compra" in capsys.readouterr().out
    (pop,) = db.scalars(select(Veiculo)).all()
    # nada chutado: sem valor de compra, aviso no estoque; no site, sem preço
    assert pop.valor_compra is None and pop.situacao == Situacao.a_venda
    assert dono.get("/veiculos").json()[0]["falta_valor_compra"] is True
    (no_site,) = anonimo.get("/publico/veiculos").json()["veiculos"]
    assert no_site["modelo"] == "Pop 110i" and no_site["preco"] is None


def test_carga_antiga_em_preparacao_passa_a_venda(pasta, dono, anonimo, db, capsys):
    """Carga feita antes de 07/12/2026 deixou os veículos em preparação: rodar de novo põe à venda
    (só os que estão em preparação; o resto fica como está)."""
    caminho = _planilha(
        pasta,
        "pop.webp;Honda;Pop 110i;;2025;Branca;;;;;",
        ";Yamaha;Crypton;;;Azul;;;;;",
    )
    assert estoque_inicial.executar(caminho, gravar=True) == 0
    pop, crypton = db.scalars(select(Veiculo).order_by(Veiculo.id)).all()
    for v, situacao in ((pop, "preparacao"), (crypton, "compra")):
        assert dono.patch(f"/veiculos/{v.id}", json={"situacao": situacao}).status_code == 200
    capsys.readouterr()

    assert estoque_inicial.executar(caminho, gravar=False) == 0
    saida = capsys.readouterr().out
    assert "passaria para à venda" in saida and "0 para cadastrar e 1 para pôr à venda" in saida
    db.expire_all()
    assert pop.situacao == Situacao.preparacao  # sem --gravar, nada muda

    assert estoque_inicial.executar(caminho, gravar=True) == 0
    db.expire_all()
    assert (pop.situacao, crypton.situacao) == (Situacao.a_venda, Situacao.compra)
    catalogo = anonimo.get("/publico/veiculos").json()["veiculos"]
    assert [v["modelo"] for v in catalogo] == ["Pop 110i"]


def test_planilha_cadastra_com_ilustracao_e_e_idempotente(pasta, dono, anonimo, db):
    caminho = _planilha(
        pasta,
        "pop.webp;Honda;Pop 110i;;2025;Branca;;;9.000,00;R$ 11.900,00;Na lista: pop",
        ";Yamaha;Crypton;;;Azul;;;5000;;",
    )
    assert estoque_inicial.executar(caminho, gravar=False) == 0
    assert db.scalars(select(Veiculo)).all() == []  # sem --gravar, só confere

    assert estoque_inicial.executar(caminho, gravar=True) == 0
    pop, crypton = db.scalars(select(Veiculo).order_by(Veiculo.id)).all()
    assert pop.situacao == Situacao.a_venda and pop.preco_venda == Decimal("11900.00")
    assert pop.valor_compra == Decimal("9000.00") and pop.ano_modelo == 2025
    assert pop.ilustracao and (obter_config().uploads_dir / pop.ilustracao).is_file()
    assert crypton.situacao == Situacao.a_venda and crypton.preco_venda is None
    assert crypton.ilustracao is None

    # os dois no site, e o preço não aparece (a chave começa desligada)
    catalogo = anonimo.get("/publico/veiculos").json()["veiculos"]
    assert sorted(v["modelo"] for v in catalogo) == ["Crypton", "Pop 110i"]
    catalogo = [v for v in catalogo if v["modelo"] == "Pop 110i"]
    assert catalogo[0]["ilustracao_url"].endswith(".png")
    assert catalogo[0]["preco"] is None and "11900" not in str(catalogo)

    # rodar de novo não duplica
    assert estoque_inicial.executar(caminho, gravar=True) == 0
    db.expire_all()
    assert len(db.scalars(select(Veiculo)).all()) == 2


def test_planilha_nao_le_ilustracao_fora_da_pasta(pasta, dono, db):
    shutil.copy(pasta / "ilustracoes" / "pop.webp", pasta / "fora.webp")
    caminho = _planilha(pasta, "../fora.webp;Honda;Pop 110i;;2025;Branca;;;9000;;")
    assert estoque_inicial.executar(caminho, gravar=True) == 1
    assert db.scalars(select(Veiculo)).all() == []


def test_planilha_padrao_do_repositorio_tem_os_desenhos():
    linhas = estoque_inicial.ler_planilha(estoque_inicial.PLANILHA_PADRAO)
    assert len(linhas) == 11
    # sem valores (a loja informa no sistema): os desenhos e as colunas estão certos
    for linha in linhas:
        assert linha.ilustracao is not None and linha.ilustracao.is_file()
        assert linha.erros == [] and linha.dados is not None
        assert linha.dados.situacao == Situacao.a_venda
