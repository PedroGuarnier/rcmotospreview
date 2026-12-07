"""Minha área (área pessoal): liberação pelo dono, privacidade entre pessoas (inclusive o dono),
histórico separado, nada nos números da loja, recorrentes, avisos, comprovante, baixar e apagar."""

import io
import re
from datetime import date, timedelta
from pathlib import Path

from openpyxl import load_workbook
from sqlalchemy import func, select

from app import area_pessoal
from app.config import obter_config
from app.models import AuditLog, HistoricoPessoal, LancamentoPessoal, Perfil
from app.tempo import hoje
from tests.conftest import SENHA, SessionLocal, cliente_logado, criar_usuario

PDF = b"%PDF-1.4\n1 0 obj << /Type /Catalog >> endobj\ntrailer << /Root 1 0 R >>\n%%EOF\n"


def _pessoa(perfil: Perfil = Perfil.vendedor, email: str | None = None, **campos):
    usuario = criar_usuario(
        perfil, email=email or f"{perfil.value}-area@teste.com", acesso_area_pessoal=True, **campos
    )
    return usuario, cliente_logado(usuario)


def _categoria(api, nome: str, tipo: str = "despesa") -> int:
    return next(
        c["id"]
        for c in api.get("/minha-area/categorias").json()
        if c["nome"] == nome and c["tipo"] == tipo
    )


def _lancar(api, **campos) -> dict:
    corpo = {"descricao": "Conta de luz de casa", "valor": "312.40", **campos}
    if "categoria_id" not in corpo and "veiculo_id" not in corpo:
        corpo["categoria_id"] = _categoria(api, "Contas da casa", corpo.get("tipo", "despesa"))
    r = api.post("/minha-area/lancamentos", json=corpo)
    assert r.status_code == 201, r.text
    return r.json()


# ---------- liberação


def test_area_fechada_sem_liberacao_e_aberta_com_ela(dono, gerente, vendedor, anonimo):
    # Ninguém tem por padrão nos testes (nem o dono criado direto no banco).
    for api in (dono, gerente, vendedor):
        assert "area_pessoal" not in api.get("/auth/eu").json()["permissoes"]
        r = api.get("/minha-area/resumo")
        assert r.status_code == 403
        assert "não está liberada" in r.json()["detail"]
    assert anonimo.get("/minha-area/resumo").status_code == 401

    # O dono libera para o vendedor em Equipe.
    vendedor_id = vendedor.get("/auth/eu").json()["id"]
    r = dono.patch(f"/usuarios/{vendedor_id}", json={"acesso_area_pessoal": True})
    assert r.status_code == 200 and r.json()["acesso_area_pessoal"] is True
    assert "area_pessoal" in vendedor.get("/auth/eu").json()["permissoes"]
    assert vendedor.get("/minha-area/resumo").status_code == 200
    # ...e o dono continua sem a dele até ligar para si.
    assert dono.get("/minha-area/resumo").status_code == 403
    eu = dono.get("/auth/eu").json()
    assert (
        dono.patch(f"/usuarios/{eu['id']}", json={"acesso_area_pessoal": True}).status_code == 200
    )
    assert dono.get("/minha-area/resumo").status_code == 200
    # Só quem gere a equipe liga e desliga.
    assert (
        gerente.patch(f"/usuarios/{vendedor_id}", json={"acesso_area_pessoal": False}).status_code
        == 403
    )


def test_dono_novo_entra_liberado_e_outros_nao(dono):
    criar = {"senha": "senha-forte-123", "nome": "Fulano"}
    r = dono.post("/usuarios", json={**criar, "email": "d2@teste.com", "perfil": "dono"})
    assert r.json()["acesso_area_pessoal"] is True
    r = dono.post("/usuarios", json={**criar, "email": "v2@teste.com", "perfil": "vendedor"})
    assert r.json()["acesso_area_pessoal"] is False
    r = dono.post(
        "/usuarios",
        json={**criar, "email": "v3@teste.com", "perfil": "vendedor", "acesso_area_pessoal": True},
    )
    assert r.json()["acesso_area_pessoal"] is True


