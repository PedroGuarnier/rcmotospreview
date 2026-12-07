"""Correções da revisão dos documentos da venda: importação do Word (números enormes, tabelas,
títulos, espaçamento), sugestões de campo nas lacunas, valores do termo de devolução,
entrega, crediário (CDC art. 52), garantia, recibo com troca e a 2ª via com o mesmo modelo."""

import time

from app import documentos_venda, importar_docx
from app import modelos_documento as biblioteca
from app.tempo import hoje
from tests.conftest import novo_veiculo
from tests.test_modelos_documento import NUMERACAO, URL, W, _criar, _docx, _p, _r
from tests.test_venda_nova import BIZ, asaas_falso, vender  # noqa: F401

# ---------- importação do Word


def test_numeracao_com_inicio_enorme_nao_trava_nem_enche_a_memoria():
    numeracao = (
        '<w:abstractNum w:abstractNumId="1"><w:lvl w:ilvl="0"><w:start w:val="2000000000"/>'
        '<w:numFmt w:val="lowerLetter"/><w:lvlText w:val="%1)"/></w:lvl></w:abstractNum>'
        '<w:abstractNum w:abstractNumId="2"><w:lvl w:ilvl="0"><w:start w:val="1"/>'
        '<w:numFmt w:val="upperRoman"/><w:lvlText w:val="%1 -"/></w:lvl></w:abstractNum>'
        '<w:num w:numId="1"><w:abstractNumId w:val="1"/></w:num>'
        '<w:num w:numId="2"><w:abstractNumId w:val="2"/>'
        '<w:lvlOverride w:ilvl="0"><w:startOverride w:val="999999999"/></w:lvlOverride></w:num>'
    )
    corpo = "".join(_p(_r(f"item {i}"), num=(1, 0)) for i in range(20))
    corpo += "".join(_p(_r(f"romano {i}"), num=(2, 0)) for i in range(3))
    inicio = time.monotonic()
    texto = importar_docx.importar(_docx(corpo, numeracao=numeracao), "x.docx").texto
    assert time.monotonic() - inicio < 2
    linhas = [x for x in texto.split("\n") if x]
    # fora da faixa, a numeração começa em 1
    assert linhas[0] == "a) item 0" and linhas[19] == "t) item 19"
    assert linhas[20] == "I - romano 0"
    assert max(len(x) for x in linhas) < 60
    # letra além de "zzz" e romano além de 9999 saem em algarismos
    assert importar_docx._letra(10_000) == "10000"
    assert importar_docx._romano(2_000_000_000) == "2000000000"


def test_nivel_de_lista_invalido_nao_derruba_a_importacao():
    corpo = (
        '<w:p><w:pPr><w:numPr><w:ilvl w:val="x"/><w:numId w:val="3"/></w:numPr></w:pPr>'
        + _r("Cláusula")
        + "</w:p>"
    )
    texto = importar_docx.importar(_docx(corpo, numeracao=NUMERACAO), "x.docx").texto
    assert texto == "1. Cláusula"


def test_tabela_aninhada_e_celula_em_controle_de_conteudo():
    interna = f"<w:tbl><w:tr><w:tc>{_p(_r('TEXTO DA TABELA INTERNA'))}</w:tc></w:tr></w:tbl>"
    corpo = f"<w:tbl><w:tr><w:tc>{_p(_r('Célula externa'))}{interna}{_p()}</w:tc></w:tr></w:tbl>"
    texto = importar_docx.importar(_docx(corpo), "x.docx").texto
    assert texto.count("TEXTO DA TABELA INTERNA") == 1
    # célula dentro de um controle de conteúdo (formulário): entra
    corpo = (
        _p(_r("Antes da tabela"))
        + "<w:tbl><w:tr><w:tc>"
        + _p(_r("Placa"))
        + "</w:tc><w:sdt><w:sdtContent><w:tc>"
        + _p(_r("ABC1D23"))
        + "</w:tc></w:sdtContent></w:sdt></w:tr></w:tbl>"
        + _p(_r("Depois da tabela"))
    )
    texto = importar_docx.importar(_docx(corpo), "x.docx").texto
    assert texto.split("\n") == ["Antes da tabela", "", "Placa\tABC1D23", "", "Depois da tabela"]


