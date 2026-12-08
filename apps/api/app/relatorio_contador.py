"""Relatório mensal para o contador: planilha .xlsx (uma aba por assunto) e .csv por aba.

Abas: Resumo, Vendas, Custos dos veículos, Despesas, Comissões, Recebimentos (parcelas pagas
confirmadas pelo Asaas) e Aportes (só para quem tem acesso aos aportes).

Valores saem como número (formato R$ na planilha; vírgula decimal no .csv), datas como data
(DD/MM/AAAA). Os números do Resumo são os mesmos do resultado do mês (`app/resultado.py`).

A planilha é gerada com o openpyxl (puro Python, maduro): o arquivo abre sem aviso de "reparo"
no Excel, no LibreOffice e no Google Planilhas, que é o que o contador usa.
"""

import csv
import io
from dataclasses import dataclass, field
from datetime import date, datetime
from decimal import Decimal

from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter
from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from app import resultado
from app.config import obter_config
from app.despesas import somar_meses, texto_mes
from app.models import (
    Aporte,
    Comissao,
    CustoVeiculo,
    Despesa,
    Parcela,
    SituacaoParcela,
    StatusComissao,
    StatusVenda,
    Usuario,
    Veiculo,
    Venda,
)
from app.permissoes import P, filtro_importadas, pode
from app.tempo import agora

ZERO = Decimal("0.00")
MESES = [
    "janeiro",
    "fevereiro",
    "março",
    "abril",
    "maio",
    "junho",
    "julho",
    "agosto",
    "setembro",
    "outubro",
    "novembro",
    "dezembro",
]
FORMA_VENDA = {
    "a_vista": "À vista",
    "financiado_banco": "Financiado (banco)",
    "parcelado_loja": "Parcelado na loja",
}
FORMA_DESPESA = {
    "pix": "Pix",
    "dinheiro": "Dinheiro",
    "boleto": "Boleto",
    "transferencia": "Transferência",
    "cartao_debito": "Cartão de débito",
    "cartao_credito": "Cartão de crédito",
    "debito_automatico": "Débito automático",
    "outra": "Outra",
}
TIPO_CUSTO = {
    "manutencao": "Manutenção",
    "documentacao": "Documentação",
    "debito": "Débito pago (IPVA, multa…)",
    "outro": "Outro",
}
REGRA = {
    "percentual_lucro": "% do lucro",
    "percentual_venda": "% da venda",
    "valor_fixo": "Valor fixo",
}
SITUACAO_COMISSAO = {"pendente": "Pendente", "paga": "Paga", "cancelada": "Cancelada"}


class Percentual(Decimal):
    """Número que sai com o formato de percentual (6,5 → 6,50%)."""


@dataclass
class Aba:
    slug: str
    nome: str  # nome da aba (até 31 caracteres)
    colunas: list[str]
    larguras: list[int]
    linhas: list[list] = field(default_factory=list)
    total: list | None = None  # linha de totais (só na planilha)


def nome_do_mes(mes: date) -> str:
    return f"{MESES[mes.month - 1]} de {mes.year}"


def _soma(linhas: list[list], indice: int) -> Decimal:
    return sum((linha[indice] or ZERO for linha in linhas), ZERO)


def _dia_local(momento: datetime | None) -> date | None:
    """Data no fuso da loja (o banco guarda em UTC: 21h30 de 30/11 aqui é 01/12 em UTC)."""
    return momento.astimezone(agora().tzinfo).date() if momento else None


def _cpf_cnpj(valor: str | None) -> str:
    if not valor:
        return ""
    if len(valor) == 11:
        return f"{valor[:3]}.{valor[3:6]}.{valor[6:9]}-{valor[9:]}"
    if len(valor) == 14:
        return f"{valor[:2]}.{valor[2:5]}.{valor[5:8]}/{valor[8:12]}-{valor[12:]}"
    return valor


def _placa(valor: str | None) -> str:
    return f"{valor[:3]}-{valor[3:]}" if valor else ""


def _tipo(veiculo: Veiculo) -> str:
    return "Moto" if veiculo.tipo.value == "moto" else "Carro"


def _veiculo(veiculo: Veiculo) -> str:
    partes = [veiculo.marca, veiculo.modelo]
    if veiculo.ano_modelo:
        partes.append(str(veiculo.ano_modelo))
    return " ".join(partes)