def test_desligar_esconde_e_nao_apaga(dono):
    usuario, api = _pessoa()
    _lancar(api)
    assert (
        dono.patch(f"/usuarios/{usuario.id}", json={"acesso_area_pessoal": False}).status_code
        == 200
    )
    assert api.get("/minha-area/lancamentos").status_code == 403
    with SessionLocal() as db:
        assert db.scalar(select(func.count(LancamentoPessoal.id))) == 1  # guardado
    dono.patch(f"/usuarios/{usuario.id}", json={"acesso_area_pessoal": True})
    assert len(api.get("/minha-area/lancamentos").json()["itens"]) == 1  # voltou


# ---------- privacidade


def test_ninguem_ve_a_area_de_outra_pessoa_nem_o_dono():
    _, thiago = _pessoa(Perfil.dono, "thiago@teste.com")
    _, ana = _pessoa(Perfil.vendedor, "ana@teste.com")
    conta = _lancar(thiago, descricao="Escola das crianças", valor="1800.00")
    veiculo = thiago.post("/minha-area/veiculos", json={"descricao": "Hilux prata"}).json()
    recorrente = thiago.post(
        "/minha-area/recorrentes",
        json={
            "descricao": "Aluguel de casa",
            "valor": "2500",
            "dia": 10,
            "categoria_id": _categoria(thiago, "Moradia"),
        },
    ).json()
    categoria = _categoria(thiago, "Lazer")

    # A Ana (e qualquer outra pessoa) não vê nada do Thiago: listas vazias e 404 por id.
    assert ana.get("/minha-area/lancamentos").json()["itens"] == []
    assert ana.get("/minha-area/veiculos").json() == []
    assert ana.get("/minha-area/recorrentes").json() == []
    assert ana.get("/minha-area/historico").json() == []
    assert ana.get("/minha-area/resumo").json()["totais"]["saidas"] == "0.00"
    for caminho in (
        f"/minha-area/lancamentos/{conta['id']}",
        f"/minha-area/lancamentos/{conta['id']}/comprovante",
        f"/minha-area/veiculos/{veiculo['id']}",
    ):
        assert ana.get(caminho).status_code == 404
    assert (
        ana.patch(f"/minha-area/lancamentos/{conta['id']}", json={"valor": "1"}).status_code == 404
    )
    assert ana.delete(f"/minha-area/lancamentos/{conta['id']}").status_code == 404
    assert (
        ana.patch(f"/minha-area/recorrentes/{recorrente['id']}", json={"valor": "1"}).status_code
        == 404
    )
    assert ana.delete(f"/minha-area/veiculos/{veiculo['id']}").status_code == 404
    assert ana.patch(f"/minha-area/categorias/{categoria}", json={"nome": "X"}).status_code == 404
    # Nem usar a categoria ou o veículo do Thiago num lançamento dela.
    r = ana.post(
        "/minha-area/lancamentos", json={"descricao": "x", "valor": "1", "categoria_id": categoria}
    )
    assert r.status_code == 422
    r = ana.post(
        "/minha-area/lancamentos",
        json={"descricao": "x", "valor": "1", "veiculo_id": veiculo["id"]},
    )
    assert r.status_code == 422
    # O que ela exporta é só dela.
    livro = load_workbook(io.BytesIO(ana.get("/minha-area/exportar").content))
    assert livro["Lançamentos"].max_row == 1
    # E o Thiago continua com tudo.
    assert thiago.get(f"/minha-area/lancamentos/{conta['id']}").json()["valor"] == "1800.00"


def test_outro_dono_tambem_nao_ve():
    _, thiago = _pessoa(Perfil.dono, "thiago@teste.com")
    _, socio = _pessoa(Perfil.dono, "socio@teste.com")
    conta = _lancar(thiago)
    assert socio.get(f"/minha-area/lancamentos/{conta['id']}").status_code == 404
    assert socio.get("/minha-area/lancamentos").json()["itens"] == []


