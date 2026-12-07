"""Biblioteca de modelos de documentos (o texto do advogado, com "rotatividade"), importação do
Word, termo de responsabilidade (data e hora da entrega) e termo de devolução (venda cancelada).

A migração dos modelos salvos roda o Alembic de verdade num banco próprio, criado e apagado no
teste (`<banco de teste>_migracao`); nada disso toca o banco dos outros testes.
"""

import os
import subprocess
import sys
import zipfile
from datetime import timedelta
from io import BytesIO
from pathlib import Path

import pytest
from sqlalchemy import create_engine, inspect, select, text
from sqlalchemy.engine import make_url
from sqlalchemy.exc import IntegrityError, OperationalError, ProgrammingError

from app import documentos_venda, importar_docx
from app import modelos_documento as biblioteca
from app.models import AuditLog, ModeloDocumento, Perfil, TipoModelo
from app.tempo import agora, hoje
from tests.conftest import cliente_logado, criar_usuario, novo_veiculo
from tests.test_venda_nova import BIZ, asaas_falso, vender  # noqa: F401

URL = "/configuracoes/modelos"
API = Path(__file__).parent.parent


def _criar(api, tipo="contrato", nome="Advogado — dez/2026", texto=None, **extra):
    corpo = {
        "tipo": tipo,
        "nome": nome,
        "texto": texto or "CONTRATO\n**1. OBJETO.** {comprador} compra {veiculo}, placa {placa}.",
        **extra,
    }
    return api.post(URL, json=corpo)


# ---------- migração: modelos salvos antes da biblioteca


def _alembic(url: str, *args: str) -> None:
    env = {**os.environ, "DATABASE_URL": url}
    r = subprocess.run(
        [sys.executable, "-m", "alembic", *args],
        cwd=API,
        env=env,
        capture_output=True,
        text=True,
        timeout=300,
    )
    assert r.returncode == 0, r.stderr[-3000:]


def test_migracao_leva_os_modelos_salvos_para_a_biblioteca():
    base = make_url(os.environ["DATABASE_URL"])
    nome = f"{base.database}_migracao"
    admin = create_engine(base.set(database="postgres"), isolation_level="AUTOCOMMIT")
    try:
        with admin.connect() as con:
            con.execute(text(f'DROP DATABASE IF EXISTS "{nome}"'))
            con.execute(text(f'CREATE DATABASE "{nome}"'))
    except (OperationalError, ProgrammingError) as exc:  # sem permissão para criar banco
        pytest.skip(f"não foi possível criar o banco da migração: {exc}")
    url = base.set(database=nome).render_as_string(hide_password=False)
    motor = create_engine(url)
    try:
        _alembic(url, "upgrade", "0012")
        with motor.begin() as con:
            con.execute(
                text(
                    "INSERT INTO configuracao_venda (id, crediario_taxa_mes, garantia_dias, "
                    "contrato_modelo, recibo_modelo, garantia_modelo) "
                    "VALUES (1, 0, 90, :contrato, '   ', NULL)"
                ),
                {"contrato": "CONTRATO DO ADVOGADO\n{comprador} compra {veiculo}."},
            )
            con.execute(
                text("INSERT INTO configuracao_linha (id, notificacao_modelo) VALUES (1, :t)"),
                {"t": "NOTIFICAÇÃO\n{comprador}, transfira até {prazo}."},
            )
        _alembic(url, "upgrade", "head")
        with motor.connect() as con:
            linhas = con.execute(
                text(
                    "SELECT tipo, nome, texto, padrao, arquivado, origem, foi_padrao_em "
                    "FROM modelos_documento ORDER BY tipo"
                )
            ).all()
            colunas_venda = {c["name"] for c in inspect(con).get_columns("configuracao_venda")}
            colunas_linha = {c["name"] for c in inspect(con).get_columns("configuracao_linha")}
            colunas_vendas = {c["name"] for c in inspect(con).get_columns("vendas")}
        # só o que tinha texto vira modelo; em branco continua no provisório
        assert [(x.tipo, x.padrao, x.arquivado, x.origem) for x in linhas] == [
            ("contrato", True, False, "escrito"),
            ("notificacao", True, False, "escrito"),
        ]
        assert all(x.nome == biblioteca.NOME_MIGRADO for x in linhas)
        assert all(x.foi_padrao_em is not None for x in linhas)  # já saiu em documento
        assert linhas[0].texto.startswith("CONTRATO DO ADVOGADO")
        assert linhas[1].texto.startswith("NOTIFICAÇÃO")
        assert not {"contrato_modelo", "recibo_modelo", "garantia_modelo"} & colunas_venda
        assert "notificacao_modelo" not in colunas_linha
        assert {"entregue_em", "km_entrega"} <= colunas_vendas

        # o downgrade devolve o texto do padrão para as colunas antigas
        _alembic(url, "downgrade", "0012")
        with motor.connect() as con:
            contrato, recibo = con.execute(
                text("SELECT contrato_modelo, recibo_modelo FROM configuracao_venda")
            ).one()
            notificacao = con.execute(
                text("SELECT notificacao_modelo FROM configuracao_linha")
            ).scalar_one()
        assert contrato.startswith("CONTRATO DO ADVOGADO") and recibo is None
        assert notificacao.startswith("NOTIFICAÇÃO")
    finally:
        motor.dispose()
        with admin.connect() as con:
            con.execute(text(f'DROP DATABASE IF EXISTS "{nome}"'))
        admin.dispose()


# ---------- um padrão por tipo, garantido no banco


def test_um_padrao_por_tipo_garantido_no_banco(db):
    db.add(ModeloDocumento(tipo=TipoModelo.contrato, nome="A", texto="a", padrao=True))
    db.add(ModeloDocumento(tipo=TipoModelo.recibo, nome="B", texto="b", padrao=True))
    db.commit()  # um padrão em cada tipo: pode
    db.add(ModeloDocumento(tipo=TipoModelo.contrato, nome="C", texto="c", padrao=True))
    with pytest.raises(IntegrityError):
        db.commit()
    db.rollback()
    # padrão arquivado também não
    db.add(
        ModeloDocumento(tipo=TipoModelo.garantia, nome="D", texto="d", padrao=True, arquivado=True)
    )
    with pytest.raises(IntegrityError):
        db.commit()
    db.rollback()
    # vários não padrão no mesmo tipo: pode
    for nome in ("E", "F"):
        db.add(ModeloDocumento(tipo=TipoModelo.contrato, nome=nome, texto=nome))
    db.commit()


