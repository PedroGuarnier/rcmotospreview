"""Importação do BNDV (sistema anterior): clientes, histórico de compras e conferência do estoque.

Planilhas montadas aqui com dados inventados (nada de dado real nos testes).
"""

import io
import zipfile
from datetime import date, datetime

import openpyxl
from sqlalchemy import select

from app.importacao_bndv import separar_descricao
from app.models import AuditLog, Cliente, CompraAnterior, TipoVeiculo, Venda
from tests.asaas_falso import gerar_cpf
from tests.conftest import novo_veiculo

CPF_ANA = gerar_cpf(111)
CPF_BETO = gerar_cpf(222)

CAB_CLIENTES = [
    "Razão Social", "Nome Fantasia", "CPF/CNPJ", "RG/IE", "Telefone Comercial",
    "Telefone Residencial", "Celular", "Email", "Data de Nascimento",
    "Como Conheceu a Loja?", "Endereço", "Número", "Complemento", "Bairro", "CEP",
    "Cidade", "UF", "Status", "Data Última Venda",
]  # fmt: skip
CAB_VEICULOS = [
    "Nº", "Data de cadastro", "Placa", "Veículo", "Situação", "Data da venda", "Comprador",
    "Planilha",
]  # fmt: skip


def _cliente(nome, cpf, celular="", **extra):
    linha = dict.fromkeys(CAB_CLIENTES, "")
    linha.update({"Razão Social": nome, "CPF/CNPJ": cpf, "Celular": celular, **extra})
    return [linha[c] for c in CAB_CLIENTES]


def _xlsx(abas: dict[str, list[list]]) -> bytes:
    livro = openpyxl.Workbook()
    livro.remove(livro.active)
    for nome, linhas in abas.items():
        aba = livro.create_sheet(nome)
        for linha in linhas:
            aba.append(linha)
    saida = io.BytesIO()
    livro.save(saida)
    return saida.getvalue()


def planilha_clientes() -> bytes:
    return _xlsx(
        {
            "Clientes": [
                CAB_CLIENTES,
                _cliente(
                    "Ana Teste da Silva",
                    CPF_ANA,
                    "(86) 99999-1111",
                    **{
                        "Telefone Residencial": "(86) 3222-1111",
                        "Email": "ANA@EXEMPLO.COM",
                        "Data de Nascimento": "05/03/1990",
                        "Como Conheceu a Loja?": "INSTAGRAM",
                        "Cidade": "Teresina",
                        "UF": "PI",
                        "RG/IE": "1234567",
                    },
                ),
                _cliente("Beto Exemplo", CPF_BETO, "(86) 98888-2222"),
                _cliente("Caio Sem Documento", "123", "(86) 97777-3333"),
            ]
        }
    )


def planilha_veiculos() -> bytes:
    d = datetime
    return _xlsx(
        {
            "Contagem": [["Situação", "Total"], ["Vendido", 3]],
            "Veículos": [
                CAB_VEICULOS,
                [1, d(2024, 1, 2), "QRS1A23", "Honda CG 160 FAN CG 160 FAN/FLEX", "Vendido",
                 d(2024, 2, 1), "Ana Teste da Silva", "x"],
                [2, d(2024, 3, 2), "Sem placa", "Honda POP 110I ES", "Vendido",
                 d(2024, 4, 1), "ANA TESTE DA SILVA", "x"],
                [3, d(2024, 5, 2), "TUV2B34", "Fiat Uno Way 1.0", "Vendido",
                 d(2024, 6, 1), "Pessoa Que Não Está", "x"],
                [4, d(2026, 11, 1), "XYZ3C45", "Honda POP POP 110I", "Em estoque", None, None,
                 "x"],
                [5, d(2026, 11, 2), "WVU4D56", "Yamaha YBR 125 FACTOR K", "Em compra", None,
                 None, "x"],
                [6, d(2026, 11, 3), "inválida", "Honda CG 125", "Em estoque", None, None, "x"],
            ],
        }
    )  # fmt: skip


def _arquivos():
    return [
        ("arquivos", ("clientes.xlsx", planilha_clientes(), "application/octet-stream")),
        ("arquivos", ("veiculos.xlsx", planilha_veiculos(), "application/octet-stream")),
    ]