def test_titulo_em_negrito_segue_a_regra_da_impressao():
    """Só vira título (sem **) o que a impressão mostra como título; o resto do negrito fica."""
    corpo = "".join(
        _p(_r(t, negrito=True))
        for t in (
            "CONTRATO DE COMPRA E VENDA",
            "CLÁUSULA 1ª – DO OBJETO",
            "CLÁUSULA PRIMEIRA – DO OBJETO.",
            "DAS OBRIGAÇÕES DO COMPRADOR:",
        )
    ) + _p(_r("DO PREÇO", negrito=True), num=(3, 0))
    linhas = [
        x for x in importar_docx.importar(_docx(corpo, numeracao=NUMERACAO), "x").texto.split("\n")
    ]
    linhas = [x for x in linhas if x]
    assert linhas == [
        "CONTRATO DE COMPRA E VENDA",
        "**CLÁUSULA 1ª – DO OBJETO**",
        "**CLÁUSULA PRIMEIRA – DO OBJETO.**",
        "**DAS OBRIGAÇÕES DO COMPRADOR:**",
        "**1. DO PREÇO**",
    ]
    assert importar_docx.e_titulo("TERMO DE DEVOLUÇÃO / DISTRATO")
    assert not importar_docx.e_titulo("1. DO PREÇO")


def test_espacamento_do_estilo_vale_mesmo_com_tabela():
    """Documento sem parágrafo vazio e com a tabela das assinaturas: os parágrafos do corpo
    continuam separados e sobra espaço para assinar."""
    assinaturas = (
        "<w:tbl><w:tr><w:tc>"
        + _p(_r("______________________"))
        + _p(_r("VENDEDORA"))
        + "</w:tc><w:tc>"
        + _p(_r("______________________"))
        + _p(_r("COMPRADOR(A)"))
        + "</w:tc></w:tr></w:tbl>"
    )
    corpo = "".join(
        [
            _p(_r("CONTRATO", negrito=True)),
            _p(_r("Pelo presente instrumento, as partes:")),
            _p(_r("Cláusula um.")),
            _p(_r("Cláusula dois.")),
            _p(_r("Teresina/PI, ___ de ______ de 20___.")),
            assinaturas,
        ]
    )
    texto = importar_docx.importar(_docx(corpo), "x.docx").texto
    assert texto.split("\n") == [
        "CONTRATO",
        "",
        "Pelo presente instrumento, as partes:",
        "",
        "Cláusula um.",
        "",
        "Cláusula dois.",
        "",
        "Teresina/PI, ___ de ______ de 20___.",
        "",
        "",
        "______________________",
        "VENDEDORA",
        "",
        "",
        "______________________",
        "COMPRADOR(A)",
    ]


def test_xml_que_nao_e_utf8_e_recusado():
    xml = (
        f'<?xml version="1.0" encoding="UTF-16"?><!DOCTYPE d [<!ENTITY e "X">]>'
        f'<w:document xmlns:w="{W}"><w:body>{_p(_r("&e;"))}</w:body></w:document>'
    ).encode("utf-16-le")
    from io import BytesIO
    from zipfile import ZipFile

    buf = BytesIO()
    with ZipFile(buf, "w") as z:
        z.writestr("word/document.xml", xml)
    try:
        importar_docx.importar(buf.getvalue(), "x.docx")
    except importar_docx.ErroImportacao as exc:
        assert "Codificação" in str(exc)
    else:
        raise AssertionError("aceitou XML em UTF-16")


# ---------- sugestões de campo nas lacunas