# ---------- ações da biblioteca


def test_criar_editar_duplicar_padrao_arquivar_e_voltar_ao_provisorio(dono, db):
    biblio = dono.get(URL).json()
    assert [t["tipo"] for t in biblio["tipos"]] == [
        "contrato",
        "recibo",
        "garantia",
        "responsabilidade",
        "devolucao",
        "notificacao",
    ]
    for t in biblio["tipos"]:
        assert t["padrao_id"] is None and t["modelos"] == []
        assert "MODELO PROVISÓRIO" in t["provisorio_texto"]
        usadas = set(biblioteca.linha._VARIAVEL.findall(t["provisorio_texto"]))
        assert usadas <= set(t["variaveis"]), t["tipo"]  # o provisório só usa campos conhecidos

    # criar (escrito)
    r = _criar(dono)
    assert r.status_code == 201, r.text
    v1 = r.json()
    assert (v1["padrao"], v1["arquivado"], v1["origem"], v1["provisorio"]) == (
        False,
        False,
        "escrito",
        False,
    )
    assert v1["criado_por"]["nome"] == "Dono" and v1["pode_excluir"] is True
    assert "chassi" in v1["analise"]["ausentes"] and "comprador" in v1["analise"]["usadas"]

    # editar
    r = dono.put(f"{URL}/{v1['id']}", json={"texto": v1["texto"] + "\nChassi {chassi}."})
    assert r.status_code == 200 and "chassi" not in r.json()["analise"]["ausentes"]
    r = dono.put(f"{URL}/{v1['id']}", json={"nome": "Advogado — v1"})
    assert r.json()["nome"] == "Advogado — v1"

    # definir como padrão
    r = dono.post(f"{URL}/{v1['id']}/padrao")
    assert r.json()["padrao"] is True and r.json()["pode_excluir"] is False

    # duplicar (nova versão) e tornar padrão: o anterior continua na biblioteca
    r = dono.post(f"{URL}/{v1['id']}/duplicar", json={"nome": "Advogado — v2"})
    assert r.status_code == 201
    v2 = r.json()
    assert v2["baseado_em_id"] == v1["id"] and v2["padrao"] is False
    assert v2["texto"] == dono.get(f"{URL}/{v1['id']}").json()["texto"]
    dono.post(f"{URL}/{v2['id']}/padrao")
    tipo = dono.get(f"{URL}/tipos/contrato").json()
    assert tipo["padrao_id"] == v2["id"]
    assert [m["id"] for m in tipo["modelos"]] == [v2["id"], v1["id"]]  # padrão primeiro
    assert sum(m["padrao"] for m in tipo["modelos"]) == 1

    # voltar a um anterior
    dono.post(f"{URL}/{v1['id']}/padrao")
    assert dono.get(f"{URL}/tipos/contrato").json()["padrao_id"] == v1["id"]

    # arquivar: o padrão não (antes escolher outro); o outro sim; arquivado não edita
    r = dono.post(f"{URL}/{v1['id']}/arquivar")
    assert r.status_code == 409 and "padrão" in r.json()["detail"]
    r = dono.post(f"{URL}/{v2['id']}/arquivar")
    assert r.json()["arquivado"] is True
    assert dono.put(f"{URL}/{v2['id']}", json={"nome": "x"}).status_code == 409
    assert dono.post(f"{URL}/{v2['id']}/padrao").status_code == 409
    tipo = dono.get(f"{URL}/tipos/contrato").json()
    assert [m["id"] for m in tipo["modelos"]] == [v1["id"], v2["id"]]  # arquivado por último
    r = dono.post(f"{URL}/{v2['id']}/restaurar")
    assert r.json()["arquivado"] is False

    # voltar ao provisório: nenhum padrão, os modelos ficam
    r = dono.post(f"{URL}/tipos/contrato/provisorio")
    assert r.json()["padrao_id"] is None and len(r.json()["modelos"]) == 2

    # excluir: só o que nunca foi padrão
    assert dono.delete(f"{URL}/{v1['id']}").status_code == 409
    rascunho = _criar(dono, nome="Rascunho").json()
    assert dono.delete(f"{URL}/{rascunho['id']}").status_code == 204
    assert dono.get(f"{URL}/{rascunho['id']}").status_code == 404

    # tudo no histórico
    acoes = db.scalars(select(AuditLog.acao).where(AuditLog.entidade == "modelo_documento")).all()
    assert {"criou", "alterou", "excluiu"} <= set(acoes)
    resumos = db.scalars(
        select(AuditLog.resumo).where(AuditLog.entidade == "modelo_documento")
    ).all()
    assert "modelo de documento (contrato): Rascunho" in resumos


def test_variavel_desconhecida_recusada(dono):
    r = _criar(dono, texto="CONTRATO {comprador} {nome_do_cachorro}")
    assert r.status_code == 422
    assert "{nome_do_cachorro}" in r.json()["detail"]
    # campo do termo de devolução não existe no contrato (e a mensagem explica)
    r = _criar(dono, texto="CONTRATO {comprador} {valor_devolvido}")
    assert r.status_code == 422 and "só existe no termo de devolução" in r.json()["detail"]
    assert _criar(dono, tipo="devolucao", texto="DEVOLUÇÃO {valor_devolvido}").status_code == 201
    # na edição também
    m = _criar(dono).json()
    r = dono.put(f"{URL}/{m['id']}", json={"texto": "Texto com {inventado}"})
    assert r.status_code == 422
    assert _criar(dono, texto="   ").status_code == 422  # vazio


