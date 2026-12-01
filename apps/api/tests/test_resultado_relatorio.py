"""Resultado (lucro real) do mês e relatório mensal do contador (.xlsx e .csv)."""

import csv
import io
from datetime import date, datetime

from openpyxl import load_workbook

from app.despesas import somar_meses
from app.models import Perfil
from app.tempo import hoje
from tests.conftest import cliente_logado, criar_usuario, nova_venda, novo_veiculo


def _categoria(api, nome: str) -> int:
    return next(c["id"] for c in api.get("/despesas/categorias").json() if c["nome"] == nome)


def _cenario(dono, usuario_vendedor) -> dict:
    """Mês atual: 2 vendas (uma com comissão de 10% do lucro), 1 cancelada, 2 despesas.
    Mês anterior: 1 venda e 1 despesa. Alíquota do imposto: 6,5%. Valores com centavos."""
    dia = hoje()
    mes = dia.replace(day=1)
    anterior = somar_meses(mes, -1)
    dono.put("/configuracoes", json={"imposto_margem_aliquota": "6.5"})

    moto = novo_veiculo(dono, placa="AAA1A11", valor_compra="11500.00")
    dono.post(
        f"/veiculos/{moto['id']}/custos",
        json={"tipo": "manutencao", "descricao": "Revisão", "valor": "230.45"},
    )
    # lucro 3269,54; imposto 6,5% de 3499,99 = 227,50; comissão 10% = 326,95
    nova_venda(dono, moto["id"], valor="14999.99", vendedor_id=usuario_vendedor.id)
    carro = novo_veiculo(
        dono, tipo="carro", marca="Fiat", modelo="Uno", placa="BBB2B22", valor_compra="24000"
    )
    # lucro 6000,10; imposto 390,01; o dono não tem regra de comissão
    nova_venda(dono, carro["id"], valor="30000.10", cliente_novo={"nome": "=CMD()"})
    cancelada = novo_veiculo(dono, placa="CCC3C33")
    venda = nova_venda(dono, cancelada["id"], valor="99999")
    dono.post(f"/vendas/{venda['id']}/cancelar", json={"motivo": "desistiu"})
    # mês anterior: lucro 1500; imposto 97,50; comissão 150
    antiga = novo_veiculo(dono, placa="DDD4D44", valor_compra="11500")
    nova_venda(
        dono,
        antiga["id"],
        valor="13000",
        vendedor_id=usuario_vendedor.id,
        data_venda=anterior.isoformat(),
    )

    aluguel, energia = _categoria(dono, "Aluguel"), _categoria(dono, "Energia")
    for corpo in (
        {
            "categoria_id": aluguel,
            "descricao": "Aluguel",
            "valor": "3500.00",
            "data_pagamento": dia.isoformat(),
        },
        {"categoria_id": energia, "descricao": '=HYPERLINK("x")', "valor": "487.33"},
        {
            "categoria_id": energia,
            "descricao": "Luz",
            "valor": "1234.56",
            "competencia": anterior.strftime("%Y-%m"),
        },
        {
            "categoria_id": energia,
            "descricao": "Futura",
            "valor": "100",
            "competencia": somar_meses(mes, 1).strftime("%Y-%m"),
        },
    ):
        corpo.setdefault("competencia", mes.strftime("%Y-%m"))
        assert dono.post("/despesas", json=corpo).status_code == 201
    dono.post("/aportes", json={"descricao": "Capital de giro", "valor": "2000"})
    return {"mes": mes, "anterior": anterior}