def test_historico_pessoal_fica_fora_do_historico_da_loja(dono):
    _, api = _pessoa()
    conta = _lancar(api, descricao="Plano de saúde")
    api.patch(f"/minha-area/lancamentos/{conta['id']}", json={"valor": "450.00"})
    api.delete(f"/minha-area/lancamentos/{conta['id']}")
    api.post("/minha-area/veiculos", json={"descricao": "Corolla"})

    # Nada da área pessoal no audit log (o Histórico que o dono vê)...
    with SessionLocal() as db:
        assert (
            db.scalar(
                select(func.count(AuditLog.id)).where(AuditLog.resumo.ilike("%Plano de saúde%"))
            )
            == 0
        )
        assert (
            db.scalar(select(func.count(AuditLog.id)).where(AuditLog.resumo.ilike("%Corolla%")))
            == 0
        )
        assert db.scalar(select(func.count(HistoricoPessoal.id))) >= 4
    eventos = dono.get("/historico?limite=200").json()
    assert not [
        e for e in eventos if "saúde" in (e["resumo"] or "") or "Corolla" in (e["resumo"] or "")
    ]
    # ...e a própria pessoa vê o dela, com o que mudou.
    meus = api.get("/minha-area/historico").json()
    acoes = [(e["acao"], e["entidade"]) for e in meus]
    assert ("criou", "lancamento") in acoes and ("excluiu", "lancamento") in acoes
    alterou = next(e for e in meus if e["acao"] == "alterou")
    assert alterou["alteracoes"]["valor"] == {"de": "312.40", "para": "450.00"}
    assert "usuario_id" not in (meus[-1]["alteracoes"] or {})


def test_nada_entra_nos_numeros_da_loja(dono):
    dono_id = dono.get("/auth/eu").json()["id"]
    dono.patch(f"/usuarios/{dono_id}", json={"acesso_area_pessoal": True})
    mes = hoje().strftime("%Y-%m")
    antes = {
        "painel": dono.get("/painel").json(),
        "resultado": dono.get(f"/resultado?mes={mes}").json(),
        "despesas": dono.get(f"/despesas?mes={mes}").json()["total"],
        "aportes": dono.get("/aportes").json()["total"],
        "abas": dono.get(f"/relatorios/contador/abas?mes={mes}").json(),
    }
    _lancar(dono, valor="9999.00", data_pagamento=hoje().isoformat())
    _lancar(
        dono,
        tipo="receita",
        descricao="Salário",
        valor="20000.00",
        categoria_id=_categoria(dono, "Salário e pró-labore", "receita"),
    )
    depois = {
        "painel": dono.get("/painel").json(),
        "resultado": dono.get(f"/resultado?mes={mes}").json(),
        "despesas": dono.get(f"/despesas?mes={mes}").json()["total"],
        "aportes": dono.get("/aportes").json()["total"],
        "abas": dono.get(f"/relatorios/contador/abas?mes={mes}").json(),
    }
    assert depois == antes


def test_modulos_da_loja_nao_leem_as_tabelas_pessoais():
    """Garantia de código: só a própria área (e o histórico/agendador/modelos) conhece as
    tabelas pessoais. Se outro módulo (painel, IA, relatórios…) passar a ler, este teste avisa."""
    raiz = Path(area_pessoal.__file__).parent
    permitidos = {"area_pessoal.py", "models.py", "audit.py", "tarefas.py", "schemas.py"}
    nomes = re.compile(
        r"\b(LancamentoPessoal|RecorrentePessoal|VeiculoPessoal|CategoriaPessoal|HistoricoPessoal|pessoal_\w+)\b"
    )
    for arquivo in raiz.rglob("*.py"):
        if arquivo.name in permitidos and arquivo.parent.name in {"app", "rotas"}:
            continue
        assert not nomes.search(arquivo.read_text(encoding="utf-8")), arquivo


# ---------- lançamentos, categorias e resumo


