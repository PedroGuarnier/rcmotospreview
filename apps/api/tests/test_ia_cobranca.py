"""Cobrança e estoque pela IA (pedido do Thiago, 19/12/2026): clientes em atraso, quem
quitou o carnê no ano (também a aba Quitados), a receber e a ficha completa do veículo.

E o assistente: pergunta ("quero saber…", "você puxe um relatório…") nunca vira cadastro,
nem no meio de um cadastro, de uma venda ou de uma alteração.

Nenhum teste chama o Asaas nem a IA de verdade (transportes falsos).
"""

import json
from datetime import timedelta

from sqlalchemy import select

from app.assistente import interpretar
from app.ia import ferramentas
from app.models import Parcela, Perfil, SituacaoParcela, Usuario
from app.tempo import hoje
from tests.conftest import novo_veiculo
from tests.test_assistente_conversa import Conversa, ficha
from tests.test_cobranca import asaas_falso, venda_parcelada  # noqa: F401 (fixture)
from tests.test_ia import erro_http, ia, pedir, perguntar, texto  # noqa: F401 (fixture)


def rodar(db, quem: Usuario, nome: str, entrada: dict) -> tuple[dict, bool]:
    conteudo, erro = ferramentas.executar(db, quem, nome, entrada)
    return json.loads(conteudo), erro


def quem(db, perfil: Perfil) -> Usuario:
    return db.scalar(select(Usuario).where(Usuario.perfil == perfil))


def parcelas_de(db, venda_id: int) -> list[Parcela]:
    return db.scalars(
        select(Parcela).where(Parcela.venda_id == venda_id).order_by(Parcela.numero)
    ).all()


def quitar(db, venda_id: int, dia) -> None:
    for p in parcelas_de(db, venda_id):
        p.situacao = SituacaoParcela.paga
        p.pago_em = dia
        p.valor_pago = p.valor
    db.commit()


# ---------------------------------------------------------------------------------------
# O assistente não confunde pergunta com cadastro
# ---------------------------------------------------------------------------------------

PEDIDOS = [
    "Quero saber todos os clientes que estão em atraso",
    "Você puxe um relatório dos clientes em atraso",
    "Você puxe",
    "puxe os clientes que quitaram esse ano",
    "me manda a lista de quem pagou tudo",
    "gostaria de ver o relatório de inadimplência",
    "Quero ver as motos da honda",
    "você consegue me mostrar as motos vermelhas",
]


def test_pedido_de_informacao_nunca_e_cadastro():
    for frase in PEDIDOS:
        for aguardando in (None, "marca", "modelo", "valor_compra"):
            contexto = "cadastro" if aguardando else None
            lido = interpretar(frase, aguardando, contexto=contexto)
            assert lido.intencao == "fora_escopo" and not lido.campos, (frase, aguardando)
    # cadastro, ajuda e alteração continuam como antes
    assert interpretar("quero cadastrar uma moto", None).intencao == "cadastro"
    assert interpretar("quero saber como cadastrar", None).intencao == "ajuda"
    assert interpretar("me passa a cg pra venda", None).intencao == "edicao"
    assert interpretar("Shineray Jet 50", "marca", contexto="cadastro").campos["marca"] == (
        "Shineray"
    )
    assert interpretar("eu", "marca", contexto="cadastro").campos == {}


def test_pergunta_no_meio_do_cadastro_vai_para_a_ia_e_o_cadastro_continua(dono, ia):  # noqa: F811
    conversa = Conversa(dono)
    r = conversa.dizer("biz 125 2021 branca")
    assert r["estado"]["aguardando"] == "valor_compra"
    antes = ficha(r)

    ia.roteiro = [texto("Ninguém está em atraso hoje.")]
    r = conversa.dizer("Quero saber todos os clientes que estão em atraso")
    assert r["resposta"].startswith("Ninguém está em atraso hoje.")
    assert "Não entendi" not in r["resposta"] and "valor de compra" in r["resposta"]
    assert r["origem"] == "ia" and ficha(r) == antes
    assert r["estado"]["aguardando"] == "valor_compra"