CONTRATO_ADVOGADO = (
    "Pelo presente instrumento, **RC MOTOS LTDA**, inscrita no CNPJ sob o nº ________, com "
    "sede na [ENDEREÇO DA LOJA], e **[NOME DO COMPRADOR]**, brasileiro(a), [ESTADO CIVIL], "
    "[PROFISSÃO], RG nº ________, CPF nº <<CPF>>, residente à [ENDEREÇO DO COMPRADOR], "
    "telefone (___) _________, contratam:\n"
    "O veículo [MARCA/MODELO], ano de fabricação/modelo ____/____, cor [COR], placa "
    "XXX-0X00, chassi nº ________, com ________ km rodados.\n"
    "O preço é de R$ ________ (______________).\n"
    "O veículo é entregue nesta data, ___/___/______, às ____ horas.\n"
    "Garantia de motor pelo prazo de ____ (_____) dias, contados da entrega.\n"
    "Teresina/PI, ___ de ______________ de 20___.\n"
    "\n"
    "Testemunha 1: __________________\n"
    "Nome: fulano de tal\n"
    "CPF: ___.___.___-__\n"
)


def test_sugestoes_do_contrato_do_advogado_nao_chutam():
    achadas = [
        (x.trecho, x.campo) for x in biblioteca.analisar("contrato", CONTRATO_ADVOGADO).lacunas
    ]
    esperado = [
        ("________", "cnpj"),
        ("[ENDEREÇO DA LOJA]", "endereco_loja"),  # não é a razão social
        ("[NOME DO COMPRADOR]", "comprador"),
        ("[ESTADO CIVIL]", None),  # a pista não atravessa a vírgula
        ("[PROFISSÃO]", None),
        ("________", None),  # RG não é campo do sistema
        ("<<CPF>>", "cpf"),
        ("[ENDEREÇO DO COMPRADOR]", "endereco_comprador"),
        ("(___) _________", "telefone_comprador"),  # DDD e número: um campo só
        ("[MARCA/MODELO]", "veiculo"),
        ("____/____", None),  # ano de fabricação/modelo: não é {veiculo}/{veiculo}
        ("[COR]", "cor"),
        ("XXX-0X00", "placa"),  # a placa inteira
        ("________", "chassi"),
        ("________", "km"),
        ("R$ ________", "valor"),
        ("______________", "valor_extenso"),
        ("___/___/______", "data_venda"),
        ("____ horas", "hora_entrega"),  # a hora vence a palavra "data" de antes
        ("____", None),  # prazo de ____ dias: número, não a data da transferência
        ("_____", None),
        ("___ de ______________ de 20___", "data_venda"),
        # testemunha: nem o nome nem o CPF são do comprador
        ("__________________", None),
        ("fulano de tal", None),
        ("___.___.___-__", None),
    ]
    assert achadas == esperado
    lacuna = biblioteca.analisar("contrato", CONTRATO_ADVOGADO).lacunas[8]
    assert lacuna.antes.endswith("telefone ") and lacuna.depois.startswith(", contratam")
    assert CONTRATO_ADVOGADO.split("\n")[0][lacuna.coluna :].startswith("(___) ")


def test_analise_de_linha_longa_e_linear():
    for texto in ("abc " + "_" * 40_000, "abc " + "___ " * 10_000, "a/" + "__/" * 30_000):
        inicio = time.monotonic()
        biblioteca.analisar("contrato", texto)
        assert time.monotonic() - inicio < 1.5, texto[:10]


def test_previa_longa_responde_rapido(dono):
    inicio = time.monotonic()
    r = dono.post(f"{URL}/previa", json={"tipo": "contrato", "texto": "x " + "_" * 99_000})
    assert r.status_code == 200
    assert time.monotonic() - inicio < 3


# ---------- entrega, devolução e valores


def _cancelada(api, pagamentos, valor="14900.00", **devolucao):
    v = novo_veiculo(api)
    venda = vender(api, v["id"], pagamentos, valor=valor).json()
    corpo = {"motivo": "Desistência"}
    if devolucao:
        corpo["devolucao"] = devolucao
    r = api.post(f"/vendas/{venda['id']}/cancelar", json=corpo)
    assert r.status_code == 200, r.text
    return r.json()


def _devolucao(api, venda_id):
    return api.get(f"/vendas/{venda_id}/documentos/devolucao").json()["valores"]


