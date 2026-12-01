"""Documentos anexados (veículo e cliente): privados, com permissão, tipo real conferido."""

import io
from pathlib import Path

import pytest
from PIL import Image
from sqlalchemy import select

from app.config import obter_config
from app.models import AuditLog, Documento
from tests.conftest import nova_venda, novo_veiculo

PDF = b"%PDF-1.4\n1 0 obj<<>>endobj\ntrailer<<>>\n%%EOF\n"


def _png() -> bytes:
    saida = io.BytesIO()
    Image.new("RGB", (40, 30), "red").save(saida, "PNG")
    return saida.getvalue()


def _jpg_com_gps() -> bytes:
    img = Image.new("RGB", (40, 30), "blue")
    exif = Image.Exif()
    exif[0x010F] = "Celular de alguém"  # Make
    exif[0x8825] = {1: "S", 2: (5.0, 5.0, 5.0)}  # GPSInfo
    saida = io.BytesIO()
    img.save(saida, "JPEG", exif=exif.tobytes())
    return saida.getvalue()


def _enviar(api, dono: str, dono_id: int, tipo: str, conteudo: bytes, nome: str = "doc.pdf"):
    return api.post(
        f"/{dono}/{dono_id}/documentos?tipo={tipo}",
        files={"arquivo": (nome, conteudo, "application/octet-stream")},
    )


def _cliente(dono_api) -> int:
    v = novo_veiculo(dono_api, placa=None)
    return nova_venda(dono_api, v["id"])["cliente"]["id"]


def test_envia_lista_e_baixa_documento_do_veiculo(dono, db):
    v = novo_veiculo(dono)
    r = _enviar(dono, "veiculos", v["id"], "crlv", PDF, "CRLV João 2026.PDF")
    assert r.status_code == 201, r.text
    [doc] = r.json()
    assert (doc["tipo"], doc["formato"], doc["nome_original"]) == (
        "crlv",
        "pdf",
        "CRLV Joao 2026.pdf",
    )
    assert doc["url"] == f"/documentos/{doc['id']}/arquivo"
    assert dono.get(f"/veiculos/{v['id']}/documentos").json() == [doc]

    r = dono.get(doc["url"])
    assert r.status_code == 200 and r.content == PDF
    assert r.headers["content-type"] == "application/pdf"
    assert r.headers["cache-control"] == "private, no-store"
    assert r.headers["x-content-type-options"] == "nosniff"
    assert r.headers["content-disposition"].startswith("inline")
    assert (
        dono.get(doc["url"] + "?baixar=1").headers["content-disposition"].startswith("attachment")
    )
    linha = db.scalar(select(AuditLog).where(AuditLog.entidade == "documento"))
    assert (linha.acao, linha.veiculo_id) == ("criou", v["id"])


def test_arquivo_fica_fora_da_pasta_publica_com_nome_aleatorio(dono, anonimo, db):
    v = novo_veiculo(dono)
    _enviar(dono, "veiculos", v["id"], "nota_compra", PDF, "recibo-compra-ABC1D23.pdf")
    doc = db.scalar(select(Documento))
    cfg = obter_config()
    no_disco = (cfg.documentos_dir / doc.arquivo).resolve()
    assert no_disco.is_file()
    publica = cfg.uploads_dir.resolve()
    assert publica not in no_disco.parents
    assert not any(publica.rglob(Path(doc.arquivo).name))
    # nome aleatório: nada do veículo, da placa ou do nome original
    assert len(Path(doc.arquivo).stem) == 32 and "ABC1D23" not in doc.arquivo
    # a rota pública de fotos não serve o documento
    for caminho in (f"/arquivos/{doc.arquivo}", f"/arquivos/../documentos/{doc.arquivo}"):
        r = anonimo.get(caminho)
        assert r.status_code in (404, 405) and PDF not in r.content
    # e o catálogo público não fala de documentos
    assert "documento" not in anonimo.get("/publico/veiculos").text.lower()


def test_anonimo_e_perfil_sem_permissao(dono, anonimo, vendedor, financeiro, gerente):
    v = novo_veiculo(dono)
    [doc_v] = _enviar(dono, "veiculos", v["id"], "crlv", PDF).json()
    cliente_id = _cliente(dono)
    [doc_c] = _enviar(dono, "clientes", cliente_id, "cnh_rg", _png(), "cnh.png").json()

    for url in (
        f"/veiculos/{v['id']}/documentos",
        f"/clientes/{cliente_id}/documentos",
        doc_v["url"],
        doc_c["url"],
    ):
        assert anonimo.get(url).status_code == 401, url
    assert anonimo.delete(f"/documentos/{doc_v['id']}").status_code == 401
    assert _enviar(anonimo, "veiculos", v["id"], "crlv", PDF).status_code == 401

    # vendedor: nenhum documento (nota de compra mostra o valor pago; CNH é dado sensível)
    for url in (f"/veiculos/{v['id']}/documentos", f"/clientes/{cliente_id}/documentos"):
        assert vendedor.get(url).status_code == 403, url
    assert vendedor.get(doc_v["url"]).status_code == 403
    assert vendedor.get(doc_c["url"]).status_code == 403
    assert vendedor.delete(f"/documentos/{doc_c['id']}").status_code == 403
    assert _enviar(vendedor, "clientes", cliente_id, "cnh_rg", PDF).status_code == 403

    # financeiro: documentos do cliente sim, do veículo não
    assert financeiro.get(f"/clientes/{cliente_id}/documentos").status_code == 200
    assert financeiro.get(doc_c["url"]).status_code == 200
    assert financeiro.get(f"/veiculos/{v['id']}/documentos").status_code == 403
    assert financeiro.get(doc_v["url"]).status_code == 403
    assert _enviar(financeiro, "veiculos", v["id"], "crlv", PDF).status_code == 403

    # gerente: os dois
    assert gerente.get(doc_v["url"]).status_code == 200
    assert gerente.get(doc_c["url"]).status_code == 200


