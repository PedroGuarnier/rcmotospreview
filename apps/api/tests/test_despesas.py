"""Despesas da loja: permissões, categorias, lançamento, recorrência e comprovante privado."""

import io
from datetime import date, timedelta
from decimal import Decimal

import pytest
from PIL import Image
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError

from app import despesas
from app.config import obter_config
from app.models import AuditLog, Despesa, DespesaRecorrente
from app.tempo import hoje
from tests.conftest import SessionLocal

PDF = b"%PDF-1.4\n1 0 obj << /Type /Catalog >> endobj\ntrailer << /Root 1 0 R >>\n%%EOF\n"


def _mes(dia: date) -> str:
    return dia.strftime("%Y-%m")


def _categoria(api, nome: str) -> int:
    categorias = api.get("/despesas/categorias").json()
    return next(c["id"] for c in categorias if c["nome"] == nome)


def _despesa(api, **campos) -> dict:
    corpo = {"descricao": "Conta de energia", "valor": "487.33", **campos}
    corpo.setdefault("categoria_id", _categoria(api, "Energia"))
    r = api.post("/despesas", json=corpo)
    assert r.status_code == 201, r.text
    return r.json()


# ---------- permissões (pela API)


def test_permissoes_por_perfil(dono, gerente, financeiro, vendedor, anonimo):
    for perfil in (dono, financeiro):
        eu = perfil.get("/auth/eu").json()["permissoes"]
        assert {"despesas.ver", "despesas.editar", "relatorio.contador"} <= set(eu)
    assert "despesas.categorias" in dono.get("/auth/eu").json()["permissoes"]
    eu_gerente = set(gerente.get("/auth/eu").json()["permissoes"])
    assert "despesas.ver" in eu_gerente and "despesas.editar" not in eu_gerente
    eu_vendedor = set(vendedor.get("/auth/eu").json()["permissoes"])
    assert not {p for p in eu_vendedor if p.startswith(("despesas", "relatorio"))}

    criada = _despesa(financeiro)  # financeiro lança
    assert gerente.get("/despesas").status_code == 200  # gerente vê
    assert gerente.post("/despesas", json={}).status_code == 403
    assert gerente.patch(f"/despesas/{criada['id']}", json={"valor": "1"}).status_code == 403
    assert gerente.delete(f"/despesas/{criada['id']}").status_code == 403
    assert gerente.post("/despesas/recorrentes", json={}).status_code == 403
    for caminho in ("/despesas", "/despesas/categorias", "/despesas/recorrentes"):
        assert vendedor.get(caminho).status_code == 403  # vendedor não vê
        assert anonimo.get(caminho).status_code == 401
    assert vendedor.get(f"/despesas/{criada['id']}").status_code == 403
    # categorias: só o dono
    assert financeiro.post("/despesas/categorias", json={"nome": "Café"}).status_code == 403
    assert dono.post("/despesas/categorias", json={"nome": "Café"}).status_code == 201


# ---------- categorias


def test_categorias_padrao_editaveis_pelo_dono(dono):
    nomes = [c["nome"] for c in dono.get("/despesas/categorias").json()]
    assert nomes == despesas.CATEGORIAS_PADRAO
    marketing = _categoria(dono, "Marketing")
    r = dono.patch(f"/despesas/categorias/{marketing}", json={"nome": "Marketing e anúncios"})
    assert r.status_code == 200 and r.json()["nome"] == "Marketing e anúncios"
    assert dono.post("/despesas/categorias", json={"nome": "aluguel"}).status_code == 409

    # Em uso: não apaga, desativa (e some do lançamento)
    _despesa(dono, categoria_id=marketing, descricao="Impulsionamento")
    assert dono.delete(f"/despesas/categorias/{marketing}").status_code == 409
    assert dono.patch(f"/despesas/categorias/{marketing}", json={"ativa": False}).status_code == 200
    r = dono.post("/despesas", json={"categoria_id": marketing, "descricao": "x", "valor": "1"})
    assert r.status_code == 422 and "desativada" in r.json()["detail"]
    agua = _categoria(dono, "Água")
    assert dono.delete(f"/despesas/categorias/{agua}").status_code == 204