def test_retencao_nao_informada_nao_vira_nenhum(dono):
    venda = _cancelada(dono, [{"tipo": "entrada", "valor": "14900", "meio": "pix"}])
    assert venda["valor_pago"] == "14900.00"
    url = f"/vendas/{venda['id']}/devolucao"
    # só a data, no cancelamento: nada de "nenhum" / "não se aplica"
    assert dono.put(url, json={"data_devolucao": hoje().isoformat()}).status_code == 200
    val = _devolucao(dono, venda["id"])
    assert val["valor_retido"] is None and val["motivo_retencao"] is None
    assert val["devolucao_valores"] is None
    # retido 0 informado: aí sim
    r = dono.put(
        url, json={"valor_devolvido": "14900", "valor_retido": "0", "forma_devolucao": "pix"}
    )
    assert r.status_code == 200, r.text
    val = _devolucao(dono, venda["id"])
    assert (val["valor_retido"], val["motivo_retencao"]) == ("nenhum", "não se aplica")
    assert val["devolucao_valores"].endswith("por Pix. A VENDEDORA não retém valor.")


def test_valores_da_devolucao_tem_de_fechar_com_o_pago(dono):
    venda = _cancelada(dono, [{"tipo": "entrada", "valor": "8000", "meio": "pix"}], valor="8000")
    url = f"/vendas/{venda['id']}/devolucao"
    # devolvido menor que o pago, retido em branco: R$ 4.000 sumiriam do papel
    r = dono.put(url, json={"valor_devolvido": "4000"})
    assert r.status_code == 422 and "não fecha" in r.json()["detail"]
    r = dono.put(
        url, json={"valor_devolvido": "1500", "valor_retido": "300", "motivo_retencao": "x"}
    )
    assert r.status_code == 422
    # retido maior que o pago: recusado sempre
    r = dono.put(
        url,
        json={"valor_retido": "50000", "motivo_retencao": "x", "confirmar_diferenca": True},
    )
    assert r.status_code == 422 and "passa do que o comprador pagou" in r.json()["detail"]
    # com a confirmação, grava; a retenção não informada fica para preencher
    r = dono.put(url, json={"valor_devolvido": "4000", "confirmar_diferenca": True})
    assert r.status_code == 200, r.text
    val = _devolucao(dono, venda["id"])
    assert val["valor_retido"] is None
    assert "Valor retido pela VENDEDORA e motivo: ____" in val["devolucao_valores"]
    # fechando a conta, sem confirmação
    r = dono.put(
        url,
        json={
            "valor_devolvido": "7500",
            "valor_retido": "500",
            "motivo_retencao": "revisão",
            "forma_devolucao": "dinheiro",
        },
    )
    assert r.status_code == 200, r.text
    assert _devolucao(dono, venda["id"])["forma_devolucao"] == "em dinheiro"


def test_devolucao_de_valor_zero_com_hora_e_data_do_termo(dono):
    venda = _cancelada(
        dono,
        [{"tipo": "troca", "valor": "5000", "troca": BIZ}, {"tipo": "entrada", "valor": "9900"}],
    )
    r = dono.put(
        f"/vendas/{venda['id']}/devolucao",
        json={
            "data_devolucao": hoje().isoformat(),
            "hora_devolucao": "01:05",
            "valor_devolvido": "0",
            "forma_devolucao": "pix",
            "confirmar_diferenca": True,
        },
    )
    assert r.status_code == 200, r.text
    assert r.json()["devolucao"]["hora_devolucao"] == "01:05:00"
    val = _devolucao(dono, venda["id"])
    assert val["hora_devolucao"] == "1h05"
    assert val["forma_devolucao"] is None  # sem valor, não há forma
    assert "A VENDEDORA não devolve valor ao(à) COMPRADOR(A)." in val["devolucao_valores"]
    assert "por não se aplica" not in val["devolucao_valores"]
    # o veículo da troca: a loja responde por ele entre o recebimento e a devolução
    assert "entre o recebimento e a devolução" in val["troca_devolvida"]
    modelo = dono.get(f"/vendas/{venda['id']}/documentos/devolucao").json()["modelo"]
    assert "no horário de {hora_devolucao}" in modelo and "({valor_extenso})" in modelo