def test_previa_nao_grava_e_importar_grava(dono, db):
    r = dono.post("/bndv/previa", files=_arquivos())
    assert r.status_code == 200, r.text
    previa = r.json()
    assert previa["gravado"] is False
    assert previa["clientes_novos"] == 3
    assert previa["clientes_sem_documento"] == 1
    assert previa["compras_novas"] == 3
    assert previa["compras_sem_cliente"] == 1
    assert previa["estoque_para_conferir"] == 2
    assert any("ficaram de fora" in a for a in previa["avisos"])
    assert db.scalar(select(Cliente).limit(1)) is None

    r = dono.post("/bndv/importar", files=_arquivos())
    assert r.status_code == 200, r.text
    feito = r.json()
    assert feito["gravado"] is True
    assert {k: v for k, v in feito.items() if k != "gravado"} == {
        k: v for k, v in previa.items() if k != "gravado"
    }

    ana = db.scalar(select(Cliente).where(Cliente.cpf_cnpj == CPF_ANA))
    assert ana.telefone == "86999991111"
    assert ana.telefone2 == "8632221111"
    assert ana.email == "ana@exemplo.com"
    assert ana.data_nascimento == date(1990, 3, 5)
    assert ana.como_conheceu == "Instagram"
    caio = db.scalar(select(Cliente).where(Cliente.nome == "Caio Sem Documento"))
    assert caio.cpf_cnpj is None

    compras = db.scalars(select(CompraAnterior).order_by(CompraAnterior.data_venda)).all()
    assert [c.cliente_id for c in compras] == [ana.id, ana.id, None]
    assert compras[1].placa is None  # "Sem placa" entra no histórico
    # nada disto é venda (fora de faturamento, lucro, comissão, painel)
    assert db.scalar(select(Venda).limit(1)) is None
    # tudo no Histórico, com quem importou
    assert db.scalar(select(AuditLog).where(AuditLog.entidade == "compra_anterior").limit(1))


def test_importar_de_novo_nao_repete_e_nao_sobrescreve(dono, db):
    dono.post("/bndv/importar", files=_arquivos())
    ana = db.scalar(select(Cliente).where(Cliente.cpf_cnpj == CPF_ANA))
    r = dono.patch(f"/clientes/{ana.id}", json={"email": "nova@exemplo.com"})
    assert r.status_code == 200, r.text

    r = dono.post("/bndv/importar", files=_arquivos())
    assert r.status_code == 200, r.text
    resumo = r.json()
    assert resumo["clientes_novos"] == 0
    assert resumo["compras_novas"] == 0
    assert resumo["compras_ja_importadas"] == 3
    assert resumo["estoque_ja_importado"] == 2
    db.expire_all()
    assert db.get(Cliente, ana.id).email == "nova@exemplo.com"  # não sobrescreve
    assert len(db.scalars(select(Cliente)).all()) == 3


def test_cliente_que_ja_existe_so_ganha_o_que_falta(dono, db):
    db.add(Cliente(nome="Beto Exemplo", cpf_cnpj=CPF_BETO, telefone="86911112222"))
    db.commit()
    resumo = dono.post("/bndv/importar", files=_arquivos()).json()
    assert resumo["clientes_novos"] == 2
    assert resumo["clientes_iguais"] == 1  # só tinha celular, e o celular já estava
    db.expire_all()
    beto = db.scalar(select(Cliente).where(Cliente.cpf_cnpj == CPF_BETO))
    assert beto.telefone == "86911112222"


def test_so_o_dono_importa(gerente, vendedor):
    assert gerente.post("/bndv/previa", files=_arquivos()).status_code == 403
    assert vendedor.post("/bndv/importar", files=_arquivos()).status_code == 403


def test_arquivo_que_nao_e_planilha(dono):
    r = dono.post("/bndv/previa", files=[("arquivos", ("x.xlsx", b"texto", "text/plain"))])
    assert r.status_code == 422
    assert "não é uma planilha" in r.json()["detail"]


def test_planilha_com_entidade_externa_e_recusada(dono):
    bruto = io.BytesIO(planilha_clientes())
    saida = io.BytesIO()
    with zipfile.ZipFile(bruto) as zin, zipfile.ZipFile(saida, "w") as zout:
        for item in zin.infolist():
            dados = zin.read(item)
            if item.filename == "xl/workbook.xml":
                dados = b'<!DOCTYPE x [<!ENTITY e SYSTEM "file:///etc/passwd">]>' + dados
            zout.writestr(item, dados)
    r = dono.post(
        "/bndv/previa", files=[("arquivos", ("c.xlsx", saida.getvalue(), "application/zip"))]
    )
    assert r.status_code == 422
    assert "não aceito" in r.json()["detail"]


def test_planilha_sem_aba_do_bndv(dono):
    r = dono.post(
        "/bndv/previa",
        files=[("arquivos", ("o.xlsx", _xlsx({"Outra": [["a", "b"], [1, 2]]}), "x"))],
    )
    assert r.status_code == 422
    assert "Nenhuma aba do BNDV" in r.json()["detail"]


def test_ficha_do_cliente_mostra_historico_sem_valores_e_busca_por_placa(dono, vendedor, db):
    dono.post("/bndv/importar", files=_arquivos())
    ana = db.scalar(select(Cliente).where(Cliente.cpf_cnpj == CPF_ANA))
    ficha = vendedor.get(f"/clientes/{ana.id}/ficha").json()
    anteriores = ficha["compras_anteriores"]
    assert [a["placa"] for a in anteriores] == [None, "QRS1A23"]
    assert all("valor" not in a for a in anteriores)
    achados = vendedor.get("/clientes", params={"busca": "qrs-1a23"}).json()
    assert [c["id"] for c in achados] == [ana.id]