def montar(db: Session, mes: date, usuario: Usuario) -> list[Aba]:
    fim = somar_meses(mes, 1)
    abas: list[Aba] = []

    # ---------- Vendas
    vendas = db.scalars(
        select(Venda)
        .where(
            Venda.status == StatusVenda.ativa,
            Venda.importada.is_(False),  # importadas do Asaas: só na cobrança (Recebimentos)
            Venda.data_venda >= mes,
            Venda.data_venda < fim,
        )
        .options(
            selectinload(Venda.veiculo),
            selectinload(Venda.cliente),
            selectinload(Venda.vendedor),
            selectinload(Venda.comissao),
        )
        .order_by(Venda.data_venda, Venda.id)
    ).all()
    aba_vendas = Aba(
        "vendas",
        "Vendas",
        [
            "Nº da venda",
            "Data",
            "Veículo",
            "Tipo",
            "Placa",
            "Chassi",
            "RENAVAM",
            "Comprador",
            "CPF/CNPJ do comprador",
            "Vendedor",
            "Forma de pagamento",
            "Banco",
            "Entrada",
            "Parcelas",
            "Valor da venda",
            "Valor de compra",
            "Custos do veículo",
            "Lucro bruto",
            "Alíquota do imposto",
            "Imposto estimado",
            "Comissão",
        ],
        [10, 12, 28, 8, 10, 20, 13, 26, 20, 18, 18, 16, 14, 9, 15, 15, 15, 15, 10, 15, 14],
    )
    for v in vendas:
        comissao = (
            v.comissao.valor
            if v.comissao is not None and v.comissao.status != StatusComissao.cancelada
            else ZERO
        )
        aba_vendas.linhas.append(
            [
                v.id,
                v.data_venda,
                _veiculo(v.veiculo),
                _tipo(v.veiculo),
                _placa(v.veiculo.placa),
                v.veiculo.chassi or "",
                v.veiculo.renavam or "",
                v.cliente.nome,
                _cpf_cnpj(v.cliente.cpf_cnpj),
                v.vendedor.nome,
                FORMA_VENDA.get(v.forma.value, v.forma.value),
                v.banco or "",
                v.entrada,
                v.numero_parcelas,
                v.valor,
                v.valor_compra,
                v.total_custos,
                v.lucro,
                Percentual(v.imposto_aliquota),
                v.imposto,
                comissao,
            ]
        )
    linhas = aba_vendas.linhas
    aba_vendas.total = [
        "Total",
        None,
        f"{len(linhas)} {'venda' if len(linhas) == 1 else 'vendas'}",
        *([None] * 9),
        _soma(linhas, 12),
        None,
        *(_soma(linhas, i) for i in (14, 15, 16, 17)),
        None,
        _soma(linhas, 19),
        _soma(linhas, 20),
    ]

    # ---------- Custos dos veículos (lançados no mês)
    custos = db.scalars(
        select(CustoVeiculo)
        .where(CustoVeiculo.data >= mes, CustoVeiculo.data < fim)
        .options(selectinload(CustoVeiculo.veiculo))
        .order_by(CustoVeiculo.data, CustoVeiculo.id)
    ).all()
    aba_custos = Aba(
        "custos",
        "Custos dos veículos",
        ["Data", "Veículo", "Placa", "Tipo de custo", "Descrição", "Valor"],
        [12, 28, 10, 24, 36, 15],
    )
    for c in custos:
        aba_custos.linhas.append(
            [
                c.data,
                _veiculo(c.veiculo),
                _placa(c.veiculo.placa),
                TIPO_CUSTO.get(c.tipo.value, c.tipo.value),
                c.descricao,
                c.valor,
            ]
        )
    aba_custos.total = ["Total", None, None, None, None, _soma(aba_custos.linhas, 5)]

    # ---------- Despesas (pela competência)
    despesas = db.scalars(
        select(Despesa)
        .where(Despesa.competencia == mes)
        .options(selectinload(Despesa.categoria))
        .order_by(Despesa.categoria_id, Despesa.vencimento, Despesa.id)
    ).all()
    aba_despesas = Aba(
        "despesas",
        "Despesas",
        [
            "Competência",
            "Categoria",
            "Descrição",
            "Vencimento",
            "Data de pagamento",
            "Forma",
            "Valor",
            "Situação",
            "Recorrente",
            "Comprovante",
            "Observação",
        ],
        [12, 20, 32, 12, 12, 16, 15, 10, 11, 12, 36],
    )
    for d in despesas:
        aba_despesas.linhas.append(
            [
                d.competencia.strftime("%m/%Y"),
                d.categoria.nome,
                d.descricao,
                d.vencimento,
                d.data_pagamento,
                FORMA_DESPESA.get(d.forma.value, d.forma.value) if d.forma else "",
                d.valor,
                "Paga" if d.paga else "A pagar",
                "Sim" if d.recorrente_id else "Não",
                "Sim" if d.comprovante_arquivo else "Não",
                d.observacao or "",
            ]
        )
    aba_despesas.total = ["Total", *([None] * 5), _soma(aba_despesas.linhas, 6), *([None] * 4)]

    # ---------- Comissões (das vendas do mês)
    comissoes = db.scalars(
        select(Comissao)
        .join(Comissao.venda)
        .where(
            Venda.status == StatusVenda.ativa,
            Venda.data_venda >= mes,
            Venda.data_venda < fim,
            Comissao.status != StatusComissao.cancelada,
        )
        .options(
            selectinload(Comissao.vendedor),
            selectinload(Comissao.venda).selectinload(Venda.veiculo),
        )
        .order_by(Venda.data_venda, Comissao.id)
    ).all()
    aba_comissoes = Aba(
        "comissoes",
        "Comissões",
        [
            "Nº da venda",
            "Data da venda",
            "Vendedor",
            "Veículo",
            "Regra",
            "Valor da venda",
            "Comissão",
            "Situação",
            "Paga em",
        ],
        [10, 12, 20, 28, 12, 15, 14, 11, 12],
    )
    for c in comissoes:
        aba_comissoes.linhas.append(
            [
                c.venda_id,
                c.venda.data_venda,
                c.vendedor.nome,
                _veiculo(c.venda.veiculo),
                REGRA.get(c.regra.value, c.regra.value),
                c.venda.valor,
                c.valor,
                SITUACAO_COMISSAO.get(c.status.value, c.status.value),
                _dia_local(c.paga_em),
            ]
        )
    aba_comissoes.total = [
        "Total",
        *([None] * 4),
        _soma(aba_comissoes.linhas, 5),
        _soma(aba_comissoes.linhas, 6),
        None,
        None,
    ]

    # ---------- Recebimentos (parcelas pagas no mês, confirmadas pelo Asaas)
    parcelas = db.scalars(
        select(Parcela)
        .join(Parcela.venda)
        .where(
            Parcela.situacao == SituacaoParcela.paga,
            Parcela.pago_em >= mes,
            Parcela.pago_em < fim,
            filtro_importadas(usuario),
        )
        .options(
            selectinload(Parcela.cobranca),
            selectinload(Parcela.venda).selectinload(Venda.cliente),
            selectinload(Parcela.venda).selectinload(Venda.veiculo),
        )
        .order_by(Parcela.pago_em, Parcela.venda_id, Parcela.numero)
    ).all()
    aba_recebimentos = Aba(
        "recebimentos",
        "Recebimentos",
        [
            "Data do pagamento",
            "Nº da venda",
            "Cliente",
            "CPF/CNPJ",
            "Veículo",
            "Parcela",
            "Vencimento",
            "Valor da parcela",
            "Valor pago",
            "Cobrança no Asaas",
            "Situação no Asaas",
            "Observação",
        ],
        [12, 10, 26, 18, 28, 16, 12, 15, 15, 22, 16, 26],
    )
    for p in parcelas:
        origem = f"{p.numero}ª"
        if p.acordo_id and p.acordo_numero:
            origem = f"Acordo, {p.acordo_numero}ª"
        aba_recebimentos.linhas.append(
            [
                p.pago_em,
                p.venda_id,
                p.venda.cliente.nome,
                _cpf_cnpj(p.venda.cliente.cpf_cnpj),
                _veiculo(p.venda.veiculo),
                origem,
                p.vencimento,
                p.valor,
                p.valor_pago if p.valor_pago is not None else p.valor,
                p.asaas_id or "",
                p.asaas_status or "",
                "Ilustrativa (demonstração)" if p.cobranca.ilustrativa else "",
            ]
        )
    aba_recebimentos.total = [
        "Total",
        *([None] * 6),
        _soma(aba_recebimentos.linhas, 7),
        _soma(aba_recebimentos.linhas, 8),
        None,
        None,
        None,
    ]

    # ---------- Aportes (só para quem tem acesso)
    aba_aportes = None
    if pode(usuario, P.aportes_ver):
        aportes = db.scalars(
            select(Aporte)
            .where(Aporte.data >= mes, Aporte.data < fim)
            .options(selectinload(Aporte.registrado_por))
            .order_by(Aporte.data, Aporte.id)
        ).all()
        aba_aportes = Aba(
            "aportes",
            "Aportes",
            ["Data", "Descrição", "Valor", "Registrado por"],
            [12, 36, 15, 20],
        )
        for a in aportes:
            aba_aportes.linhas.append(
                [a.data, a.descricao, a.valor, a.registrado_por.nome if a.registrado_por else ""]
            )
        aba_aportes.total = ["Total", None, _soma(aba_aportes.linhas, 2), None]

    # ---------- Resumo (mesmos números do resultado do mês)
    r = resultado.calcular(db, [mes])[0]
    aba_resumo = Aba("resumo", "Resumo", ["Item", "Valor", "Observação"], [44, 18, 60])
    linhas_resumo: list[list] = [
        ["Mês", nome_do_mes(mes), ""],
        ["Vendas (quantidade)", r.vendas, ""],
        ["Faturamento", r.faturamento, "Soma do valor das vendas do mês"],
        ["Valor de compra dos veículos vendidos", _soma(aba_vendas.linhas, 15), ""],
        ["Custos dos veículos vendidos", _soma(aba_vendas.linhas, 16), "Manutenção, documentação…"],
        ["Lucro bruto das vendas", r.lucro_bruto, "Venda − compra − custos do veículo"],
        ["Imposto estimado sobre a margem", r.imposto, "Estimativa; não substitui a apuração"],
        ["Comissões", r.comissoes, "Das vendas do mês (pendentes e pagas)"],
        ["Despesas da loja", r.despesas, "Pela competência (pagas e a pagar)"],
    ]
    por_categoria: dict[str, Decimal] = {}
    for d in despesas:
        por_categoria[d.categoria.nome] = por_categoria.get(d.categoria.nome, ZERO) + d.valor
    for nome, valor in sorted(por_categoria.items(), key=lambda item: -item[1]):
        linhas_resumo.append([f"   Despesas: {nome}", valor, ""])
    linhas_resumo += [
        ["Resultado do mês", r.resultado, "Lucro bruto − imposto − comissões − despesas"],
        ["", None, ""],
        [
            "Despesas da competência ainda a pagar",
            sum((d.valor for d in despesas if not d.paga), ZERO),
            "Já incluídas em Despesas da loja",
        ],
        [
            "Custos de veículos lançados no mês",
            _soma(aba_custos.linhas, 5),
            "Aba Custos dos veículos",
        ],
        [
            "Recebido no Asaas (parcelas pagas no mês)",
            _soma(aba_recebimentos.linhas, 8),
            "Confirmado pelo Asaas (webhook ou conferência)",
        ],
    ]
    if aba_aportes is not None:
        linhas_resumo.append(
            ["Aportes do dono no mês", _soma(aba_aportes.linhas, 2), "Não entram no resultado"]
        )
    linhas_resumo += [
        ["", None, ""],
        ["Gerado em", agora().strftime("%d/%m/%Y %H:%M"), f"por {usuario.nome}"],
    ]
    if obter_config().dados_demo:
        linhas_resumo.append(
            ["ATENÇÃO", "Dados ilustrativos", "Ambiente de demonstração: números de exemplo"]
        )
    aba_resumo.linhas = linhas_resumo

    abas = [aba_resumo, aba_vendas, aba_custos, aba_despesas, aba_comissoes, aba_recebimentos]
    if aba_aportes is not None:
        abas.append(aba_aportes)
    return abas