def test_responsabilidade_indicacao_de_condutor_e_troca(dono):
    v = novo_veiculo(dono)
    venda = vender(
        dono,
        v["id"],
        [{"tipo": "troca", "valor": "3000", "troca": BIZ}, {"tipo": "entrada", "valor": "11900"}],
    ).json()
    doc = dono.get(f"/vendas/{venda['id']}/documentos/responsabilidade").json()
    assert "indicação de condutor" in doc["modelo"] and "CNH" in doc["modelo"]
    assert "no horário de {hora_entrega}" in doc["modelo"]
    assert "recebe o veículo da troca (Honda Biz 125" in doc["valores"]["troca_responsabilidade"]
    contrato = dono.get(f"/vendas/{venda['id']}/documentos/contrato").json()
    assert "entregue nesta data" not in contrato["modelo"]
    assert "até a entrega dele à VENDEDORA, em " in contrato["valores"]["troca"]
    # recibo com troca: dinheiro e veículo separados (quantia é dinheiro)
    recibo = dono.get(f"/vendas/{venda['id']}/documentos/recibo").json()["valores"]
    assert recibo["recebimento_recibo"].startswith("o valor de R$ 14.900,00")
    assert (
        "sendo R$ 11.900,00 em dinheiro e R$ 3.000,00 no veículo recebido na troca"
        in (recibo["recebimento_recibo"])
    )
    assert recibo["referente"].startswith("ao pagamento da compra")


def test_crediario_com_juros_e_garantia_so_por_km(dono, asaas_falso):  # noqa: F811
    r = dono.put(
        "/configuracoes/venda",
        json={"crediario_taxa_mes": "2.5", "garantia_dias": None, "garantia_km": 3000},
    )
    assert r.status_code == 200, r.text
    r = dono.put("/cobranca/encargos", json={"multa_percentual": "2", "juros_mes_percentual": "1"})
    assert r.status_code == 200, r.text
    v = novo_veiculo(dono)
    venda = vender(
        dono,
        v["id"],
        [
            {"tipo": "entrada", "valor": "6900"},
            {"tipo": "parcelado_loja", "valor": "8000", "numero_parcelas": 12},
        ],
    ).json()
    val = dono.get(f"/vendas/{venda['id']}/documentos/contrato").json()["valores"]
    assert val["taxa_juros_mes"] == "2,50% ao mês"
    assert val["taxa_juros_ano"] == "34,49% ao ano"
    parcela = next(p for p in venda["pagamentos"] if p["tipo"] == "parcelado_loja")
    assert val["total_parcelado"] == documentos_venda.moeda(
        documentos_venda.Decimal(parcela["valor_parcela"]) * 12
    )
    assert "com juros de 2,50% ao mês (34,49% ao ano)" in val["gravame"]
    assert f"total de {val['total_parcelado']}" in val["gravame"]
    # CDC art. 52: os encargos de atraso que o carnê manda ao Asaas
    assert (val["multa_atraso"], val["juros_atraso"]) == ("2,00%", "1,00% ao mês")
    assert (
        "Em atraso, a parcela tem multa de 2,00% e juros de mora de 1,00% ao mês."
        in (val["gravame"])
    )
    # garantia só por km: sem "até [data]"; com o km da entrega, até quanto no hodômetro
    assert val["garantia_clausula"].startswith("3.000 km rodados, contados da entrega")
    assert "até 21.500 km no hodômetro" in val["garantia_clausula"]
    assert val["garantia_ate"] is None
    # sem garantia: o contrato diz que não há, e não existe termo de garantia
    dono.put(
        "/configuracoes/venda",
        json={"crediario_taxa_mes": "2.5", "garantia_dias": None, "garantia_km": None},
    )
    val = dono.get(f"/vendas/{venda['id']}/documentos/contrato").json()
    assert val["valores"]["garantia_clausula"].startswith("Não há garantia contratual")
    assert "garantia" not in val["tipos"]
    assert dono.get(f"/vendas/{venda['id']}/documentos/garantia").status_code == 409
    assert dono.get(f"/vendas/{venda['id']}").json()["tem_garantia"] is False


def test_garantia_contada_da_entrega(dono):
    v = novo_veiculo(dono)
    venda = vender(dono, v["id"], [{"tipo": "entrada", "valor": "14900"}]).json()
    val = dono.get(f"/vendas/{venda['id']}/documentos/garantia").json()
    assert "{km_entrega}" in val["modelo"]
    fim = (hoje() + documentos_venda.timedelta(days=90)).strftime("%d/%m/%Y")
    assert val["valores"]["garantia_ate"] == fim
    assert f"(até {fim})" in val["valores"]["garantia_clausula"]