def test_lancamento_resumo_e_categoria_por_tipo():
    _, api = _pessoa()
    dia = hoje()
    _lancar(api, valor="300.00", data_pagamento=dia.isoformat())
    _lancar(api, valor="200.00", vencimento=(dia - timedelta(days=2)).isoformat())
    _lancar(
        api,
        tipo="receita",
        descricao="Salário",
        valor="5000.00",
        categoria_id=_categoria(api, "Salário e pró-labore", "receita"),
        data_pagamento=dia.isoformat(),
    )
    # Categoria de receita num lançamento de despesa: recusado.
    r = api.post(
        "/minha-area/lancamentos",
        json={
            "descricao": "x",
            "valor": "1",
            "categoria_id": _categoria(api, "Rendimentos", "receita"),
        },
    )
    assert r.status_code == 422
    resumo = api.get("/minha-area/resumo").json()
    t = resumo["totais"]
    # (o mês do vencido pode ser o anterior, se hoje for dia 1 ou 2)
    assert t["entradas"] == "5000.00" and t["recebido"] == "5000.00"
    assert t["pago"] == "300.00"
    assert resumo["alertas"]["urgentes"] == 1
    assert resumo["alertas"]["itens"][0]["gravidade"] == "vencido"
    assert resumo["saidas_por_categoria"][0]["categoria"]["nome"] == "Contas da casa"
    assert len(resumo["por_mes"]) == 6
    assert resumo["vazio"] is False
    # pagar hoje tira do aviso
    vencida = resumo["alertas"]["itens"][0]["lancamento"]
    r = api.patch(
        f"/minha-area/lancamentos/{vencida['id']}", json={"data_pagamento": dia.isoformat()}
    )
    assert r.json()["quitado"] is True
    assert api.get("/minha-area/alertas").json()["quantidade"] == 0


def test_mes_acompanha_o_vencimento():
    _, api = _pessoa()
    venc = date(2030, 3, 15)
    criado = _lancar(api, vencimento=venc.isoformat())
    assert criado["competencia"] == "2030-03"
    r = api.patch(f"/minha-area/lancamentos/{criado['id']}", json={"vencimento": "2030-05-02"})
    assert r.json()["competencia"] == "2030-05"
    r = api.patch(
        f"/minha-area/lancamentos/{criado['id']}",
        json={"data_pagamento": (hoje() + timedelta(days=1)).isoformat()},
    )
    assert r.status_code == 422  # pagamento no futuro


def test_categorias_proprias(dono):
    _, api = _pessoa()
    r = api.post("/minha-area/categorias", json={"tipo": "despesa", "nome": "Pet"})
    assert r.status_code == 201
    assert (
        api.post("/minha-area/categorias", json={"tipo": "despesa", "nome": "pet"}).status_code
        == 409
    )
    # o mesmo nome em receita pode
    assert (
        api.post("/minha-area/categorias", json={"tipo": "receita", "nome": "Pet"}).status_code
        == 201
    )
    pet = r.json()["id"]
    _lancar(api, categoria_id=pet)
    assert api.delete(f"/minha-area/categorias/{pet}").status_code == 409  # em uso: desativa
    assert api.patch(f"/minha-area/categorias/{pet}", json={"ativa": False}).status_code == 200
    r = api.post(
        "/minha-area/lancamentos", json={"descricao": "x", "valor": "1", "categoria_id": pet}
    )
    assert r.status_code == 422
    # Categorias da área pessoal não aparecem nas despesas da loja.
    assert "Pet" not in [c["nome"] for c in dono.get("/despesas/categorias").json()]


# ---------- veículos e avisos