def test_analise_aponta_lacunas_do_texto_do_advogado():
    texto = (
        "CONTRATO\n"
        "Comprador: [NOME DO COMPRADOR], CPF <<CPF>>, residente em «ENDEREÇO».\n"
        "Placa XXXXX, valor R$ ________ pago à vista.\n"
        "Fulano de Tal declara ter recebido o veículo.\n"
        "______________________________________\n"  # linha da assinatura: não é lacuna
        "**1. OBJETO.** sem fechar **aqui\n"
    )
    a = biblioteca.analisar("contrato", texto)
    achadas = {(x.trecho, x.campo) for x in a.lacunas}
    assert ("[NOME DO COMPRADOR]", "comprador") in achadas
    assert ("<<CPF>>", "cpf") in achadas
    assert ("«ENDEREÇO»", "endereco_comprador") in achadas
    assert ("XXXXX", "placa") in achadas  # pelas palavras antes da lacuna
    assert ("R$ ________", "valor") in achadas  # o "R$" vai junto (o campo já tem)
    assert any(t.lower().startswith("fulano") for t, _ in achadas)
    assert not any(x.linha == 5 for x in a.lacunas)
    assert a.negrito_sem_fechar == [6]
    assert set(a.ausentes) == set(biblioteca.IMPORTANTES["contrato"])
    # [DATA] é a data do documento: venda no contrato, entrega no termo de responsabilidade
    assert biblioteca.sugerir_campo("contrato", "[DATA]") == "data_venda"
    assert biblioteca.sugerir_campo("responsabilidade", "[DATA]") == "data_entrega"
    assert biblioteca.sugerir_campo("devolucao", "[VALOR]") == "valor_devolvido"
    assert biblioteca.sugerir_campo("recibo", "<<VALOR POR EXTENSO>>") == "valor_recibo_extenso"


def test_mascara_com_x_e_uma_lacuna_so():
    # "XXX.XXX.XXX-XX" é um CPF só: trocar só o primeiro "XXX" deixaria ".XXX.XXX-XX" no texto
    texto = (
        "Comprador <<NOME>>, CPF nº XXX.XXX.XXX-XX, residente na cidade.\n"
        "Loja inscrita no CNPJ XX.XXX.XXX/0001-XX, placa XXX-0X00.\n"
    )
    achadas = [(x.trecho, x.campo) for x in biblioteca.analisar("contrato", texto).lacunas]
    assert ("XXX.XXX.XXX-XX", "cpf") in achadas
    assert ("XX.XXX.XXX/0001-XX", "cnpj") in achadas
    assert ("XXX-0X00", "placa") in achadas
    assert not any(t == "XXX" for t, _ in achadas)


def test_sugestao_pelo_contexto_usa_a_palavra_mais_perto():
    # a lacuna vem logo depois de outra pista na mesma frase: vale a palavra mais perto
    texto = "Comprador CPF <<CPF>>, placa XXXXXXX, chassi ________ e cor ____ conforme vistoria.\n"
    achadas = [(x.trecho, x.campo) for x in biblioteca.analisar("contrato", texto).lacunas]
    assert ("<<CPF>>", "cpf") in achadas
    assert ("XXXXXXX", "placa") in achadas
    assert ("________", "chassi") in achadas
    assert ("____", "cor") in achadas
    # sem pista perto nem longe: sem sugestão (não chuta)
    assert (
        biblioteca.analisar("contrato", "Assim foi combinado em ____ vezes.").lacunas[0].campo
        is None
    )
    # [FORMA DE PAGAMENTO]: a forma do documento (no recibo, a do valor recebido)
    assert biblioteca.sugerir_campo("contrato", "[FORMA DE PAGAMENTO]") == "forma_pagamento"
    assert biblioteca.sugerir_campo("recibo", "[FORMA DE PAGAMENTO]") == "forma_recibo"
    assert biblioteca.sugerir_campo("devolucao", "<<forma de pagamento>>") == "forma_devolucao"
    assert biblioteca.sugerir_campo("contrato", "[VALOR DO PAGAMENTO]") == "valor"


def test_lacunas_de_valor_data_e_hora_do_texto_do_advogado():
    texto = (
        "O preço é de R$ ________ (________________________), pago em [FORMA DE PAGAMENTO].\n"
        "A partir da entrega, ocorrida em ___/___/______, às ____ horas, o comprador responde.\n"
        "Teresina, ___/___/______.\n"
    )
    achadas = [(x.linha, x.trecho, x.campo) for x in biblioteca.analisar("contrato", texto).lacunas]
    assert achadas == [
        # o "R$" vai junto: o campo já sai com "R$ 17.500,00"
        (1, "R$ ________", "valor"),
        (1, "________________________", "valor_extenso"),
        (1, "[FORMA DE PAGAMENTO]", "forma_pagamento"),
        (2, "___/___/______", "data_entrega"),
        (2, "____ horas", "hora_entrega"),  # a hora já sai "14h30"
        (3, "___/___/______", "data_venda"),
    ]
    # no recibo, o valor é o do recibo (e o extenso também)
    recibo = biblioteca.analisar("recibo", "Recebi R$ ______ (______________) de fulano.").lacunas
    assert [(x.trecho, x.campo) for x in recibo][:2] == [
        ("R$ ______", "valor_recibo"),
        ("______________", "valor_recibo_extenso"),
    ]


# ---------- importação do Word (.docx) e de .txt

W = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
TIPOS_CONTEUDO = (
    '<?xml version="1.0" encoding="UTF-8"?>'
    '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
    '<Default Extension="xml" ContentType="application/xml"/>'
    '<Override PartName="/word/document.xml" ContentType="application/vnd.openxmlformats-'
    'officedocument.wordprocessingml.document.main+xml"/></Types>'
)


def _r(texto: str, negrito: bool = False) -> str:
    rpr = "<w:rPr><w:b/></w:rPr>" if negrito else ""
    return f'<w:r>{rpr}<w:t xml:space="preserve">{texto}</w:t></w:r>'


def _p(*runs: str, estilo: str | None = None, num: tuple[int, int] | None = None) -> str:
    ppr = ""
    if estilo or num:
        partes = f'<w:pStyle w:val="{estilo}"/>' if estilo else ""
        if num:
            partes += f'<w:numPr><w:ilvl w:val="{num[1]}"/><w:numId w:val="{num[0]}"/></w:numPr>'
        ppr = f"<w:pPr>{partes}</w:pPr>"
    return f"<w:p>{ppr}{''.join(runs)}</w:p>"


