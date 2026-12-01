"""Revisão (QA) da frente de despesas, resultado, relatório do contador e metas: um teste por
defeito encontrado."""

import io
from datetime import UTC, datetime, timedelta

import pytest
from openpyxl import load_workbook
from PIL import Image
from sqlalchemy import select

from app import cobranca, tarefas
from app.despesas import somar_meses
from app.models import Comissao, Despesa, DespesaRecorrente, Perfil, RegraComissao
from app.tempo import hoje
from tests.conftest import SessionLocal, criar_usuario, nova_venda, novo_veiculo


def _categoria(api, nome: str) -> int:
    return next(c["id"] for c in api.get("/despesas/categorias").json() if c["nome"] == nome)


def test_mes_fora_da_faixa_responde_422_e_nao_500(dono, usuario_vendedor):
    """Ano 0001 ou 9999 estourava o calendário (± meses) com erro 500."""
    for caminho in (
        "/resultado?mes=0001-01",
        "/resultado?mes=9999-12",
        "/despesas?mes=0001-03",
        "/metas?mes=0001-01",
        "/relatorios/contador?mes=9999-12",
        "/relatorios/contador/abas?mes=0001-01",
    ):
        r = dono.get(caminho)
        assert r.status_code == 422, (caminho, r.text)
    assert (
        dono.put(f"/metas/{usuario_vendedor.id}/9999-12", json={"quantidade": 1}).status_code == 422
    )
    assert dono.post("/metas/copiar", json={"mes": "0001-01"}).status_code == 422
    energia = _categoria(dono, "Energia")
    for extra in (
        {"competencia": "0001-01"},
        {"vencimento": "0001-01-01"},
        {"data_pagamento": "1999-12-31"},
    ):
        r = dono.post(
            "/despesas", json={"categoria_id": energia, "descricao": "x", "valor": "1", **extra}
        )
        assert r.status_code == 422, (extra, r.text)
    criada = dono.post("/despesas", json={"categoria_id": energia, "descricao": "x", "valor": "1"})
    r = dono.patch(f"/despesas/{criada.json()['id']}", json={"vencimento": "9999-01-01"})
    assert r.status_code == 422
    r = dono.post(
        "/despesas/recorrentes",
        json={"categoria_id": energia, "descricao": "x", "valor": "1", "dia": 5, "fim": "9999-12"},
    )
    assert r.status_code == 422
    assert dono.get("/despesas?mes=2099-12").status_code == 200  # dentro da faixa continua


def test_relatorio_data_da_comissao_paga_no_fuso_da_loja(dono, usuario_vendedor):
    """Comissão paga às 22h30 (Piauí) saía no dia seguinte na planilha (data em UTC)."""
    moto = novo_veiculo(dono, placa="EEE5E55", valor_compra="10000")
    nova_venda(dono, moto["id"], valor="12000", vendedor_id=usuario_vendedor.id)
    dia = hoje()
    with SessionLocal() as db:
        comissao = db.scalar(select(Comissao))
        # 22h30 em Fortaleza (UTC−3) = 01h30 UTC do dia seguinte
        comissao.paga_em = datetime(dia.year, dia.month, dia.day, 1, 30, tzinfo=UTC) + timedelta(
            days=1
        )
        db.commit()
    r = dono.get("/relatorios/contador", params={"mes": dia.strftime("%Y-%m")})
    aba = load_workbook(io.BytesIO(r.content))["Comissões"]
    cabecalho = [c.value for c in aba[1]]
    paga_em = aba.cell(row=2, column=cabecalho.index("Paga em") + 1).value
    assert paga_em.date() == dia


def test_comissoes_por_vendedor_nao_juntam_homonimos(dono, usuario_vendedor):
    """Dois vendedores com o mesmo nome saíam somados numa linha só no resultado do mês."""
    outro = criar_usuario(
        Perfil.vendedor,
        email="outro-vendedor@teste.com",
        nome=usuario_vendedor.nome,
        comissao_regra=RegraComissao.valor_fixo,
        comissao_valor=100,
    )
    a = novo_veiculo(dono, placa="FFF6F66", valor_compra="10000")
    b = novo_veiculo(dono, placa="GGG7G77", valor_compra="10000")
    nova_venda(dono, a["id"], valor="12000", vendedor_id=usuario_vendedor.id)  # 10% de 2000
    nova_venda(dono, b["id"], valor="12000", vendedor_id=outro.id)
    linhas = dono.get("/resultado").json()["comissoes_por_vendedor"]
    assert sorted(linha["valor"] for linha in linhas) == ["100.00", "200.00"]


def test_agendador_gera_recorrentes_mesmo_com_falha_no_asaas(dono, monkeypatch):
    """Uma falha do Asaas no começo do ciclo deixava o aluguel do mês sem lançar."""
    mes = hoje().replace(day=1)
    with SessionLocal() as db:
        db.add(
            DespesaRecorrente(
                categoria_id=_categoria(dono, "Aluguel"),
                descricao="Aluguel",
                valor=2500,
                dia=5,
                inicio=mes,
            )
        )
        db.commit()

    def asaas_fora(_db):
        raise RuntimeError("Asaas fora do ar")

    monkeypatch.setattr(cobranca, "criar_carnes_pendentes", asaas_fora)
    with pytest.raises(RuntimeError):
        tarefas.ciclo(conciliar_agora=False)
    with SessionLocal() as db:
        geradas = db.scalars(select(Despesa)).all()
        assert [(d.descricao, d.competencia) for d in geradas] == [("Aluguel", mes)]
    # e o ciclo seguinte não duplica
    with pytest.raises(RuntimeError):
        tarefas.ciclo(conciliar_agora=False)
    with SessionLocal() as db:
        assert len(db.scalars(select(Despesa)).all()) == 1


@pytest.mark.filterwarnings("ignore::PIL.Image.DecompressionBombWarning")
def test_foto_gigante_do_comprovante_e_recusada(dono):
    """Um PNG pequeno em bytes mas com muitos megapixels estourava a memória ao abrir."""
    energia = _categoria(dono, "Energia")
    despesa = dono.post(
        "/despesas", json={"categoria_id": energia, "descricao": "Luz", "valor": "10"}
    ).json()
    saida = io.BytesIO()
    Image.new("1", (8000, 8000)).save(saida, "PNG")  # 64 MP, poucos KB
    assert len(saida.getvalue()) < 1024 * 1024
    r = dono.post(
        f"/despesas/{despesa['id']}/comprovante",
        files={"arquivo": ("foto.png", saida.getvalue(), "image/png")},
    )
    assert r.status_code == 422 and "grande demais" in r.json()["detail"]
    assert dono.get(f"/despesas/{despesa['id']}").json()["comprovante"] is False


def test_competencia_de_despesa_recorrente_nao_duplica(dono):
    """Mover a despesa gerada para um mês que a recorrente já gerou dá 409, não 500."""
    mes = hoje().replace(day=1)
    anterior = somar_meses(mes, -1)
    r = dono.post(
        "/despesas/recorrentes",
        json={
            "categoria_id": _categoria(dono, "Aluguel"),
            "descricao": "Aluguel",
            "valor": "1000",
            "dia": 5,
            "inicio": anterior.strftime("%Y-%m"),
        },
    )
    assert r.status_code == 201
    atual = dono.get(f"/despesas?mes={mes:%Y-%m}").json()["itens"][0]
    r = dono.patch(f"/despesas/{atual['id']}", json={"competencia": anterior.strftime("%Y-%m")})
    assert r.status_code == 409