# ---------- arquivos

FORMATO_DINHEIRO = '"R$" #,##0.00;[Red]-"R$" #,##0.00'
FORMATO_DATA = "DD/MM/YYYY"
FORMATO_PERCENTUAL = '0.00"%"'
CABECALHO = PatternFill("solid", fgColor="0A0940")  # navy da RC Motos
PERIGOSOS = ("=", "+", "-", "@", "\t", "\r")


def _escrever(celula, valor) -> None:
    if isinstance(valor, Percentual):
        celula.value = float(valor)
        celula.number_format = FORMATO_PERCENTUAL
    elif isinstance(valor, Decimal):
        celula.value = valor
        celula.number_format = FORMATO_DINHEIRO
    elif isinstance(valor, datetime):
        celula.value = valor.replace(tzinfo=None)
        celula.number_format = "DD/MM/YYYY HH:MM"
    elif isinstance(valor, date):
        celula.value = valor
        celula.number_format = FORMATO_DATA
    elif isinstance(valor, str):
        celula.value = valor
        celula.data_type = "s"  # texto digitado nunca vira fórmula
    else:
        celula.value = valor


def xlsx(abas: list[Aba], mes: date, *, titulo_livro: str | None = None) -> bytes:
    livro = Workbook()
    livro.remove(livro.active)
    for aba in abas:
        folha = livro.create_sheet(aba.nome)
        for coluna, titulo in enumerate(aba.colunas, start=1):
            celula = folha.cell(row=1, column=coluna, value=titulo)
            celula.font = Font(bold=True, color="FFFFFF")
            celula.fill = CABECALHO
            celula.alignment = Alignment(vertical="center", wrap_text=True)
        for indice, largura in enumerate(aba.larguras, start=1):
            folha.column_dimensions[get_column_letter(indice)].width = largura
        for numero, linha in enumerate(aba.linhas, start=2):
            for coluna, valor in enumerate(linha, start=1):
                _escrever(folha.cell(row=numero, column=coluna), valor)
        if aba.slug == "resumo":
            for numero, linha in enumerate(aba.linhas, start=2):
                if linha[0] in ("Lucro bruto das vendas", "Resultado do mês"):
                    for coluna in (1, 2):
                        folha.cell(row=numero, column=coluna).font = Font(bold=True)
        else:
            folha.freeze_panes = "A2"
            if aba.linhas:
                ultima = get_column_letter(len(aba.colunas))
                folha.auto_filter.ref = f"A1:{ultima}{len(aba.linhas) + 1}"
            if aba.total is not None:
                numero = len(aba.linhas) + 2
                for coluna, valor in enumerate(aba.total, start=1):
                    celula = folha.cell(row=numero, column=coluna)
                    _escrever(celula, valor)
                    celula.font = Font(bold=True)
    livro.properties.title = titulo_livro or f"RC Motos — {nome_do_mes(mes)}"
    livro.properties.creator = "RC Motos Digital"
    saida = io.BytesIO()
    livro.save(saida)
    return saida.getvalue()


def _texto_csv(valor) -> str:
    if valor is None:
        return ""
    if isinstance(valor, Decimal):  # inclui Percentual
        return f"{valor:.2f}".replace(".", ",")
    if isinstance(valor, datetime):
        return valor.strftime("%d/%m/%Y %H:%M")
    if isinstance(valor, date):
        return valor.strftime("%d/%m/%Y")
    texto = str(valor)
    if texto.startswith(PERIGOSOS):
        return "'" + texto  # evita fórmula ao abrir no Excel
    return texto


def csv_da_aba(aba: Aba) -> bytes:
    """CSV no padrão do Excel em português: separador ";" e vírgula decimal, UTF-8 com BOM."""
    saida = io.StringIO()
    escritor = csv.writer(saida, delimiter=";", lineterminator="\r\n")
    escritor.writerow(aba.colunas)
    for linha in aba.linhas:
        escritor.writerow([_texto_csv(v) for v in linha])
    return ("﻿" + saida.getvalue()).encode("utf-8")


def nome_arquivo(mes: date, aba: str | None = None) -> str:
    base = f"rcmotos-{texto_mes(mes)}"
    return f"{base}-{aba}.csv" if aba else f"{base}.xlsx"