def _docx(corpo: str, *, estilos: str | None = None, numeracao: str | None = None, **extras):
    buf = BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("[Content_Types].xml", TIPOS_CONTEUDO)
        z.writestr(
            "word/document.xml",
            '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
            f'<w:document xmlns:w="{W}"><w:body>{corpo}<w:sectPr/></w:body></w:document>',
        )
        if estilos:
            z.writestr("word/styles.xml", f'<w:styles xmlns:w="{W}">{estilos}</w:styles>')
        if numeracao:
            z.writestr(
                "word/numbering.xml", f'<w:numbering xmlns:w="{W}">{numeracao}</w:numbering>'
            )
        for nome, conteudo in extras.items():
            z.writestr(nome.replace("__", "/"), conteudo)
    return buf.getvalue()


def _importar(api, dados: bytes, nome="contrato-advogado.docx", tipo="contrato"):
    return api.post(
        f"{URL}/importar",
        data={"tipo": tipo},
        files={"arquivo": (nome, dados, "application/octet-stream")},
    )


ESTILOS = (
    '<w:style w:type="paragraph" w:styleId="Ttulo1"><w:name w:val="heading 1"/>'
    "<w:rPr><w:b/></w:rPr></w:style>"
    '<w:style w:type="paragraph" w:styleId="Clausula"><w:basedOn w:val="Ttulo1"/></w:style>'
)
NUMERACAO = (
    '<w:abstractNum w:abstractNumId="7">'
    '<w:lvl w:ilvl="0"><w:start w:val="1"/><w:numFmt w:val="decimal"/>'
    '<w:lvlText w:val="%1."/></w:lvl>'
    '<w:lvl w:ilvl="1"><w:start w:val="1"/><w:numFmt w:val="lowerLetter"/>'
    '<w:lvlText w:val="%2)"/></w:lvl></w:abstractNum>'
    '<w:num w:numId="3"><w:abstractNumId w:val="7"/></w:num>'
)


def test_importar_docx_preserva_paragrafos_negrito_e_numeracao(dono):
    corpo = "".join(
        [
            _p(_r("CONTRATO DE COMPRA E VENDA", negrito=True)),
            _p(),
            _p(_r("CLÁUSULA PRIMEIRA – DO OBJETO.", negrito=True), _r(" O "), _r("VENDEDOR")),
            _p(
                _r("Comprador: "),
                _r("{comprador}"),
                _r(", CPF "),
                _r("[CPF DO COMPRADOR]"),
                _r(", nascido em {DATA_NASCIMENTO}."),
            ),
            _p(
                _r("Linha um"),
                "<w:r><w:br/></w:r>",
                _r("linha dois"),
                "<w:r><w:tab/></w:r>",
                _r("fim"),
            ),
            _p(_r("Título por estilo"), estilo="Clausula"),
            _p(_r("Primeira cláusula numerada"), num=(3, 0)),
            _p(_r("item a"), num=(3, 1)),
            _p(_r("item b"), num=(3, 1)),
            _p(_r("Segunda cláusula numerada"), num=(3, 0)),
            # texto apagado em alteração controlada não entra; o inserido entra
            _p(
                _r("Valor "),
                '<w:del w:id="1" w:author="Adv"><w:r><w:delText>R$ 1,00</w:delText></w:r></w:del>',
                f'<w:ins w:id="2" w:author="Adv">{_r("{valor}")}</w:ins>',
            ),
            "<w:tbl><w:tr><w:tc>"
            + _p(_r("VENDEDORA"))
            + "</w:tc><w:tc>"
            + _p(_r("COMPRADOR"))
            + "</w:tc></w:tr></w:tbl>",
        ]
    )
    dados = _docx(corpo, estilos=ESTILOS, numeracao=NUMERACAO, word__header1_xml="<x/>")
    r = _importar(dono, dados)
    assert r.status_code == 200, r.text
    imp = r.json()
    linhas = imp["texto"].split("\n")
    assert linhas[0] == "CONTRATO DE COMPRA E VENDA"  # todo em negrito e maiúsculas: título
    assert linhas[1] == ""
    assert linhas[2] == "**CLÁUSULA PRIMEIRA – DO OBJETO.** O VENDEDOR"
    # campo conhecido fica; chave desconhecida vira lacuna entre colchetes
    assert (
        linhas[3] == "Comprador: {comprador}, CPF [CPF DO COMPRADOR], nascido em [DATA_NASCIMENTO]."
    )
    assert linhas[4] == "Linha um"
    assert linhas[5] == "linha dois\tfim"
    assert linhas[6] == "**Título por estilo**"
    assert linhas[7:11] == [
        "1. Primeira cláusula numerada",
        "a) item a",
        "b) item b",
        "2. Segunda cláusula numerada",
    ]
    assert linhas[11] == "Valor {valor}"
    # tabela: linha vazia antes; células de uma linha só ficam lado a lado (tabulação)
    assert linhas[12:14] == ["", "VENDEDORA\tCOMPRADOR"]
    assert imp["origem"] == "word" and imp["arquivo_nome"] == "contrato-advogado.docx"
    assert imp["nome_sugerido"].startswith("contrato-advogado — ")
    avisos = " ".join(imp["avisos"])
    for trecho in ("numeração automática", "Tabelas", "alterações controladas", "Cabeçalho"):
        assert trecho in avisos
    assert "[DATA_NASCIMENTO]" in avisos
    assert any(
        x["trecho"] == "[CPF DO COMPRADOR]" and x["campo"] == "cpf"
        for x in imp["analise"]["lacunas"]
    )

    # importar não salva; a tela salva com o texto (lacuna pode ficar: vira linha à mão)
    assert dono.get(f"{URL}/tipos/contrato").json()["modelos"] == []
    r = _criar(
        dono,
        nome=imp["nome_sugerido"],
        texto=imp["texto"],
        origem=imp["origem"],
        arquivo_nome=imp["arquivo_nome"],
        padrao=True,
    )
    assert r.status_code == 201, r.text
    assert (r.json()["origem"], r.json()["arquivo_nome"], r.json()["padrao"]) == (
        "word",
        "contrato-advogado.docx",
        True,
    )