def test_conferencia_do_estoque(dono, gerente, vendedor, db):
    sem_placa = novo_veiculo(dono, placa=None, marca="Honda", modelo="Pop 110i", situacao="a_venda")
    novo_veiculo(dono, placa=None, marca="Yamaha", modelo="Fazer 250", chassi=None)
    dono.post("/bndv/importar", files=_arquivos())

    assert vendedor.get("/bndv/estoque").status_code == 403
    assert gerente.get("/bndv/estoque/pendentes").json() == {"pendentes": 2}
    lista = gerente.get("/bndv/estoque").json()
    pop, ybr = lista["itens"]
    assert pop["placa"] == "XYZ3C45" and pop["decisao"] == "pendente"
    assert pop["sugestao_id"] == sem_placa["id"]  # mesma marca, modelo parecido
    assert {c["id"] for c in lista["candidatos"]} >= {sem_placa["id"]}

    r = gerente.post(f"/bndv/estoque/{pop['id']}/ligar", json={"veiculo_id": sem_placa["id"]})
    assert r.status_code == 200, r.text
    assert r.json()["decisao"] == "ligado"
    assert dono.get(f"/veiculos/{sem_placa['id']}").json()["placa"] == "XYZ3C45"
    # já conferido
    r = gerente.post(f"/bndv/estoque/{pop['id']}/ignorar")
    assert r.status_code == 409

    assert gerente.get("/bndv/estoque/pendentes").json() == {"pendentes": 1}
    r = gerente.post(f"/bndv/estoque/{ybr['id']}/ignorar")
    assert r.json()["decisao"] == "ignorado"
    r = gerente.post(f"/bndv/estoque/{ybr['id']}/reabrir")
    assert r.json()["decisao"] == "pendente"
    r = gerente.post(f"/bndv/estoque/{ybr['id']}/cadastrar")
    assert r.status_code == 200, r.text
    criado = dono.get(f"/veiculos/{r.json()['veiculo_id']}").json()
    assert (criado["marca"], criado["modelo"], criado["placa"]) == (
        "Yamaha",
        "YBR 125 FACTOR K",
        "WVU4D56",
    )
    assert criado["situacao"] == "compra"  # "Em compra" no BNDV; nada vai sozinho ao site
    assert criado["valor_compra"] is None


def test_placa_que_ja_esta_no_sistema_entra_ligada(dono, db):
    veiculo = novo_veiculo(dono, placa="XYZ3C45")
    resumo = dono.post("/bndv/importar", files=_arquivos()).json()
    assert resumo["estoque_ja_no_sistema"] == 1
    itens = dono.get("/bndv/estoque").json()["itens"]
    ligado = next(i for i in itens if i["placa"] == "XYZ3C45")
    assert ligado["decisao"] == "ligado" and ligado["veiculo_id"] == veiculo["id"]


def test_separar_descricao():
    assert separar_descricao("Honda POP POP 110I") == (TipoVeiculo.moto, "Honda", "POP 110I")
    assert separar_descricao("Honda CG 150 FAN CG 150 FAN ESDI/FLEX") == (
        TipoVeiculo.moto,
        "Honda",
        "CG 150 FAN ESDI",
    )
    assert separar_descricao("Honda CB 300R CB 300R/ 300R FLEX")[2] == "CB 300R"
    assert separar_descricao("Volkswagen Golf 2.0 (Aut)")[0] == TipoVeiculo.carro
    assert separar_descricao("Honda Civic LXS 1.8")[0] == TipoVeiculo.carro


def test_painel_mostra_vendas_do_bndv_so_como_quantidade(dono, gerente, vendedor, db):
    from app.tempo import hoje

    dia = hoje()
    mes_passado = (
        date(dia.year - 1, 12, 10) if dia.month == 1 else date(dia.year, dia.month - 1, 10)
    )
    for i, quando in enumerate([dia, mes_passado, mes_passado, date(2015, 1, 5)]):
        db.add(
            CompraAnterior(
                comprador=f"Comprador {i}",
                placa=f"ABC1D{i:02d}",
                veiculo="Honda CG",
                data_venda=quando,
            )
        )
    db.commit()
    v = novo_veiculo(dono)
    venda = {
        "veiculo_id": v["id"],
        "cliente_novo": {"nome": "Rita"},
        "valor": "14000.00",
        "forma": "a_vista",
    }
    assert dono.post("/vendas", json=venda).status_code == 201

    r = gerente.get("/painel/historico")
    assert r.status_code == 200, r.text
    h = r.json()
    assert h["bndv_total"] == 4 and h["bndv_12_meses"] == 3
    assert h["bndv_primeira"] == "2015-01-05"
    assert len(h["meses"]) == 12
    atual, anterior = h["meses"][-1], h["meses"][-2]
    assert atual["mes"] == dia.strftime("%Y-%m") and atual == {**atual, "bndv": 1, "sistema": 1}
    assert anterior["bndv"] == 2 and anterior["sistema"] == 0
    # o faturamento do painel continua só com a venda do sistema
    assert dono.get("/painel").json()["mes_atual"]["total"]["vendas"] == 1
    assert vendedor.get("/painel/historico").status_code == 403