# ---------- lançamento e totais


def test_lancar_editar_e_totais(dono, financeiro, db):
    dia = hoje()
    mes = _mes(dia)
    aluguel = _categoria(dono, "Aluguel")
    paga = _despesa(
        financeiro,
        categoria_id=aluguel,
        descricao="Aluguel da loja",
        valor="3500.00",
        data_pagamento=dia.isoformat(),
        forma="pix",
    )
    assert paga["competencia"] == mes and paga["paga"] is True
    a_pagar = _despesa(
        financeiro, vencimento=(dia - timedelta(days=1)).isoformat(), competencia=mes
    )
    assert a_pagar["paga"] is False and a_pagar["vencida"] is True
    # competência informada explicitamente (outro mês) não entra no mês
    _despesa(financeiro, valor="100.00", competencia=_mes(despesas.somar_meses(dia, 1)))

    r = financeiro.get(f"/despesas?mes={mes}").json()
    assert (r["total"], r["pago"], r["a_pagar"], r["vencido"]) == (
        "3987.33",
        "3500.00",
        "487.33",
        "487.33",
    )
    assert [(t["categoria"]["nome"], t["total"]) for t in r["por_categoria"]] == [
        ("Aluguel", "3500.00"),
        ("Energia", "487.33"),
    ]
    assert r["itens"][0]["id"] == a_pagar["id"]  # a pagar primeiro
    assert len(r["por_mes"]) == 6 and r["por_mes"][-1] == {
        "mes": mes,
        "total": "3987.33",
        "por_categoria": {str(aluguel): "3500.00", str(a_pagar["categoria"]["id"]): "487.33"},
    }
    filtrado = financeiro.get(f"/despesas?mes={mes}&categoria_id={aluguel}").json()
    assert [i["id"] for i in filtrado["itens"]] == [paga["id"]] and filtrado["total"] == "3500.00"

    # pagar, desfazer o pagamento e validações
    r = financeiro.patch(f"/despesas/{a_pagar['id']}", json={"data_pagamento": dia.isoformat()})
    assert r.json()["paga"] is True and r.json()["vencida"] is False
    r = financeiro.patch(f"/despesas/{a_pagar['id']}", json={"data_pagamento": None})
    assert r.json()["paga"] is False
    futuro = (dia + timedelta(days=1)).isoformat()
    assert (
        financeiro.patch(f"/despesas/{a_pagar['id']}", json={"data_pagamento": futuro}).status_code
        == 422
    )
    for invalido in (
        {"valor": "0"},
        {"valor": "-5"},
        {"descricao": ""},
        {"competencia": "2026-13"},
    ):
        corpo = {"categoria_id": aluguel, "descricao": "x", "valor": "10", **invalido}
        assert financeiro.post("/despesas", json=corpo).status_code == 422, invalido

    # audit log automático
    assert db.scalar(select(func.count(AuditLog.id)).where(AuditLog.entidade == "despesa")) >= 4
    assert financeiro.delete(f"/despesas/{paga['id']}").status_code == 204
    assert financeiro.get(f"/despesas/{paga['id']}").status_code == 404


# ---------- recorrência


def _recorrente(api, **campos) -> dict:
    corpo = {
        "categoria_id": _categoria(api, "Aluguel"),
        "descricao": "Aluguel da loja",
        "valor": "3500.00",
        "dia": 5,
        **campos,
    }
    r = api.post("/despesas/recorrentes", json=corpo)
    assert r.status_code == 201, r.text
    return r.json()


def _geradas(db, recorrente_id: int) -> list[date]:
    db.expire_all()
    return list(
        db.scalars(
            select(Despesa.competencia)
            .where(Despesa.recorrente_id == recorrente_id)
            .order_by(Despesa.competencia)
        )
    )