def test_importar_docx_sem_paragrafo_vazio_separa_os_paragrafos():
    # Word com "espaçamento depois" no estilo (sem parágrafo vazio): cada parágrafo ganha uma
    # linha vazia depois, menos entre itens seguidos da lista numerada; a quebra de linha
    # dentro do parágrafo (assinatura) continua junta.
    corpo = "".join(
        [
            _p(_r("CONTRATO", negrito=True)),
            _p(_r("Pelo presente instrumento, as partes:")),
            _p(_r("Primeira"), num=(3, 0)),
            _p(_r("Segunda"), num=(3, 0)),
            _p(_r("Assinam em duas vias.")),
            _p("<w:r><w:t>______</w:t><w:br/><w:t>VENDEDORA</w:t></w:r>"),
        ]
    )
    texto = importar_docx.importar(_docx(corpo, numeracao=NUMERACAO), "x.docx").texto
    assert texto.split("\n") == [
        "CONTRATO",
        "",
        "Pelo presente instrumento, as partes:",
        "",
        "1. Primeira",
        "2. Segunda",
        "",
        "Assinam em duas vias.",
        "",
        "",  # duas linhas antes da assinatura: espaço para assinar
        "______",
        "VENDEDORA",
    ]
    # com parágrafo vazio no documento, o espaço é o do autor: nada é acrescentado
    com_vazio = corpo.replace(
        _p(_r("Assinam em duas vias.")), _p() + _p(_r("Assinam em duas vias."))
    )
    texto = importar_docx.importar(_docx(com_vazio, numeracao=NUMERACAO), "x.docx").texto
    assert "as partes:\n1. Primeira" in texto


def test_importar_txt(dono):
    texto = "RECIBO\r\nRecebi de {comprador} a quantia de {valor_recibo}.\r\n".encode("cp1252")
    r = _importar(dono, texto, nome="recibo.txt", tipo="recibo")
    assert r.status_code == 200, r.text
    assert r.json()["texto"] == "RECIBO\nRecebi de {comprador} a quantia de {valor_recibo}."
    assert r.json()["origem"] == "texto"


def test_importacao_recusa_arquivos_invalidos_e_perigosos(dono):
    # não é zip (e diz ser .docx)
    r = _importar(dono, b"isto nao e um docx" * 10)
    assert r.status_code == 422 and ".docx" in r.json()["detail"]
    # .doc antigo e PDF: explica como salvar
    r = _importar(dono, b"\xd0\xcf\x11\xe0" + b"\x00" * 100, nome="contrato.doc")
    assert r.status_code == 422 and "Salvar como" in r.json()["detail"]
    assert _importar(dono, b"%PDF-1.7 ...", nome="contrato.pdf").status_code == 422
    # zip sem word/document.xml
    buf = BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("leia-me.txt", "nada aqui")
    r = _importar(dono, buf.getvalue())
    assert r.status_code == 422 and "não é um documento do Word" in r.json()["detail"]
    # zip corrompido
    r = _importar(dono, b"PK\x03\x04" + b"\x00" * 50)
    assert r.status_code == 422
    # arquivo grande demais
    r = _importar(dono, b"PK" + b"\x00" * (importar_docx.TAMANHO_MAXIMO + 10))
    assert r.status_code == 413
    # descompactado grande demais (zip bomb): pequeno no zip, enorme aberto
    enorme = " " * (importar_docx.XML_MAXIMO + 1024)
    bomba = _docx(_p(_r("oi")) + f"<!-- {enorme} -->")
    assert len(bomba) < 1024 * 1024
    r = _importar(dono, bomba)
    assert r.status_code == 413 and "descompactado" in r.json()["detail"]
    # entidade externa (XXE) e expansão de entidade: recusadas antes do parser
    xxe = (
        '<?xml version="1.0"?><!DOCTYPE w:document [<!ENTITY xxe SYSTEM "file:///etc/passwd">]>'
        f'<w:document xmlns:w="{W}"><w:body>{_p(_r("&xxe;"))}</w:body></w:document>'
    )
    buf = BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("word/document.xml", xxe)
    r = _importar(dono, buf.getvalue())
    assert r.status_code == 422 and "entidade" in r.json()["detail"]
    assert "root:" not in r.text
    # sem texto nenhum
    assert _importar(dono, _docx(_p())).status_code == 422
    # .txt binário
    assert _importar(dono, b"abc\x00def", nome="x.txt").status_code == 422


def test_leitor_docx_puro():
    """A função pura, sem a API: negrito no meio da frase e espaços fora dos asteriscos."""
    dados = _docx(_p(_r("O "), _r(" COMPRADOR ", negrito=True), _r("declara.")))
    assert importar_docx.importar(dados, "x.docx").texto == "O  **COMPRADOR** declara."


# ---------- permissões