def test_resultado_do_mes_em_centavos(dono, gerente, financeiro, vendedor, usuario_vendedor):
    c = _cenario(dono, usuario_vendedor)
    r = gerente.get("/resultado")
    assert r.status_code == 200, r.text
    dados = r.json()
    assert dados["atual"] == {
        "mes": c["mes"].strftime("%Y-%m"),
        "vendas": 2,
        "faturamento": "45000.09",
        "lucro_bruto": "9269.64",
        "imposto": "617.51",
        "comissoes": "326.95",
        "despesas": "3987.33",
        "resultado": "4337.85",  # 9269,64 − 617,51 − 326,95 − 3987,33
    }
    assert dados["anterior"] == {
        "mes": c["anterior"].strftime("%Y-%m"),
        "vendas": 1,
        "faturamento": "13000.00",
        "lucro_bruto": "1500.00",
        "imposto": "97.50",
        "comissoes": "150.00",
        "despesas": "1234.56",
        "resultado": "17.94",
    }
    assert len(dados["serie"]) == 6 and dados["serie"][-1] == dados["atual"]
    assert dados["serie"][0]["resultado"] == "0.00"
    assert dados["despesas_por_categoria"] == [
        {"nome": "Aluguel", "valor": "3500.00"},
        {"nome": "Energia", "valor": "487.33"},
    ]
    assert dados["despesas_a_pagar"] == "487.33"
    assert dados["comissoes_por_vendedor"] == [{"nome": "Vendedor", "valor": "326.95"}]

    # mês escolhido
    r = dono.get(f"/resultado?mes={c['anterior']:%Y-%m}&meses=3").json()
    assert r["atual"]["resultado"] == "17.94" and len(r["serie"]) == 3

    # só quem vê custos e despesas (dono e gerente)
    assert financeiro.get("/resultado").status_code == 403
    assert vendedor.get("/resultado").status_code == 403


def _baixar(api, mes: date, **params):
    r = api.get("/relatorios/contador", params={"mes": mes.strftime("%Y-%m"), **params})
    assert r.status_code == 200, r.text
    return r


def test_relatorio_xlsx_do_contador(dono, financeiro, usuario_vendedor):
    c = _cenario(dono, usuario_vendedor)
    r = _baixar(dono, c["mes"])
    assert r.headers["content-type"].startswith(
        "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
    )
    assert r.headers["content-disposition"] == (
        f'attachment; filename="rcmotos-{c["mes"]:%Y-%m}.xlsx"'
    )
    livro = load_workbook(io.BytesIO(r.content))
    assert livro.sheetnames == [
        "Resumo",
        "Vendas",
        "Custos dos veículos",
        "Despesas",
        "Comissões",
        "Recebimentos",
        "Aportes",
    ]

    resumo = {
        linha[0]: linha[1] for linha in livro["Resumo"].iter_rows(min_row=2, values_only=True)
    }
    assert resumo["Vendas (quantidade)"] == 2
    assert resumo["Faturamento"] == 45000.09
    assert resumo["Lucro bruto das vendas"] == 9269.64
    assert resumo["Imposto estimado sobre a margem"] == 617.51
    assert resumo["Comissões"] == 326.95
    assert resumo["Despesas da loja"] == 3987.33
    assert resumo["Resultado do mês"] == 4337.85
    assert resumo["   Despesas: Aluguel"] == 3500
    assert resumo["Aportes do dono no mês"] == 2000

    vendas = livro["Vendas"]
    cabecalho = [celula.value for celula in vendas[1]]
    assert cabecalho[:3] == ["Nº da venda", "Data", "Veículo"]
    linhas = list(vendas.iter_rows(min_row=2, values_only=True))
    assert len(linhas) == 3  # 2 vendas + total (a cancelada e a do mês anterior ficam fora)
    moto = dict(zip(cabecalho, linhas[0], strict=True))
    assert isinstance(moto["Data"], datetime) and moto["Data"].date() == hoje()
    assert moto["Valor da venda"] == 14999.99
    assert moto["Custos do veículo"] == 230.45
    assert moto["Lucro bruto"] == 3269.54
    assert moto["Imposto estimado"] == 227.5
    assert moto["Comissão"] == 326.95
    assert moto["Placa"] == "AAA-1A11"
    carro = dict(zip(cabecalho, linhas[1], strict=True))
    assert carro["Comprador"] == "=CMD()"  # texto, nunca fórmula
    assert vendas.cell(row=3, column=cabecalho.index("Comprador") + 1).data_type == "s"
    total = dict(zip(cabecalho, linhas[2], strict=True))
    assert total["Nº da venda"] == "Total" and total["Valor da venda"] == 45000.09
    # formatos: dinheiro em R$ e data DD/MM/AAAA
    celula_valor = vendas.cell(row=2, column=cabecalho.index("Valor da venda") + 1)
    assert "R$" in celula_valor.number_format
    assert vendas.cell(row=2, column=2).number_format == "DD/MM/YYYY"

    custos = list(livro["Custos dos veículos"].iter_rows(min_row=2, values_only=True))
    assert custos[0][1:] == ("Honda CG 160 Fan 2022", "AAA-1A11", "Manutenção", "Revisão", 230.45)

    despesas = list(livro["Despesas"].iter_rows(min_row=2, values_only=True))
    assert [d[2] for d in despesas[:-1]] == ["Aluguel", '=HYPERLINK("x")']
    assert livro["Despesas"].cell(row=3, column=3).data_type == "s"
    assert despesas[0][7] == "Paga" and despesas[1][7] == "A pagar"
    assert despesas[-1][6] == 3987.33

    comissoes = list(livro["Comissões"].iter_rows(min_row=2, values_only=True))
    assert comissoes[0][2] == "Vendedor" and comissoes[0][6] == 326.95

    aportes = list(livro["Aportes"].iter_rows(min_row=2, values_only=True))
    assert aportes[0][1:3] == ("Capital de giro", 2000)

    # o financeiro (sem acesso aos aportes) recebe a planilha sem a aba de aportes
    sem_aportes = load_workbook(io.BytesIO(_baixar(financeiro, c["mes"]).content))
    assert "Aportes" not in sem_aportes.sheetnames
    linhas_resumo = [linha[0] for linha in sem_aportes["Resumo"].iter_rows(values_only=True)]
    assert "Aportes do dono no mês" not in linhas_resumo