def test_recorrente_gera_cada_competencia_uma_vez(dono, db):
    mes_atual = despesas.primeiro_dia(hoje())
    inicio = despesas.somar_meses(mes_atual, -2)
    rec = _recorrente(dono, inicio=_mes(inicio))
    # ao criar, já gera as competências que começaram (inclusive a deste mês)
    assert _geradas(db, rec["id"]) == [inicio, despesas.somar_meses(inicio, 1), mes_atual]
    assert rec["gerada_ate"] == _mes(mes_atual)
    assert rec["proxima"] == _mes(despesas.somar_meses(mes_atual, 1))
    gerada = db.scalar(
        select(Despesa).where(Despesa.recorrente_id == rec["id"], Despesa.competencia == mes_atual)
    )
    assert gerada.vencimento == mes_atual.replace(day=5) and gerada.data_pagamento is None

    # agendador rodando de novo (e de novo) no mesmo mês: nada novo
    with SessionLocal() as s:
        assert despesas.gerar_recorrentes(s, hoje()) == []
        assert despesas.gerar_recorrentes(s, hoje()) == []
    # datas simuladas: dois meses à frente gera as duas competências, uma vez só
    adiante = despesas.somar_meses(mes_atual, 2) + timedelta(days=10)
    with SessionLocal() as s:
        assert len(despesas.simular(s, adiante)) == 2  # simulação não grava
    assert len(_geradas(db, rec["id"])) == 3
    with SessionLocal() as s:
        assert len(despesas.gerar_recorrentes(s, adiante)) == 2
        assert despesas.gerar_recorrentes(s, adiante) == []
    assert len(_geradas(db, rec["id"])) == 5

    # despesa gerada apagada não volta
    dono.delete(f"/despesas/{gerada.id}")
    with SessionLocal() as s:
        assert despesas.gerar_recorrentes(s, adiante) == []
    assert mes_atual not in _geradas(db, rec["id"])


def test_recorrente_dia_31_fim_pausa_e_retomada(dono, db):
    mes_atual = despesas.primeiro_dia(hoje())
    rec = _recorrente(dono, dia=31, fim=_mes(despesas.somar_meses(mes_atual, 3)))
    fevereiro = date(mes_atual.year + 1, 2, 1)
    assert despesas.dia_no_mes(fevereiro, 31) == date(fevereiro.year, 2, 28)

    # pausa: não gera; retomada não cobre o período pausado
    r = dono.patch(f"/despesas/recorrentes/{rec['id']}", json={"ativa": False})
    assert r.json()["proxima"] is None
    with SessionLocal() as s:
        assert despesas.gerar_recorrentes(s, despesas.somar_meses(mes_atual, 2)) == []
    r = dono.patch(f"/despesas/recorrentes/{rec['id']}", json={"ativa": True, "valor": "3600"})
    assert r.status_code == 200 and r.json()["valor"] == "3600.00"
    assert r.json()["proxima"] == _mes(despesas.somar_meses(mes_atual, 1))

    # fim: para depois do último mês
    with SessionLocal() as s:
        assert len(despesas.gerar_recorrentes(s, despesas.somar_meses(mes_atual, 12))) == 3
    assert _geradas(db, rec["id"])[-1] == despesas.somar_meses(mes_atual, 3)
    assert dono.get("/despesas/recorrentes").json()[0]["proxima"] is None

    # validações
    erro = dono.post(
        "/despesas/recorrentes",
        json={"categoria_id": rec["categoria"]["id"], "descricao": "x", "valor": "1", "dia": 32},
    )
    assert erro.status_code == 422
    fim_antes = {
        "categoria_id": rec["categoria"]["id"],
        "descricao": "x",
        "valor": "1",
        "dia": 1,
        "fim": _mes(despesas.somar_meses(mes_atual, -1)),
    }
    assert dono.post("/despesas/recorrentes", json=fim_antes).status_code == 422
    muito_antigo = _mes(despesas.somar_meses(mes_atual, -13))
    r = dono.post(
        "/despesas/recorrentes",
        json={
            "categoria_id": rec["categoria"]["id"],
            "descricao": "x",
            "valor": "1",
            "dia": 1,
            "inicio": muito_antigo,
        },
    )
    assert r.status_code == 422

    # excluir a recorrente mantém as despesas já geradas
    assert dono.delete(f"/despesas/recorrentes/{rec['id']}").status_code == 204
    db.expire_all()
    assert db.get(DespesaRecorrente, rec["id"]) is None
    assert db.scalar(select(func.count(Despesa.id))) == 4