def test_permissoes_da_biblioteca(dono, gerente, financeiro, vendedor, usuario_vendedor):
    m = _criar(dono).json()
    for api in (financeiro, vendedor):
        assert api.get(URL).status_code == 403
        assert _criar(api).status_code == 403
        assert api.put(f"{URL}/{m['id']}", json={"nome": "x"}).status_code == 403
        assert api.post(f"{URL}/{m['id']}/padrao").status_code == 403
        assert api.post(f"{URL}/{m['id']}/arquivar").status_code == 403
        assert api.delete(f"{URL}/{m['id']}").status_code == 403
        assert api.post(f"{URL}/previa", json={"tipo": "contrato", "texto": "x"}).status_code == 403
        assert _importar(api, b"RECIBO", nome="r.txt").status_code == 403
    # gerente gerencia
    assert gerente.get(URL).status_code == 200
    r = gerente.post(f"{URL}/{m['id']}/padrao")
    assert r.status_code == 200 and r.json()["padrao"] is True
    assert _criar(gerente, nome="Do gerente").status_code == 201
    # a lista de permissões chega à web
    eu = gerente.get("/auth/eu").json()
    assert "documentos.modelos" in eu["permissoes"]
    assert "documentos.modelos" not in vendedor.get("/auth/eu").json()["permissoes"]

    # emissão: o vendedor não emite (nem da venda dele: depois de registrada, a venda fica
    # com a gerência, 07/12/2026); o gerente emite
    outro = criar_usuario(Perfil.vendedor, email="outro@teste.com")
    v1 = novo_veiculo(dono)
    venda_outro = vender(
        dono, v1["id"], [{"tipo": "entrada", "valor": "14900"}], vendedor_id=outro.id
    ).json()
    v2 = novo_veiculo(dono, placa="DEF2G34")
    venda_dele = vender(
        dono, v2["id"], [{"tipo": "entrada", "valor": "14900"}], vendedor_id=usuario_vendedor.id
    ).json()
    for tipo in ("contrato", "responsabilidade"):
        assert vendedor.get(f"/vendas/{venda_outro['id']}/documentos/{tipo}").status_code == 404
        assert vendedor.get(f"/vendas/{venda_dele['id']}/documentos/{tipo}").status_code == 404
        r = gerente.get(f"/vendas/{venda_dele['id']}/documentos/{tipo}")
        assert r.status_code == 200 and r.json()["modelo_id"] == (
            m["id"] if tipo == "contrato" else None
        )
    assert (
        cliente_logado(outro).get(f"/vendas/{venda_outro['id']}/documentos/contrato").status_code
        == 404
    )


# ---------- emissão com o modelo escolhido


def test_documento_com_modelo_escolhido_por_id(dono):
    padrao = _criar(dono, nome="Padrão", padrao=True).json()
    outro = _criar(dono, nome="Outro advogado", texto="OUTRO CONTRATO\n{comprador}").json()
    arquivado = _criar(dono, nome="Velho").json()
    dono.post(f"{URL}/{arquivado['id']}/arquivar")
    recibo = _criar(dono, tipo="recibo", nome="Recibo", texto="RECIBO {valor_recibo}").json()
    v = novo_veiculo(dono)
    venda = vender(dono, v["id"], [{"tipo": "entrada", "valor": "14900"}]).json()
    base = f"/vendas/{venda['id']}/documentos/contrato"

    doc = dono.get(base).json()
    assert (doc["modelo_id"], doc["modelo_nome"], doc["provisorio"]) == (
        padrao["id"],
        "Padrão",
        False,
    )
    # opções: padrão primeiro, depois os ativos, o provisório sempre por último; nada arquivado
    assert [(o["id"], o["padrao"]) for o in doc["opcoes"]] == [
        (padrao["id"], True),
        (outro["id"], False),
        (None, False),
    ]
    doc = dono.get(f"{base}?modelo_id={outro['id']}").json()
    assert doc["modelo"].startswith("OUTRO CONTRATO") and doc["modelo_id"] == outro["id"]
    doc = dono.get(f"{base}?provisorio=true").json()
    assert doc["provisorio"] is True and "MODELO PROVISÓRIO" in doc["modelo"]
    # recusas: outro tipo, arquivado, inexistente, os dois ao mesmo tempo
    r = dono.get(f"{base}?modelo_id={recibo['id']}")
    assert r.status_code == 422 and "recibo" in r.json()["detail"]
    r = dono.get(f"{base}?modelo_id={arquivado['id']}")
    assert r.status_code == 422 and "arquivado" in r.json()["detail"]
    assert dono.get(f"{base}?modelo_id=99999").status_code == 404
    assert dono.get(f"{base}?modelo_id={outro['id']}&provisorio=true").status_code == 422


def test_previa_com_exemplo_ilustrativo_e_com_venda(dono):
    texto = "TERMO\n{comprador} recebeu em {data_entrega} às {hora_entrega}. {inventado}"
    r = dono.post(f"{URL}/previa", json={"tipo": "responsabilidade", "texto": texto})
    assert r.status_code == 200
    p = r.json()
    assert p["ilustrativo"] is True and p["valores"]["comprador"] == "Cliente Ilustrativo da Silva"
    assert p["analise"]["desconhecidas"] == ["inventado"]  # prévia não recusa; aponta
    v = novo_veiculo(dono)
    venda = vender(dono, v["id"], [{"tipo": "entrada", "valor": "14900"}]).json()
    r = dono.post(
        f"{URL}/previa", json={"tipo": "responsabilidade", "texto": texto, "venda_id": venda["id"]}
    )
    assert r.json()["ilustrativo"] is False
    assert r.json()["valores"]["comprador"] == "Maria Compradora"
    # devolução: só com venda cancelada
    r = dono.post(
        f"{URL}/previa", json={"tipo": "devolucao", "texto": "x", "venda_id": venda["id"]}
    )
    assert r.status_code == 409
    vendas = dono.get(f"{URL}/vendas-para-previa?tipo=contrato").json()
    assert [x["id"] for x in vendas] == [venda["id"]]
    assert dono.get(f"{URL}/vendas-para-previa?tipo=devolucao").json() == []
    # notificação: exemplo próprio
    r = dono.post(f"{URL}/previa", json={"tipo": "notificacao", "texto": "{prazo}"})
    assert r.json()["valores"]["dias_vencido"] == "5"


# ---------- termo de responsabilidade: data e hora da entrega