def test_veiculo_com_ipva_avisa_15_7_e_no_dia():
    _, api = _pessoa()
    dia = hoje()
    v = api.post(
        "/minha-area/veiculos",
        json={"tipo": "carro", "descricao": "Hilux prata", "placa": "abc1d23", "ano": 2021},
    )
    assert v.status_code == 201, v.text
    v = v.json()
    assert v["placa"] == "ABC1D23"

    def item(nome, dias, valor="100"):
        # Sem categoria: o gasto do veículo vai para "Veículos".
        return _lancar(
            api,
            veiculo_id=v["id"],
            item_veiculo=nome,
            descricao=nome.upper(),
            valor=valor,
            vencimento=(dia + timedelta(days=dias)).isoformat(),
        )

    ipva = item("ipva", 15, "1890.00")
    assert ipva["categoria"]["nome"] == "Veículos"
    item("seguro", 7)
    item("licenciamento", 0)
    item("revisao", 16)  # ainda fora da janela
    luz = _lancar(api, vencimento=(dia + timedelta(days=8)).isoformat())  # conta: só 7 dias

    alertas = api.get("/minha-area/alertas").json()
    gravidades = {a["lancamento"]["descricao"]: a["gravidade"] for a in alertas["itens"]}
    assert gravidades == {"IPVA": "quinzena", "SEGURO": "semana", "LICENCIAMENTO": "hoje"}
    assert luz["id"] not in [a["lancamento"]["id"] for a in alertas["itens"]]
    assert alertas["urgentes"] == 1

    detalhe = api.get(f"/minha-area/veiculos/{v['id']}").json()
    assert [p["descricao"] for p in detalhe["proximos"]] == [
        "LICENCIAMENTO",
        "SEGURO",
        "IPVA",
        "REVISAO",
    ]
    assert detalhe["pendentes"] == 4
    # Guardar (vendido): sai dos avisos, o histórico fica.
    api.patch(f"/minha-area/veiculos/{v['id']}", json={"ativo": False})
    assert api.get("/minha-area/alertas").json()["quantidade"] == 0
    assert len(api.get(f"/minha-area/veiculos/{v['id']}").json()["lancamentos"]) == 4


def test_item_de_veiculo_pede_veiculo_e_e_so_despesa():
    _, api = _pessoa()
    r = api.post(
        "/minha-area/lancamentos",
        json={
            "descricao": "IPVA",
            "valor": "1",
            "item_veiculo": "ipva",
            "categoria_id": _categoria(api, "Veículos"),
        },
    )
    assert r.status_code == 422
    v = api.post("/minha-area/veiculos", json={"descricao": "CG"}).json()
    r = api.post(
        "/minha-area/lancamentos",
        json={
            "tipo": "receita",
            "descricao": "x",
            "valor": "1",
            "veiculo_id": v["id"],
            "item_veiculo": "ipva",
            "categoria_id": _categoria(api, "Outras", "receita"),
        },
    )
    assert r.status_code == 422


def test_excluir_veiculo_mantem_os_lancamentos():
    _, api = _pessoa()
    v = api.post("/minha-area/veiculos", json={"descricao": "CG"}).json()
    conta = _lancar(api, veiculo_id=v["id"], item_veiculo="revisao", descricao="Revisão")
    assert api.delete(f"/minha-area/veiculos/{v['id']}").status_code == 204
    depois = api.get(f"/minha-area/lancamentos/{conta['id']}").json()
    assert depois["veiculo"] is None and depois["item_veiculo"] is None


# ---------- recorrentes


def test_recorrente_lanca_uma_vez_por_mes_e_so_de_quem_tem_a_area(dono):
    usuario, api = _pessoa()
    dia = hoje()
    inicio = (dia.replace(day=1) - timedelta(days=40)).replace(day=1)  # dois meses atrás
    r = api.post(
        "/minha-area/recorrentes",
        json={
            "tipo": "receita",
            "descricao": "Aluguel do apartamento",
            "valor": "1500",
            "dia": 5,
            "categoria_id": _categoria(api, "Aluguel recebido", "receita"),
            "inicio": inicio.strftime("%Y-%m"),
        },
    )
    assert r.status_code == 201, r.text
    with SessionLocal() as db:
        assert db.scalar(select(func.count(LancamentoPessoal.id))) == 3
        # agendador de novo: não duplica
        assert area_pessoal.gerar_recorrentes(db, dia) == 0
    # Área desligada: o agendador não lança; ao religar e abrir, os meses aparecem.
    dono.patch(f"/usuarios/{usuario.id}", json={"acesso_area_pessoal": False})
    with SessionLocal() as db:
        assert area_pessoal.gerar_recorrentes(db, date(dia.year + 1, dia.month, 1)) == 0
    dono.patch(f"/usuarios/{usuario.id}", json={"acesso_area_pessoal": True})
    assert api.get("/minha-area/resumo").status_code == 200
    with SessionLocal() as db:
        assert db.scalar(select(func.count(LancamentoPessoal.id))) == 3