def test_resposta_livre_a_marca_nao_vira_veiculo(dono, ia):  # noqa: F811
    conversa = Conversa(dono)
    r = conversa.dizer("chegou uma moto")
    assert r["estado"]["aguardando"] in ("marca", "modelo")
    ia.roteiro = [texto("Aqui está o relatório.")]
    r = conversa.dizer("Você puxe um relatório dos clientes em atraso")
    assert r["origem"] == "ia"
    marca = ficha(r).get("marca")
    assert marca in (None, "") and "Você" not in json.dumps(r["ficha"], ensure_ascii=False)


def test_pergunta_no_meio_da_venda_vai_para_a_ia(dono, ia):  # noqa: F811
    novo_veiculo(dono)  # CG 160 Fan à venda
    conversa = Conversa(dono)
    r = conversa.dizer("vendi a cg pro joão")
    assert r["estado"]["modo"] == "venda"
    aguardando = r["estado"]["aguardando"]
    ia.roteiro = [texto("Há 1 moto à venda.")]
    r = conversa.dizer("quero saber quantas motos temos")
    assert r["resposta"].startswith("Há 1 moto à venda.")
    assert "Sobre a venda em andamento" in r["resposta"]
    assert r["estado"]["modo"] == "venda" and r["estado"]["aguardando"] == aguardando


# ---------------------------------------------------------------------------------------
# Em atraso, quitados e a receber
# ---------------------------------------------------------------------------------------


def test_inadimplencia_e_quitados_pela_ia_e_pela_tela(dono, financeiro, asaas_falso, db):  # noqa: F811
    atrasada = venda_parcelada(dono, placa="ABC1D23")
    p = parcelas_de(db, atrasada["id"])
    p[0].vencimento = hoje() - timedelta(days=9)
    db.commit()
    quitada = venda_parcelada(dono, placa="QUI1T22", cpf="52998224725")
    quitar(db, quitada["id"], hoje())
    antiga = venda_parcelada(dono, placa="ANT1G00", cpf="11144477735")
    quitar(db, antiga["id"], hoje().replace(year=hoje().year - 1))

    dados, erro = rodar(db, quem(db, Perfil.financeiro), "consultar_inadimplencia", {})
    assert not erro and dados["clientes_em_atraso"] == 1
    item = dados["lista"][0]
    assert item["dias_de_atraso"] == 9 and item["valor_atrasado"] == "R$ 3.000,00"
    assert item["telefone"] == "86999990001" and "cpf" not in json.dumps(dados)
    dados, _ = rodar(db, quem(db, Perfil.dono), "consultar_inadimplencia", {"dias_minimos": 10})
    assert dados["clientes_em_atraso"] == 0

    dados, erro = rodar(db, quem(db, Perfil.dono), "consultar_quitados", {})
    assert not erro and dados["quantidade"] == 1
    assert dados["lista"][0]["quitado_em"] == hoje().strftime("%d/%m/%Y")
    assert dados["lista"][0]["parcelas_pagas"] == 3
    assert dados["total_pago_nesses_carnes"] == "R$ 9.000,00"
    dados, _ = rodar(db, quem(db, Perfil.dono), "consultar_quitados", {"todos_os_anos": True})
    assert dados["quantidade"] == 2

    # a aba Quitados: o ano atual por padrão, outro ano, todos
    tela = financeiro.get("/cobranca/quitados").json()
    assert tela["ano"] == hoje().year and tela["quantidade"] == 1
    assert tela["anos"] == [hoje().year, hoje().year - 1]
    assert tela["itens"][0]["venda_id"] == quitada["id"]
    assert financeiro.get(f"/cobranca/quitados?ano={hoje().year - 1}").json()["quantidade"] == 1
    assert financeiro.get("/cobranca/quitados?todos=true").json()["quantidade"] == 2

    # uma parcela reaberta (estorno): deixa de estar quitado
    parcelas_de(db, quitada["id"])[2].situacao = SituacaoParcela.aberta
    db.commit()
    assert financeiro.get("/cobranca/quitados").json()["quantidade"] == 0

    dados, erro = rodar(db, quem(db, Perfil.dono), "consultar_a_receber", {})
    assert not erro and dados["em_atraso"] == "R$ 3.000,00"