def test_termo_de_responsabilidade_com_data_e_hora_da_entrega(dono, vendedor, usuario_vendedor):
    v = novo_veiculo(dono, km=18500)
    antes = agora()
    venda = vender(vendedor, v["id"], [{"tipo": "entrada", "valor": "14900", "meio": "pix"}]).json()
    assert venda["entregue_em"] is not None and venda["km_entrega"] == 18500
    doc = dono.get(f"/vendas/{venda['id']}/documentos/responsabilidade").json()
    assert doc["titulo"] == "Termo de responsabilidade" and doc["provisorio"] is True
    val = doc["valores"]
    assert val["data_entrega"] == hoje().strftime("%d/%m/%Y")
    assert val["hora_entrega"] in {
        documentos_venda.hora(antes),
        documentos_venda.hora(antes + timedelta(minutes=1)),
    }
    assert val["km_entrega"] == "18.500"
    for trecho in ("art. 123, § 1º", "art. 134", "{hora_entrega}", "Chave reserva"):
        assert trecho in doc["modelo"]

    # corrigir a entrega (a gerência; o vendedor não mexe na venda depois de registrada)
    r = vendedor.patch(f"/vendas/{venda['id']}/entrega", json={"km_entrega": 18510})
    assert r.status_code == 404
    # sem fuso = horário da loja
    pouco_antes = (agora() - timedelta(minutes=2)).replace(second=0, microsecond=0)
    if pouco_antes.date() < agora().date():  # teste rodando logo depois da meia-noite
        pouco_antes = agora().replace(second=0, microsecond=0)
    r = dono.patch(
        f"/vendas/{venda['id']}/entrega",
        json={"entregue_em": pouco_antes.replace(tzinfo=None).isoformat(), "km_entrega": 18510},
    )
    assert r.status_code == 200, r.text
    val = dono.get(f"/vendas/{venda['id']}/documentos/responsabilidade").json()["valores"]
    assert (val["data_entrega"], val["hora_entrega"], val["km_entrega"]) == (
        pouco_antes.strftime("%d/%m/%Y"),
        documentos_venda.hora(pouco_antes),
        "18.510",
    )
    # antes da venda, não (um erro no ano poria o comprador respondendo desde 2019)
    ontem = (agora() - timedelta(days=1)).replace(hour=9, minute=5, second=0, microsecond=0)
    r = dono.patch(
        f"/vendas/{venda['id']}/entrega",
        json={"entregue_em": ontem.replace(tzinfo=None).isoformat()},
    )
    assert r.status_code == 422 and "antes da venda" in r.json()["detail"]
    r = dono.patch(f"/vendas/{venda['id']}/entrega", json={"entregue_em": "2019-01-05T10:00"})
    assert r.status_code == 422
    # só o km: a data continua
    r = dono.patch(f"/vendas/{venda['id']}/entrega", json={"km_entrega": 18520})
    assert r.json()["km_entrega"] == 18520 and r.json()["entregue_em"] is not None
    # no futuro, não
    amanha = (agora() + timedelta(days=1)).isoformat()
    r = dono.patch(f"/vendas/{venda['id']}/entrega", json={"entregue_em": amanha})
    assert r.status_code == 422

    # venda com data passada: a hora fica para preencher (o sistema não chuta)
    v2 = novo_veiculo(dono, placa="DEF2G34")
    passada = vender(
        dono,
        v2["id"],
        [{"tipo": "entrada", "valor": "14900"}],
        data_venda=(hoje() - timedelta(days=3)).isoformat(),
    ).json()
    assert passada["entregue_em"] is None
    val = dono.get(f"/vendas/{passada['id']}/documentos/responsabilidade").json()["valores"]
    assert val["data_entrega"] is None and val["hora_entrega"] is None
    # informada depois, num dia entre a venda e hoje
    dia = (agora() - timedelta(days=2)).replace(hour=9, minute=5, second=0, microsecond=0)
    r = dono.patch(
        f"/vendas/{passada['id']}/entrega",
        json={"entregue_em": dia.replace(tzinfo=None).isoformat()},
    )
    assert r.status_code == 200, r.text
    val = dono.get(f"/vendas/{passada['id']}/documentos/responsabilidade").json()["valores"]
    assert (val["data_entrega"], val["hora_entrega"]) == (dia.strftime("%d/%m/%Y"), "9h05")


# ---------- termo de devolução (venda cancelada)


def test_devolucao_so_da_venda_cancelada_com_dados_no_ato(dono, vendedor):
    v = novo_veiculo(dono, chassi="9C2KC1670NR000001", renavam="12345678901")
    venda = vender(dono, v["id"], [{"tipo": "entrada", "valor": "14900", "meio": "pix"}]).json()
    url_doc = f"/vendas/{venda['id']}/documentos/devolucao"
    r = dono.get(url_doc)
    assert r.status_code == 409 and "venda cancelada" in r.json()["detail"]
    # dados de devolução em venda ativa: recusado
    r = dono.put(f"/vendas/{venda['id']}/devolucao", json={"valor_devolvido": "100"})
    assert r.status_code == 409

    r = dono.post(
        f"/vendas/{venda['id']}/cancelar",
        json={
            "motivo": "Desistência do comprador.",
            "devolucao": {
                "data_devolucao": hoje().isoformat(),
                "km_devolucao": 18620,
                "valor_devolvido": "14400.00",
                "forma_devolucao": "pix",
                "valor_retido": "500.00",
                "motivo_retencao": "revisão e documentação",
                # o ponto final de quem digitou sai (o termo já põe: "...tanque.")
                "observacoes": "riscos no tanque.",
            },
        },
    )
    assert r.status_code == 200, r.text
    assert r.json()["devolucao"]["valor_devolvido"] == "14400.00"
    doc = dono.get(url_doc).json()
    assert doc["titulo"] == "Termo de devolução" and doc["cancelada"] is True
    val = doc["valores"]
    assert val["data_devolucao"] == hoje().strftime("%d/%m/%Y")
    assert val["km_devolucao"] == "18.620"
    assert val["valor_devolvido"] == "R$ 14.400,00"
    assert val["valor_devolvido_extenso"] == "catorze mil e quatrocentos reais"
    assert (val["forma_devolucao"], val["valor_retido"], val["motivo_retencao"]) == (
        "por Pix",
        "R$ 500,00",
        "revisão e documentação",
    )
    assert val["valor_retido_extenso"] == "quinhentos reais"
    assert val["valor_pago"] == "R$ 14.900,00"
    assert val["devolucao_valores"] == (
        "O(A) COMPRADOR(A) pagou à VENDEDORA R$ 14.900,00 (catorze mil e novecentos reais). A "
        "VENDEDORA devolve ao(à) COMPRADOR(A) R$ 14.400,00 (catorze mil e quatrocentos reais), "
        "por Pix. A VENDEDORA retém R$ 500,00 (quinhentos reais). Motivo da retenção: revisão "
        "e documentação."
    )
    # o termo é datado da devolução, não do dia em que é impresso
    assert "{cidade_loja}, {data_devolucao}." in doc["modelo"]
    assert val["motivo_cancelamento"] == "Desistência do comprador"
    assert val["data_cancelamento"] == hoje().strftime("%d/%m/%Y")
    assert val["observacoes_devolucao"] == "riscos no tanque"
    assert val["troca_devolvida"] == "Não houve veículo recebido na troca."
    assert "pagou R$ 14.900,00" in val["situacao_pagamentos"]
    assert "MODELO PROVISÓRIO" in doc["modelo"] and "{situacao_pagamentos}" in doc["modelo"]
    # os documentos da venda original continuam acessíveis, marcados "venda cancelada"
    contrato = dono.get(f"/vendas/{venda['id']}/documentos/contrato").json()
    assert contrato["cancelada"] is True
    # o vendedor (sem vendas.cancelar) não mexe na devolução
    assert vendedor.put(f"/vendas/{venda['id']}/devolucao", json={}).status_code == 403