@pytest.mark.parametrize(
    ("conteudo", "nome"),
    [
        (b"MZ\x90\x00 executavel disfarcado", "contrato.pdf"),
        (b"<html><script>alert(1)</script></html>", "foto.jpg"),
        (b"GIF89a....", "foto.gif"),
        (b"%PDF-1.4 sem fim", "cortado.pdf"),  # PDF incompleto
        (b"\xff\xd8\xff\xe0 jpeg quebrado", "quebrado.jpg"),
        (b"", "vazio.pdf"),
    ],
)
def test_tipo_real_do_arquivo(dono, conteudo, nome, db):
    v = novo_veiculo(dono)
    r = _enviar(dono, "veiculos", v["id"], "outro", conteudo, nome)
    assert r.status_code == 422, r.text
    assert db.scalar(select(Documento)) is None


def test_extensao_nao_importa_vale_o_conteudo(dono):
    v = novo_veiculo(dono)
    [doc] = _enviar(dono, "veiculos", v["id"], "vistoria", _png(), "vistoria.pdf").json()
    assert doc["formato"] == "png" and doc["nome_original"] == "vistoria.png"
    assert dono.get(doc["url"]).headers["content-type"] == "image/png"


def test_imagem_perde_os_metadados(dono, db):
    cliente_id = _cliente(dono)
    original = _jpg_com_gps()
    assert Image.open(io.BytesIO(original)).getexif()
    [doc] = _enviar(dono, "clientes", cliente_id, "cnh_rg", original, "cnh.jpeg").json()
    gravado = dono.get(doc["url"]).content
    assert not Image.open(io.BytesIO(gravado)).getexif()


def test_limite_de_tamanho(dono, db, monkeypatch):
    monkeypatch.setattr(obter_config(), "documento_tamanho_max_mb", 1)
    v = novo_veiculo(dono)
    grande = PDF[:-6] + b"0" * (1024 * 1024) + b"\n%%EOF\n"
    r = _enviar(dono, "veiculos", v["id"], "outro", grande)
    assert r.status_code == 413
    assert db.scalar(select(Documento)) is None


def test_tipo_do_documento_combina_com_o_cadastro(dono):
    v = novo_veiculo(dono)
    assert _enviar(dono, "veiculos", v["id"], "cnh_rg", PDF).status_code == 422
    cliente_id = _cliente(dono)
    assert _enviar(dono, "clientes", cliente_id, "crlv", PDF).status_code == 422
    assert _enviar(dono, "veiculos", 999, "crlv", PDF).status_code == 404


def test_excluir_apaga_arquivo_e_fica_no_historico(dono, db):
    v = novo_veiculo(dono)
    [doc] = _enviar(dono, "veiculos", v["id"], "crlv", PDF).json()
    arquivo = obter_config().documentos_dir / db.scalar(select(Documento.arquivo))
    assert arquivo.is_file()
    assert dono.delete(f"/documentos/{doc['id']}").status_code == 204
    assert not arquivo.exists()
    assert dono.get(doc["url"]).status_code == 404
    db.expire_all()
    acoes = db.scalars(
        select(AuditLog.acao).where(AuditLog.entidade == "documento").order_by(AuditLog.id)
    ).all()
    assert acoes == ["criou", "excluiu"]
    historico = dono.get(f"/veiculos/{v['id']}/historico").json()
    assert any(e["entidade"] == "documento" and e["acao"] == "excluiu" for e in historico)


def test_excluir_o_veiculo_apaga_os_documentos_dele(dono, db):
    """Antes, o ON DELETE CASCADE do banco tirava a linha e deixava o arquivo privado no disco
    (e a exclusão fora do histórico)."""
    v = novo_veiculo(dono, placa=None)
    _enviar(dono, "veiculos", v["id"], "crlv", PDF)
    _enviar(dono, "veiculos", v["id"], "vistoria", _png(), "vistoria.png")
    db.expire_all()
    arquivos = [obter_config().documentos_dir / a for a in db.scalars(select(Documento.arquivo))]
    assert len(arquivos) == 2 and all(a.is_file() for a in arquivos)
    assert dono.delete(f"/veiculos/{v['id']}").status_code == 204
    assert not any(a.exists() for a in arquivos)
    db.expire_all()
    assert db.scalars(select(Documento)).all() == []
    acoes = db.scalars(
        select(AuditLog.acao).where(AuditLog.entidade == "documento").order_by(AuditLog.id)
    ).all()
    assert acoes == ["criou", "criou", "excluiu", "excluiu"]


def test_descricao_com_caractere_de_controle(dono):
    v = novo_veiculo(dono, placa=None)
    r = dono.post(
        f"/veiculos/{v['id']}/documentos",
        params={"tipo": "outro", "descricao": "laudo\x00 cautelar"},
        files={"arquivo": ("doc.pdf", PDF, "application/pdf")},
    )
    assert r.status_code == 201 and r.json()[0]["descricao"] == "laudo cautelar"