# ---------- a 2ª via sai com o mesmo modelo


def test_segunda_via_com_o_modelo_da_emissao(dono, gerente, financeiro, vendedor, usuario_vendedor):
    a = _criar(dono, nome="Advogado A", texto="CONTRATO A {comprador}", padrao=True).json()
    v = novo_veiculo(dono)
    venda = vender(vendedor, v["id"], [{"tipo": "entrada", "valor": "14900"}]).json()
    url = f"/vendas/{venda['id']}/documentos/contrato"
    # o vendedor registra e não acompanha a venda (07/12/2026): nem os documentos
    assert vendedor.get(url).status_code == 404
    doc = financeiro.get(url).json()
    assert doc["modelo_id"] == a["id"] and doc["emitido"] is None
    # o financeiro não escolhe modelo: não vê opções e não passa modelo_id
    assert doc["opcoes"] == []
    assert financeiro.get(f"{url}?provisorio=true").status_code == 403
    # imprimiu: fica registrado
    assert financeiro.post(f"{url}/emissao").status_code == 204
    # o gerente põe outro modelo em uso e edita o A
    b = _criar(gerente, nome="Advogado B", texto="CONTRATO B {comprador}", padrao=True).json()
    assert (
        gerente.put(f"{URL}/{a['id']}", json={"texto": "CONTRATO A2 {comprador}"}).status_code
        == 200
    )
    doc = financeiro.get(url).json()
    assert doc["modelo"] == "CONTRATO A {comprador}"  # o texto daquela via
    assert doc["usa_emitido"] is True and doc["difere_do_em_uso"] is True
    assert doc["em_uso_nome"] == "Advogado B"
    assert doc["emitido"]["modelo_nome"] == "Advogado A"
    # arquivado, continua dando a 2ª via (e aparece no seletor de quem escolhe)
    assert gerente.post(f"{URL}/{a['id']}/arquivar").status_code == 200
    doc = gerente.get(url).json()
    assert doc["modelo"] == "CONTRATO A {comprador}"
    assert a["id"] in [o["id"] for o in doc["opcoes"]]
    assert gerente.get(f"{url}?modelo_id={a['id']}").status_code == 200
    # modelo que saiu em documento não se exclui
    c = _criar(gerente, nome="Rascunho C", texto="CONTRATO C {comprador}").json()
    assert gerente.get(f"{url}?modelo_id={c['id']}").json()["modelo"].startswith("CONTRATO C")
    assert gerente.post(f"{url}/emissao?modelo_id={c['id']}").status_code == 204
    r = gerente.delete(f"{URL}/{c['id']}")
    assert r.status_code == 409 and "saiu em documento" in r.json()["detail"]
    lista = gerente.get(f"{URL}/tipos/contrato").json()["modelos"]
    assert next(m for m in lista if m["id"] == c["id"])["pode_excluir"] is False
    # o registro agora é o C (a última via)
    assert financeiro.get(url).json()["modelo"].startswith("CONTRATO C")
    assert b["padrao"] is True


def test_cartao_do_modelo_alterado_e_copia(dono):
    a = _criar(dono, nome="Original").json()
    assert a["texto_alterado_em"] is None
    usado = dono.post(f"{URL}/{a['id']}/padrao").json()
    assert usado["texto_alterado_em"] is None  # pôr em uso não é alterar o texto
    copia = dono.post(f"{URL}/{a['id']}/duplicar").json()
    assert copia["baseado_em_nome"] == "Original"
    editado = dono.put(f"{URL}/{a['id']}", json={"texto": "CONTRATO {comprador}"}).json()
    assert editado["texto_alterado_em"] is not None


def test_copia_do_provisorio_sem_a_faixa_continua_provisoria():
    texto = documentos_venda.MODELOS_PADRAO["responsabilidade"].split("\n", 1)[1]
    assert not texto.startswith(documentos_venda.AVISO_MODELO_PROVISORIO)
    assert biblioteca.e_provisorio(texto)