def test_devolucao_informada_depois_e_validacoes(dono, gerente):
    v = novo_veiculo(dono)
    venda = vender(dono, v["id"], [{"tipo": "entrada", "valor": "14900"}]).json()
    assert dono.post(f"/vendas/{venda['id']}/cancelar", json={"motivo": "erro"}).status_code == 200
    val = dono.get(f"/vendas/{venda['id']}/documentos/devolucao").json()["valores"]
    assert val["data_devolucao"] is None and val["valor_devolvido"] is None  # à mão
    url = f"/vendas/{venda['id']}/devolucao"
    r = gerente.put(url, json={"valor_retido": "100"})
    assert r.status_code == 422  # retenção sem motivo
    r = gerente.put(url, json={"data_devolucao": (hoje() - timedelta(days=30)).isoformat()})
    assert r.status_code == 422  # antes da venda
    r = gerente.put(
        url,
        json={
            "data_devolucao": hoje().isoformat(),
            "valor_devolvido": "14900",
            "forma_devolucao": "dinheiro",
        },
    )
    assert r.status_code == 200, r.text
    val = dono.get(f"/vendas/{venda['id']}/documentos/devolucao").json()["valores"]
    assert (val["valor_devolvido"], val["forma_devolucao"]) == ("R$ 14.900,00", "em dinheiro")
    # devolveu tudo o que foi pago: não reteve nada
    assert (val["valor_retido"], val["motivo_retencao"]) == ("nenhum", "não se aplica")
    # o PUT substitui tudo
    r = gerente.put(url, json={"km_devolucao": 100})
    assert r.json()["devolucao"]["valor_devolvido"] is None


def test_devolucao_com_troca_devolvida_e_carne_cancelado(dono, asaas_falso, db):  # noqa: F811
    v = novo_veiculo(dono)
    venda = vender(
        dono,
        v["id"],
        [
            {"tipo": "troca", "valor": "5000", "troca": BIZ},
            {"tipo": "entrada", "valor": "1900", "meio": "dinheiro"},
            {"tipo": "parcelado_loja", "valor": "8000", "numero_parcelas": 8},
        ],
    ).json()
    r = dono.post(f"/vendas/{venda['id']}/cancelar", json={"motivo": "Arrependimento"})
    assert r.status_code == 200, r.text
    val = dono.get(f"/vendas/{venda['id']}/documentos/devolucao").json()["valores"]
    assert (
        "devolve ao(à) COMPRADOR(A) o veículo que recebeu como parte do pagamento"
        in (val["troca_devolvida"])
    )
    assert "Honda Biz 125" in val["troca_devolvida"] and "R$ 5.000,00" in val["troca_devolvida"]
    situacao = val["situacao_pagamentos"]
    assert "pagou R$ 1.900,00" in situacao
    assert "carnê da VENDEDORA (8 parcelas de R$ 1.000,00) foi cancelado" in situacao
    assert "não serão cobradas" in situacao


def test_devolucao_com_financiamento_so_registra(dono):
    v = novo_veiculo(dono)
    venda = vender(
        dono,
        v["id"],
        [
            {"tipo": "entrada", "valor": "4900"},
            {"tipo": "financiamento", "valor": "10000", "banco": "BV", "contrato": "123"},
        ],
    ).json()
    dono.post(f"/vendas/{venda['id']}/cancelar", json={"motivo": "Crédito negado"})
    situacao = dono.get(f"/vendas/{venda['id']}/documentos/devolucao").json()["valores"][
        "situacao_pagamentos"
    ]
    assert "estava previsto por financiamento de BV, contrato nº 123" in situacao
    assert "foi pago" not in situacao  # o sistema não sabe se o banco pagou
    assert "quem o quita junto ao banco" in situacao and "(preencher)" in situacao
    val = dono.get(f"/vendas/{venda['id']}/documentos/devolucao").json()["valores"]
    assert "ressalvado o financiamento bancário" in val["quitacao"]
    # informado na devolução, entra no termo
    r = dono.put(
        f"/vendas/{venda['id']}/devolucao",
        json={"financiamento_situacao": "contrato cancelado pelo banco antes do repasse."},
    )
    assert r.status_code == 200, r.text
    situacao = dono.get(f"/vendas/{venda['id']}/documentos/devolucao").json()["valores"][
        "situacao_pagamentos"
    ]
    assert "baixa do gravame: contrato cancelado pelo banco antes do repasse." in situacao


def test_provisorios_so_usam_campos_conhecidos_e_saem_marcados():
    """Todo documento provisório só usa campos conhecidos do seu tipo e sai marcado."""
    for tipo in documentos_venda.TIPOS:
        texto = documentos_venda.MODELOS_PADRAO[tipo]
        assert texto.startswith(documentos_venda.AVISO_MODELO_PROVISORIO)
        usadas = set(biblioteca.linha._VARIAVEL.findall(texto))
        assert usadas <= set(documentos_venda.variaveis(tipo)), tipo