def test_cobranca_pela_ia_e_tela_fechadas_para_o_vendedor(vendedor, db):
    vend = quem(db, Perfil.vendedor)
    nomes = {f.nome for f in ferramentas.disponiveis(vend)}
    assert not nomes & {"consultar_inadimplencia", "consultar_quitados", "consultar_a_receber"}
    dados, erro = rodar(db, vend, "consultar_quitados", {})
    assert erro
    assert vendedor.get("/cobranca/quitados").status_code == 403


# ---------------------------------------------------------------------------------------
# Estoque: tudo o que a tela mostra ao perfil
# ---------------------------------------------------------------------------------------


def test_estoque_completo_e_ficha_do_veiculo_por_perfil(dono, vendedor, db):
    v = novo_veiculo(dono, cor="Vermelha", km=12000, ano_fabricacao=2021, ano_modelo=2022)
    novo_veiculo(dono, marca="Yamaha", modelo="Fazer 250", placa="FAZ2B50", valor_compra="15000")

    dados, _ = rodar(db, quem(db, Perfil.dono), "consultar_estoque", {})
    cg = next(i for i in dados["lista"] if i["id"] == v["id"])
    assert cg["ano"] == "2021/2022" and cg["placa"] == "ABC1D23" and cg["cor"] == "Vermelha"
    assert cg["valor_compra"] == "R$ 11.500,00" and cg["tem_foto"] is False
    assert dados["sem_foto"] == 2

    dados, _ = rodar(db, quem(db, Perfil.vendedor), "consultar_estoque", {})
    cg = next(i for i in dados["lista"] if i["id"] == v["id"])
    assert "valor_compra" not in cg and "custo_total" not in cg and "preco_venda" in cg

    ficha_dono, erro = rodar(db, quem(db, Perfil.dono), "consultar_veiculo", {"busca": "ABC-1D23"})
    assert not erro and ficha_dono["id"] == v["id"]
    assert ficha_dono["debitos_em_aberto"] == "nenhum" and "custos" in ficha_dono
    ficha_vend, erro = rodar(db, quem(db, Perfil.vendedor), "consultar_veiculo", {"id": v["id"]})
    assert not erro and "custos" not in ficha_vend and "debitos_em_aberto" not in ficha_vend
    assert "valor_compra" not in ficha_vend

    varios, erro = rodar(db, quem(db, Perfil.dono), "consultar_veiculo", {"busca": "a"})
    assert not erro and len(varios["veiculos"]) == 2
    _, erro = rodar(db, quem(db, Perfil.dono), "consultar_veiculo", {"busca": "zzzz"})
    assert erro


def test_chamada_de_ferramenta_mal_formada_e_repetida_uma_vez(dono, ia):  # noqa: F811
    ia.roteiro = [erro_http(400, "tool_use_failed"), texto("Ninguém em atraso.")]
    r = perguntar(dono, "quem está em atraso?")
    assert r["resposta"].startswith("Ninguém em atraso.") and len(ia.corpos) == 2

    ia.roteiro = [erro_http(400, "tool_use_failed"), erro_http(400, "tool_use_failed")]
    r = perguntar(dono, "quem está em atraso?")
    assert "problema na IA" in r["resposta"] and len(ia.corpos) == 4  # não insiste mais


# ---------------------------------------------------------------------------------------
# Relatório em tabela (21/12/2026): a lista completa sai da consulta, não do texto da IA
# ---------------------------------------------------------------------------------------


def tabela(db, quem: Usuario, nome: str, entrada: dict):
    feito = ferramentas.executar_completo(db, quem, nome, entrada)
    assert not feito.erro, feito.conteudo
    return json.loads(feito.conteudo), feito.relatorio