def test_chave_unica_impede_duplicar_competencia(dono, db):
    rec = _recorrente(dono)
    mes_atual = despesas.primeiro_dia(hoje())
    duplicada = Despesa(
        categoria_id=rec["categoria"]["id"],
        descricao="dup",
        valor=Decimal("1"),
        competencia=mes_atual,
        recorrente_id=rec["id"],
    )
    db.add(duplicada)
    with pytest.raises(IntegrityError, match="uq_despesas_recorrente_competencia"):
        db.commit()
    db.rollback()


# ---------- comprovante privado


def _foto_com_metadados() -> bytes:
    img = Image.new("RGB", (40, 30), "yellow")
    exif = Image.Exif()
    exif[0x010F] = "Celular do Dono"  # fabricante (no celular viria também o GPS)
    saida = io.BytesIO()
    img.save(saida, "JPEG", exif=exif)
    return saida.getvalue()


def test_comprovante_privado(dono, gerente, financeiro, vendedor, anonimo):
    criada = _despesa(financeiro)
    caminho = f"/despesas/{criada['id']}/comprovante"
    r = financeiro.post(caminho, files={"arquivo": ("conta luz.pdf", PDF, "application/pdf")})
    assert r.status_code == 200, r.text
    assert r.json()["comprovante"] is True and r.json()["comprovante_nome"] == "conta luz.pdf"

    # só com login e permissão
    for quem in (dono, gerente, financeiro):
        baixado = quem.get(caminho)
        assert baixado.status_code == 200 and baixado.content == PDF
        assert baixado.headers["content-type"] == "application/pdf"
        assert baixado.headers["content-disposition"].startswith("attachment")
        assert "no-store" in baixado.headers["cache-control"]
    assert vendedor.get(caminho).status_code == 403
    assert anonimo.get(caminho).status_code == 401
    assert gerente.post(caminho, files={"arquivo": ("x.pdf", PDF)}).status_code == 403

    # gravado fora da pasta pública: a rota sem login /arquivos não alcança
    cfg = obter_config()
    with SessionLocal() as s:
        relativo = s.get(Despesa, criada["id"]).comprovante_arquivo
    arquivo = (cfg.comprovantes_dir / relativo).resolve()
    assert arquivo.is_file()
    assert not arquivo.is_relative_to(cfg.uploads_dir.resolve())
    assert anonimo.get(f"/arquivos/{relativo}").status_code == 404
    assert dono.get(f"/arquivos/{relativo}").status_code == 404

    # foto: vira JPEG sem metadados; a anterior é apagada
    r = financeiro.post(caminho, files={"arquivo": ("foto.jpg", _foto_com_metadados())})
    assert r.status_code == 200
    assert not arquivo.exists()
    foto = Image.open(io.BytesIO(dono.get(caminho).content))
    assert foto.format == "JPEG" and len(foto.getexif()) == 0

    # arquivo que não é comprovante
    r = financeiro.post(caminho, files={"arquivo": ("x.html", b"<script>alert(1)</script>")})
    assert r.status_code == 422

    # remover o comprovante e apagar a despesa levam o arquivo junto
    with SessionLocal() as s:
        relativo = s.get(Despesa, criada["id"]).comprovante_arquivo
    assert financeiro.delete(caminho).json()["comprovante"] is False
    assert not (cfg.comprovantes_dir / relativo).exists()
    assert financeiro.get(caminho).status_code == 404
    financeiro.post(caminho, files={"arquivo": ("c.pdf", PDF)})
    with SessionLocal() as s:
        relativo = s.get(Despesa, criada["id"]).comprovante_arquivo
    financeiro.delete(f"/despesas/{criada['id']}")
    assert not (cfg.comprovantes_dir / relativo).exists()


def test_pasta_privada_nao_pode_ficar_dentro_da_publica(monkeypatch):
    cfg = obter_config()
    monkeypatch.setattr(cfg, "comprovantes_dir", cfg.uploads_dir / "comprovantes")
    with pytest.raises(RuntimeError, match="UPLOADS_DIR"):
        despesas.conferir_pasta_privada()