def test_relatorio_csv_por_aba_e_permissoes(dono, gerente, vendedor, usuario_vendedor, anonimo):
    c = _cenario(dono, usuario_vendedor)
    r = _baixar(dono, c["mes"], formato="csv", aba="despesas")
    assert r.headers["content-disposition"] == (
        f'attachment; filename="rcmotos-{c["mes"]:%Y-%m}-despesas.csv"'
    )
    assert r.content.startswith("﻿".encode())  # BOM: o Excel abre com acento certo
    linhas = list(csv.reader(io.StringIO(r.content.decode("utf-8-sig")), delimiter=";"))
    assert linhas[0][:3] == ["Competência", "Categoria", "Descrição"]
    assert linhas[1][4] == hoje().strftime("%d/%m/%Y")  # data de pagamento DD/MM/AAAA
    assert linhas[1][6] == "3500,00" and linhas[2][6] == "487,33"  # vírgula decimal
    assert linhas[2][2] == '\'=HYPERLINK("x")'  # nunca vira fórmula
    assert len(linhas) == 3  # sem linha de total no .csv

    abas = dono.get(f"/relatorios/contador/abas?mes={c['mes']:%Y-%m}").json()
    assert abas["arquivo"] == f"rcmotos-{c['mes']:%Y-%m}.xlsx"
    assert {a["slug"]: a["linhas"] for a in abas["abas"]}["vendas"] == 2
    assert (
        dono.get("/relatorios/contador", params={"formato": "csv", "aba": "nada"}).status_code
        == 404
    )
    assert dono.get("/relatorios/contador", params={"mes": "2026-13"}).status_code == 422

    # aportes por csv: só quem tem acesso
    financeiro = cliente_logado(criar_usuario(Perfil.financeiro, "fin2@teste.com"))
    assert (
        financeiro.get(
            "/relatorios/contador", params={"formato": "csv", "aba": "aportes"}
        ).status_code
        == 404
    )
    assert (
        dono.get("/relatorios/contador", params={"formato": "csv", "aba": "aportes"}).status_code
        == 200
    )

    for sem_acesso in (gerente, vendedor):
        assert sem_acesso.get("/relatorios/contador").status_code == 403
        assert sem_acesso.get("/relatorios/contador/abas").status_code == 403
    assert anonimo.get("/relatorios/contador").status_code == 401