def test_ciclo_do_agendador_gera_a_area_pessoal():
    from app import tarefas

    _, api = _pessoa()
    api.post(
        "/minha-area/recorrentes",
        json={
            "descricao": "Internet de casa",
            "valor": "120",
            "dia": 20,
            "categoria_id": _categoria(api, "Contas da casa"),
        },
    )
    feito = tarefas.ciclo(conciliar_agora=False)
    assert feito["pessoal"] == 0  # o deste mês já saiu ao criar


# ---------- comprovante, baixar e apagar tudo


def test_comprovante_privado_so_da_pessoa():
    usuario, api = _pessoa()
    _, outra = _pessoa(Perfil.gerente, "outra@teste.com")
    conta = _lancar(api)
    r = api.post(
        f"/minha-area/lancamentos/{conta['id']}/comprovante",
        files={"arquivo": ("boleto.pdf", PDF, "application/pdf")},
    )
    assert r.status_code == 200 and r.json()["comprovante"] is True
    with SessionLocal() as db:
        relativo = db.get(LancamentoPessoal, conta["id"]).comprovante_arquivo
    assert relativo.startswith(f"pessoal/{usuario.id}/")
    assert (obter_config().comprovantes_dir / relativo).is_file()
    baixado = api.get(f"/minha-area/lancamentos/{conta['id']}/comprovante")
    assert baixado.status_code == 200 and baixado.content == PDF
    assert "no-store" in baixado.headers["cache-control"]
    assert outra.get(f"/minha-area/lancamentos/{conta['id']}/comprovante").status_code == 404


def test_exportar_xlsx_e_csv():
    _, api = _pessoa()
    _lancar(api, descricao='=HYPERLINK("x")')  # texto digitado não vira fórmula
    api.post("/minha-area/veiculos", json={"descricao": "Hilux"})
    r = api.get("/minha-area/exportar")
    assert r.status_code == 200 and "minha-area-" in r.headers["content-disposition"]
    livro = load_workbook(io.BytesIO(r.content))
    assert livro.sheetnames == ["Lançamentos", "Recorrentes", "Veículos"]
    assert livro["Lançamentos"]["D2"].data_type == "s"
    assert livro["Veículos"]["A2"].value == "Hilux"
    csv = api.get("/minha-area/exportar?formato=csv")
    assert csv.status_code == 200 and "'=HYPERLINK" in csv.content.decode("utf-8-sig")


def test_apagar_tudo_pede_senha_e_palavra():
    usuario, api = _pessoa()
    _, outra = _pessoa(Perfil.gerente, "outra@teste.com")
    conta = _lancar(api)
    api.post(
        f"/minha-area/lancamentos/{conta['id']}/comprovante",
        files={"arquivo": ("boleto.pdf", PDF, "application/pdf")},
    )
    _lancar(outra)
    with SessionLocal() as db:
        relativo = db.get(LancamentoPessoal, conta["id"]).comprovante_arquivo
    caminho = obter_config().comprovantes_dir / relativo

    r = api.post("/minha-area/apagar-tudo", json={"senha": SENHA, "confirmacao": "sim"})
    assert r.status_code == 422
    r = api.post("/minha-area/apagar-tudo", json={"senha": "errada", "confirmacao": "APAGAR"})
    assert r.status_code == 422
    r = api.post("/minha-area/apagar-tudo", json={"senha": SENHA, "confirmacao": "apagar"})
    assert r.status_code == 204
    assert not caminho.exists()
    with SessionLocal() as db:
        restantes = db.scalars(select(LancamentoPessoal.usuario_id)).all()
        assert usuario.id not in restantes and len(restantes) == 1  # a da outra pessoa fica
        assert (
            db.scalar(
                select(func.count(HistoricoPessoal.id)).where(
                    HistoricoPessoal.usuario_id == usuario.id
                )
            )
            == 0
        )
    # A área continua liberada, vazia, com as categorias padrão de novo.
    resumo = api.get("/minha-area/resumo").json()
    assert resumo["vazio"] is True