def test_relatorio_de_atraso_em_tabela_completa(dono, asaas_falso, db):  # noqa: F811
    atrasada = venda_parcelada(dono, placa="ABC1D23")
    p = parcelas_de(db, atrasada["id"])
    p[0].vencimento = hoje() - timedelta(days=9)
    db.commit()

    # sem pedir relatório: só o JSON para o modelo
    dados, rel = tabela(db, quem(db, Perfil.dono), "consultar_inadimplencia", {})
    assert rel is None and "tabela_na_tela" not in dados

    dados, rel = tabela(db, quem(db, Perfil.dono), "consultar_inadimplencia", {"relatorio": True})
    assert "não repita a lista" in dados["tabela_na_tela"]
    assert rel.titulo == "Clientes em atraso" and rel.tela == "/cobranca"
    assert rel.colunas[:5] == ["Cliente", "Telefone", "Veículo", "Parcelas", "Em atraso"]
    (linha,) = rel.linhas
    assert linha[1] == "(86) 99999-0001" and linha[3] == "1" and linha[4] == "R$ 3.000,00"
    assert linha[5] == "9" and linha[6] == (hoje() - timedelta(days=9)).strftime("%d/%m/%Y")
    assert rel.rodape.startswith("1 cliente · R$ 3.000,00 em atraso")
    assert "cpf" not in rel.model_dump_json().lower()

    filtro = {"relatorio": True, "dias_minimos": 30}
    _, rel = tabela(db, quem(db, Perfil.dono), "consultar_inadimplencia", filtro)
    assert rel.titulo == "Clientes em atraso há 30 dias ou mais" and rel.linhas == []

    _, rel = tabela(db, quem(db, Perfil.dono), "consultar_a_receber", {"relatorio": True})
    assert rel.tela == "/financeiro" and rel.colunas == ["Cliente", "Veículo", "Parcelas", "Valor"]

    quitar(db, atrasada["id"], hoje())
    _, rel = tabela(db, quem(db, Perfil.dono), "consultar_quitados", {"relatorio": True})
    assert rel.tela == f"/quitados?ano={hoje().year}" and len(rel.linhas) == 1
    assert rel.linhas[0][3] == hoje().strftime("%d/%m/%Y") and rel.rodape.startswith("1 carnê")


def test_estoque_em_tabela_respeita_o_perfil(dono, vendedor, db):
    novo_veiculo(dono, cor="Vermelha", km=12000)
    novo_veiculo(dono, marca="Yamaha", modelo="Fazer 250", placa="FAZ2B50", valor_compra="15000")

    _, rel = tabela(db, quem(db, Perfil.dono), "consultar_estoque", {"relatorio": True})
    assert rel.titulo == "Estoque" and len(rel.linhas) == 2
    assert rel.colunas[-3:] == ["Compra", "Custo total", "Lucro previsto"]
    cg = next(linha for linha in rel.linhas if linha[4] == "ABC1D23")
    assert cg[3] == "12.000 km" and cg[8] == "R$ 11.500,00"
    assert "investido" in rel.rodape

    _, rel = tabela(db, quem(db, Perfil.vendedor), "consultar_estoque", {"relatorio": True})
    assert "Compra" not in rel.colunas and len(rel.colunas) == 8
    assert "investido" not in (rel.rodape or "") and "11.500" not in rel.model_dump_json()


def test_pedido_de_relatorio_pela_conversa_traz_a_tabela(dono, asaas_falso, ia, db):  # noqa: F811
    atrasada = venda_parcelada(dono, placa="ABC1D23")
    parcelas_de(db, atrasada["id"])[0].vencimento = hoje() - timedelta(days=9)
    db.commit()

    ia.roteiro = [
        pedir(("consultar_inadimplencia", {"relatorio": True})),
        texto("1 cliente em atraso, R$ 3.000,00. A lista completa está na tabela abaixo."),
    ]
    r = perguntar(dono, "Quero saber quem está atrasado, consegue fazer o relatório pra mim?")
    assert r["origem"] == "ia" and r["resposta"].startswith("1 cliente em atraso")
    (rel,) = r["relatorios"]
    assert rel["titulo"] == "Clientes em atraso" and len(rel["linhas"]) == 1
    assert "tabela_na_tela" in ia.resultado()
    (oferecida,) = [
        t for t in ia.corpos[0]["tools"] if t["function"]["name"] == "consultar_inadimplencia"
    ]
    assert "relatorio" in oferecida["function"]["parameters"]["properties"]
    # a pergunta seguinte sabe que a tabela foi mostrada
    assert (
        "Tabela mostrada na tela: Clientes em atraso" in (r["estado"]["historico"][-1]["resposta"])
    )

    ia.roteiro = [pedir(("consultar_inadimplencia", {})), texto("1 cliente em atraso.")]
    r = perguntar(dono, "quantos clientes estão em atraso?")
    assert r["relatorios"] == []
