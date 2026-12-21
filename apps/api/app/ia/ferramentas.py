"""Ferramentas (tools) que a IA usa para consultar o banco. Só leitura.

Cada ferramenta reaproveita a consulta da tela correspondente (as funções das rotas e
`vendas.serializar`), então devolve exatamente o que o perfil de quem pergunta vê na tela:
o vendedor só enxerga as próprias vendas, comissões e meta, custos e lucro só com `custos.ver`,
painel só com `painel.ver`, aportes só com `aportes.ver`, despesas só com `despesas.ver` e o
lucro real do mês só com `custos.ver` + `despesas.ver`. A permissão é conferida aqui
também, não só na lista de ferramentas oferecidas ao modelo.

Os resultados vão para o modelo em JSON enxuto, com valores já formatados (R$ 1.234,56 e
DD/MM/AAAA): assim ele só copia, não faz conta nem conversão.

Relatórios (em atraso, quitados, a receber, estoque): com `relatorio: true`, a ferramenta
também monta a tabela completa (`schemas.AssistenteRelatorio`), que vai para a tela abaixo
da resposta sem passar pelo modelo. A lista é a da consulta, então não falta nem sobra linha
e nenhum número é reescrito; o modelo só resume.
"""

import json
import re
from collections.abc import Callable
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from typing import Any

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from app import despesas as svc_despesas
from app import linha as svc_linha
from app import metas as svc_metas
from app import resultado as svc_resultado
from app import schemas
from app.config import obter_config
from app.models import (
    FormaPagamento,
    Situacao,
    StatusComissao,
    StatusVenda,
    TipoVeiculo,
    Usuario,
    Veiculo,
    Venda,
)
from app.permissoes import VALORES_ALEM_DA_VITRINE, P, pode
from app.rotas import aportes as rotas_aportes
from app.rotas import cobranca as rotas_cobranca
from app.rotas import comissoes as rotas_comissoes
from app.rotas import despesas as rotas_despesas
from app.rotas import metas as rotas_metas
from app.rotas import painel as rotas_painel
from app.rotas import veiculos as rotas_veiculos
from app.rotas import vendas as rotas_vendas
from app.tempo import hoje

MAX_LISTA = 20  # itens de lista devolvidos ao modelo (o total vem sempre completo)
# Estoque e cobrança: a loja quer a lista inteira ("tudo o que tiver no estoque"); estes limites
# só seguram um estoque ou uma inadimplência fora do normal.
MAX_ESTOQUE = 80
MAX_COBRANCA = 60
MAX_TABELA = 500  # linhas da tabela de relatório (a tela tem a lista inteira)
_TABELA = "_relatorio"  # chave interna: a tabela não vai para o modelo
MAX_DIAS_PERIODO = 3 * 366
ZERO = Decimal("0.00")

SITUACAO = {
    Situacao.compra: "compra",
    Situacao.documentacao: "documentação",
    Situacao.preparacao: "preparação",
    Situacao.a_venda: "à venda",
    Situacao.vendido: "vendido",
    Situacao.pos_venda: "pós-venda",
    Situacao.concluido: "concluído",
}
FORMA = {
    FormaPagamento.a_vista: "à vista",
    FormaPagamento.financiado_banco: "financiado (banco)",
    FormaPagamento.parcelado_loja: "parcelado na loja",
}
STATUS_COMISSAO = {StatusComissao.pendente: "pendente", StatusComissao.paga: "paga"}


class ErroFerramenta(Exception):
    """Pedido inválido ou sem permissão: vira um tool_result com is_error, em português."""


def reais(valor: Decimal | int | None) -> str | None:
    if valor is None:
        return None
    texto = f"{abs(Decimal(valor)):,.2f}".replace(",", "_").replace(".", ",").replace("_", ".")
    return f"-R$ {texto}" if valor < 0 else f"R$ {texto}"


def data_br(dia: date) -> str:
    return dia.strftime("%d/%m/%Y")


def _mes_br(mes: str) -> str:
    ano, numero = mes.split("-")
    return f"{numero}/{ano}"


def _data(valor: Any, campo: str) -> date:
    try:
        return date.fromisoformat(str(valor))
    except ValueError as exc:
        raise ErroFerramenta(f"{campo} inválido: use AAAA-MM-DD.") from exc


def _periodo(entrada: dict) -> tuple[date, date]:
    inicio = _data(entrada.get("inicio"), "inicio")
    fim = _data(entrada.get("fim"), "fim")
    if fim < inicio:
        raise ErroFerramenta("fim é anterior ao início.")
    if (fim - inicio).days > MAX_DIAS_PERIODO:
        raise ErroFerramenta("Período longo demais: consulte no máximo 3 anos por vez.")
    return inicio, fim


def _mes(entrada: dict) -> str:
    mes = entrada.get("mes") or hoje().strftime("%Y-%m")
    if not re.fullmatch(r"\d{4}-(0[1-9]|1[0-2])", str(mes)):
        raise ErroFerramenta("mes inválido: use AAAA-MM.")
    return str(mes)


def _tipo(entrada: dict) -> TipoVeiculo | None:
    valor = entrada.get("tipo")
    if valor in (None, ""):
        return None
    try:
        return TipoVeiculo(valor)
    except ValueError as exc:
        raise ErroFerramenta("tipo inválido: use moto ou carro.") from exc


def _vendedor_por_nome(db: Session, nome: str) -> Usuario:
    padrao = f"%{nome.strip()}%"
    achados = db.scalars(select(Usuario).where(Usuario.nome.ilike(padrao)).limit(6)).all()
    if not achados:
        raise ErroFerramenta(f"Nenhum vendedor com o nome “{nome}”.")
    if len(achados) > 1:
        nomes = ", ".join(u.nome for u in achados)
        raise ErroFerramenta(f"Mais de uma pessoa com esse nome: {nomes}. Diga qual.")
    return achados[0]


def _somar(itens: list[dict], campo: str) -> Decimal:
    return sum((i[campo] for i in itens), ZERO)


def _telefone(numero: str | None) -> str:
    """Só dígitos no banco ("86999990001") → "(86) 99999-0001"."""
    d = re.sub(r"\D", "", numero or "")
    if d.startswith("55") and len(d) in (12, 13):
        d = d[2:]
    if len(d) == 11:
        return f"({d[:2]}) {d[2:7]}-{d[7:]}"
    if len(d) == 10:
        return f"({d[:2]}) {d[2:6]}-{d[6:]}"
    return numero or ""


def _quer_tabela(entrada: dict) -> bool:
    return entrada.get("relatorio") is True


def _tabela(
    titulo: str,
    colunas: list[str],
    linhas: list[list[str | int | None]],
    rodape: str | None,
    tela: str,
    tela_nome: str,
) -> schemas.AssistenteRelatorio:
    if len(linhas) > MAX_TABELA:
        rodape = f"{rodape} · mostrando {MAX_TABELA} de {len(linhas)}; a lista inteira está na tela"
    return schemas.AssistenteRelatorio(
        titulo=titulo,
        colunas=colunas,
        linhas=[["" if c is None else str(c) for c in linha] for linha in linhas[:MAX_TABELA]],
        rodape=rodape,
        tela=tela,
        tela_nome=tela_nome,
    )


def _plural(n: int, um: str, varios: str) -> str:
    return f"{n} {um if n == 1 else varios}"


def _km(km: int | None) -> str:
    return f"{km:,}".replace(",", ".") + " km" if km is not None else ""


def _limpo(dados: dict) -> dict:
    """Tira os campos vazios: menos tokens e nada de "null" para o modelo interpretar."""
    return {k: v for k, v in dados.items() if v not in (None, [], {})}


# ---------------------------------------------------------------------------------------
# Ferramentas
# ---------------------------------------------------------------------------------------


def consultar_vendas(db: Session, usuario: Usuario, entrada: dict) -> dict:
    inicio, fim = _periodo(entrada)
    tipo = _tipo(entrada)
    ve_todas = pode(usuario, P.vendas_ver_todas)
    ve_custos = pode(usuario, P.custos_ver)

    consulta = (
        select(Venda)
        .options(*rotas_vendas._CARGA)
        .where(
            Venda.status == StatusVenda.ativa,
            Venda.importada.is_(False),  # importadas do Asaas não são vendas do período
            Venda.data_venda >= inicio,
            Venda.data_venda <= fim,
        )
        .order_by(Venda.data_venda.desc(), Venda.id.desc())
    )
    # A mesma regra da tela de Vendas: quem não vê todas, vê só as próprias.
    if not ve_todas:
        consulta = consulta.where(Venda.vendedor_id == usuario.id)
    elif entrada.get("vendedor"):
        vendedor = _vendedor_por_nome(db, str(entrada["vendedor"]))
        consulta = consulta.where(Venda.vendedor_id == vendedor.id)
    if tipo is not None:
        consulta = consulta.join(Venda.veiculo).where(Veiculo.tipo == tipo)
    vendas = [rotas_vendas.serializar(v, usuario) for v in db.scalars(consulta)]

    def numeros(grupo: list[schemas.VendaOut]) -> dict:
        faturamento = sum((v.valor for v in grupo), ZERO)
        dados: dict[str, Any] = {"vendas": len(grupo), "faturamento": reais(faturamento)}
        if grupo:
            dados["ticket_medio"] = reais((faturamento / len(grupo)).quantize(Decimal("0.01")))
        if ve_custos:  # serializar só preenche lucro e imposto para quem vê custos
            lucro = sum((v.lucro or ZERO for v in grupo), ZERO)
            imposto = sum((v.imposto or ZERO for v in grupo), ZERO)
            dados.update(
                lucro=reais(lucro),
                imposto_estimado=reais(imposto),
                lucro_liquido=reais(lucro - imposto),
            )
        return dados

    por_vendedor: dict[str, list[schemas.VendaOut]] = {}
    por_forma: dict[str, list[schemas.VendaOut]] = {}
    for v in vendas:
        por_vendedor.setdefault(v.vendedor.nome, []).append(v)
        por_forma.setdefault(FORMA[v.forma], []).append(v)

    lista = []
    for v in vendas[:MAX_LISTA]:
        item = {
            "data": data_br(v.data_venda),
            "veiculo": v.veiculo.descricao,
            "tipo": v.veiculo.tipo.value,
            "valor": reais(v.valor),
            "forma": FORMA[v.forma],
            "vendedor": v.vendedor.nome,
            "comprador": v.cliente.nome,
            "lucro": reais(v.lucro) if ve_custos else None,
        }
        lista.append(_limpo(item))

    resultado = _limpo(
        {
            "periodo": f"{data_br(inicio)} a {data_br(fim)}",
            "escopo": "todas as vendas da loja" if ve_todas else "só as vendas de quem pergunta",
            "observacao": None if ve_custos else "este perfil não vê custos, lucro nem imposto",
            **numeros(vendas),
            "por_tipo": {
                t.value: numeros([v for v in vendas if v.veiculo.tipo == t])
                for t in TipoVeiculo
                if tipo in (None, t)
            },
            "por_forma_pagamento": {
                forma: {
                    "vendas": len(grupo),
                    "faturamento": reais(sum((v.valor for v in grupo), ZERO)),
                }
                for forma, grupo in por_forma.items()
            },
            "por_vendedor": [
                {"vendedor": nome, **numeros(grupo)}
                for nome, grupo in sorted(por_vendedor.items(), key=lambda par: -len(par[1]))
            ]
            if ve_todas
            else None,
            "lista": lista,
            "lista_incompleta": len(vendas) > MAX_LISTA or None,
        }
    )
    if _quer_tabela(entrada):
        resultado[_TABELA] = _tabela_vendas(vendas, inicio, fim, ve_todas, ve_custos)
    return resultado


def _tabela_vendas(
    vendas: list[schemas.VendaOut], inicio: date, fim: date, ve_todas: bool, ve_custos: bool
) -> schemas.AssistenteRelatorio:
    colunas = ["Data", "Veículo", "Comprador", "Vendedor", "Forma", "Valor"]
    if ve_custos:
        colunas += ["Lucro"]
    linhas = []
    for v in vendas:
        linha: list[str | int | None] = [
            data_br(v.data_venda),
            v.veiculo.descricao,
            v.cliente.nome,
            v.vendedor.nome,
            FORMA[v.forma],
            reais(v.valor),
        ]
        if ve_custos:
            linha.append(reais(v.lucro))
        linhas.append(linha)
    faturamento = sum((v.valor for v in vendas), ZERO)
    partes = [_plural(len(vendas), "venda", "vendas"), f"{reais(faturamento)} de faturamento"]
    if vendas:
        ticket = (faturamento / len(vendas)).quantize(Decimal("0.01"))
        partes.append(f"ticket médio {reais(ticket)}")
    if ve_custos:
        partes.append(f"lucro {reais(sum((v.lucro or ZERO for v in vendas), ZERO))}")
    titulo = f"Vendas de {data_br(inicio)} a {data_br(fim)}"
    if not ve_todas:
        titulo = f"Suas vendas de {data_br(inicio)} a {data_br(fim)}"
    return _tabela(titulo, colunas, linhas, " · ".join(partes), "/vendas", "Vendas")


_PLACA = re.compile(r"^[A-Za-z]{3}-?\d[A-Za-z0-9]\d{2}$")
_GRUPOS = {"estoque": "estoque", "vendidos": "vendidos", "todos": None}


def consultar_estoque(db: Session, usuario: Usuario, entrada: dict) -> dict:
    if not pode(usuario, P.estoque_ver):
        raise ErroFerramenta("Este perfil não tem acesso ao estoque.")
    situacao = entrada.get("situacao") or None
    if situacao is not None:
        try:
            situacao = Situacao(situacao)
        except ValueError as exc:
            raise ErroFerramenta("situacao inválida.") from exc
    grupo = entrada.get("grupo") or ("todos" if situacao else "estoque")
    if grupo not in _GRUPOS:
        raise ErroFerramenta("grupo inválido: use estoque, vendidos ou todos.")
    busca = " ".join(
        t.replace("-", "") if _PLACA.match(t) else t
        for t in str(entrada.get("busca") or "").split()
    )
    parado = entrada.get("parado_ha_dias")
    if parado is not None and (not isinstance(parado, int) or parado < 0):
        raise ErroFerramenta("parado_ha_dias deve ser um número inteiro de dias.")

    # A própria consulta da tela de Estoque (mesmos filtros e os mesmos campos por perfil).
    veiculos = [
        schemas.VeiculoOut(**v)
        for v in rotas_veiculos.listar(
            situacao=situacao,
            tipo=_tipo(entrada),
            busca=busca or None,
            grupo=_GRUPOS[grupo],
            usuario=usuario,
            db=db,
        )
    ]
    if parado:
        veiculos = [v for v in veiculos if v.dias_na_situacao >= parado]
        veiculos.sort(key=lambda v: -v.dias_na_situacao)
    ve_custos = pode(usuario, P.custos_ver)

    contagem: dict[str, int] = {}
    for v in veiculos:
        contagem[SITUACAO[v.situacao]] = contagem.get(SITUACAO[v.situacao], 0) + 1
    a_venda = [v for v in veiculos if v.situacao == Situacao.a_venda and v.preco_venda]
    lista = [_veiculo_da_lista(v, ve_custos) for v in veiculos[:MAX_ESTOQUE]]
    resultado = _limpo(
        {
            "grupo": grupo,
            "quantidade": len(veiculos),
            "por_situacao": contagem,
            "por_tipo": {
                t.value: n for t in TipoVeiculo if (n := sum(v.tipo == t for v in veiculos))
            },
            "valor_anunciado_a_venda": reais(sum((v.preco_venda for v in a_venda), ZERO))
            if a_venda
            else None,
            "investido_compra_mais_custos": reais(
                sum((v.custo_total or ZERO for v in veiculos), ZERO)
            )
            if ve_custos and veiculos
            else None,
            "observacao": None if ve_custos else "este perfil não vê valor de compra nem custos",
            "alerta_parado_dias": obter_config().dias_parado_alerta,
            "sem_preco_de_venda": sum(v.preco_venda is None for v in veiculos) or None,
            "sem_valor_de_compra": sum(v.falta_valor_compra for v in veiculos) or None,
            "sem_foto": sum(v.foto_capa is None for v in veiculos) or None,
            "lista": lista,
            "lista_incompleta": len(veiculos) > MAX_ESTOQUE or None,
        }
    )
    if _quer_tabela(entrada):
        resultado[_TABELA] = _tabela_estoque(veiculos, grupo, situacao, ve_custos)
    return resultado


def _tabela_estoque(
    veiculos: list[schemas.VeiculoOut], grupo: str, situacao: Situacao | None, ve_custos: bool
) -> schemas.AssistenteRelatorio:
    colunas = ["Veículo", "Ano", "Cor", "Km", "Placa", "Situação", "Dias", "Preço"]
    if ve_custos:
        colunas += ["Compra", "Custo total", "Lucro previsto"]
    linhas = []
    for v in veiculos:
        linha: list[str | int | None] = [
            v.descricao,
            _ano(v),
            v.cor,
            _km(v.km),
            v.placa,
            SITUACAO[v.situacao],
            v.dias_na_situacao,
            reais(v.preco_venda) or "sem preço",
        ]
        if ve_custos:
            linha += [
                reais(v.valor_compra) or "não informado",
                reais(v.custo_total),
                reais(v.lucro_previsto),
            ]
        linhas.append(linha)
    titulo = {"estoque": "Estoque", "vendidos": "Vendidos", "todos": "Veículos"}[grupo]
    if situacao is not None:
        titulo = f"Veículos: {SITUACAO[situacao]}"
    partes = [_plural(len(veiculos), "veículo", "veículos")]
    a_venda = [v for v in veiculos if v.situacao == Situacao.a_venda and v.preco_venda]
    if a_venda:
        partes.append(f"{reais(sum((v.preco_venda for v in a_venda), ZERO))} anunciado à venda")
    if ve_custos and veiculos:
        partes.append(
            f"{reais(sum((v.custo_total or ZERO for v in veiculos), ZERO))} investido "
            "(compra + custos)"
        )
    return _tabela(titulo, colunas, linhas, " · ".join(partes), "/estoque", "Estoque")


def _ano(v: schemas.VeiculoOut) -> str | None:
    if v.ano_fabricacao and v.ano_modelo and v.ano_fabricacao != v.ano_modelo:
        return f"{v.ano_fabricacao}/{v.ano_modelo}"
    return str(v.ano_modelo or v.ano_fabricacao) if (v.ano_modelo or v.ano_fabricacao) else None


def _veiculo_da_lista(v: schemas.VeiculoOut, ve_custos: bool) -> dict:
    """Um veículo como a tela de Estoque mostra para o perfil (custos só com `custos.ver`)."""
    return _limpo(
        {
            "id": v.id,
            "veiculo": v.descricao,
            "tipo": v.tipo.value,
            "marca": v.marca,
            "modelo": v.modelo,
            "ano": _ano(v),
            "cor": v.cor,
            "km": v.km,
            "placa": v.placa,
            "situacao": SITUACAO[v.situacao],
            "na_situacao_desde": data_br(v.situacao_desde.date()),
            "dias_na_situacao": v.dias_na_situacao,
            "preco_venda": reais(v.preco_venda) or "sem preço definido",
            "preco_aparece_no_site": v.mostrar_preco if v.situacao == Situacao.a_venda else None,
            "tem_foto": v.foto_capa is not None,
            "laudo_de_procedencia": "válido" if v.laudo_valido else "sem laudo válido",
            "valor_compra": (reais(v.valor_compra) or "não informado" if ve_custos else None),
            "falta_valor_compra": v.falta_valor_compra or None,
            "custos_extras": reais(v.total_custos) if ve_custos else None,
            "custo_total": reais(v.custo_total) if ve_custos else None,
            "lucro_previsto": reais(v.lucro_previsto) if ve_custos else None,
        }
    )


def consultar_veiculo(db: Session, usuario: Usuario, entrada: dict) -> dict:
    """A ficha de um veículo (a mesma da tela): pelo id ou por placa/marca/modelo/cor."""
    if not pode(usuario, P.estoque_ver):
        raise ErroFerramenta("Este perfil não tem acesso ao estoque.")
    veiculo_id = entrada.get("id")
    if veiculo_id is None:
        busca = " ".join(
            t.replace("-", "") if _PLACA.match(t) else t
            for t in str(entrada.get("busca") or "").split()
        )
        if not busca:
            raise ErroFerramenta("Informe o id do veículo ou a placa, marca, modelo ou cor.")
        achados = rotas_veiculos.listar(busca=busca, usuario=usuario, db=db)
        if not achados:
            raise ErroFerramenta(f"Nenhum veículo encontrado com “{busca}”.")
        if len(achados) > 1:
            return {
                "aviso": "Mais de um veículo encontrado: diga qual (pelo id) ou use a lista.",
                "veiculos": [
                    _veiculo_da_lista(schemas.VeiculoOut(**v), pode(usuario, P.custos_ver))
                    for v in achados[:MAX_LISTA]
                ],
            }
        veiculo_id = achados[0]["id"]
    if not isinstance(veiculo_id, int):
        raise ErroFerramenta("id inválido.")
    veiculo = db.get(Veiculo, veiculo_id)
    if veiculo is None or (veiculo.importado and not pode(usuario, P.asaas_importadas)):
        raise ErroFerramenta("Veículo não encontrado.")
    d = rotas_veiculos._detalhe(veiculo, usuario)  # o que a ficha mostra para o perfil
    ve_custos = pode(usuario, P.custos_ver)
    dados = _veiculo_da_lista(d, ve_custos)
    dados.update(
        _limpo(
            {
                "chassi": d.chassi,
                "renavam": d.renavam,
                "data_compra": data_br(d.data_compra) if d.data_compra else None,
                "observacoes": d.observacoes,
                "fotos": len(d.fotos),
                "custos": [
                    {
                        "data": data_br(c.data),
                        "tipo": c.tipo.value,
                        "descricao": c.descricao,
                        "valor": reais(c.valor),
                    }
                    for c in d.custos
                ]
                or "nenhum lançado"
                if d.custos is not None
                else None,
                "imposto_previsto_se_vender_pelo_preco": reais(d.imposto_previsto),
                "fipe": _limpo(
                    {
                        "descricao": d.fipe_descricao,
                        "valor": reais(d.fipe_valor),
                        "referencia": d.fipe_referencia,
                    }
                )
                or None,
            }
        )
    )
    if pode(usuario, P.quadro_ver):  # débitos têm valor: só quem vê a linha do veículo
        abertos = svc_linha.debitos_abertos(db, veiculo.id)
        dados["debitos_em_aberto"] = [
            {"descricao": x.descricao, "valor": reais(x.valor), "prazo": data_br(x.prazo)}
            for x in abertos
        ] or "nenhum"
    if d.venda is not None:  # só vem para quem acompanha a venda
        dados["venda"] = _limpo(
            {
                "data": data_br(d.venda.data_venda),
                "valor": reais(d.venda.valor),
                "forma": FORMA[d.venda.forma],
                "comprador": d.venda.cliente.nome,
                "vendedor": d.venda.vendedor.nome,
                "lucro": reais(d.venda.lucro),
            }
        )
    return dados


# ---- Cobrança: quem está em atraso, quem quitou, a receber e recebido


def consultar_inadimplencia(db: Session, usuario: Usuario, entrada: dict) -> dict:
    if not pode(usuario, P.cobranca_ver):
        raise ErroFerramenta("Este perfil não tem acesso à cobrança.")
    minimo = entrada.get("dias_minimos")
    if minimo is not None and (not isinstance(minimo, int) or minimo < 0):
        raise ErroFerramenta("dias_minimos deve ser um número inteiro de dias.")
    nome = str(entrada.get("cliente") or "").strip().lower()
    inad = rotas_cobranca.inadimplencia(usuario=usuario, db=db)  # a tela de Cobrança
    devedores = [
        d
        for d in inad.devedores
        if (minimo is None or d.dias_atraso >= minimo)
        and (not nome or nome in d.cliente.nome.lower())
    ]
    resultado = _limpo(
        {
            "hoje": data_br(inad.hoje),
            "clientes_em_atraso": len({d.cliente.id for d in devedores}),
            "vendas_em_atraso": len(devedores),
            "total_atrasado": reais(sum((d.valor_atrasado for d in devedores), ZERO)),
            "observacao": "inclui dados ilustrativos (demonstração)" if inad.ilustrativo else None,
            "lista": [
                _limpo(
                    {
                        "cliente": d.cliente.nome,
                        "telefone": d.cliente.telefone,
                        "veiculo": d.veiculo,
                        "parcelas_atrasadas": d.parcelas_atrasadas,
                        "valor_atrasado": reais(d.valor_atrasado),
                        "dias_de_atraso": d.dias_atraso,
                        "vencida_desde": data_br(d.primeira_vencida),
                        "promessa_de_pagamento_ate": data_br(d.promessa_ate)
                        if d.promessa_ate
                        else None,
                        "acordo": d.acordo_status.value if d.acordo_status else None,
                        "contestada": d.contestada or None,
                        "regua_pausada": d.regua_pausada or None,
                        "nao_quer_mensagens": d.cliente.cobranca_optout or None,
                    }
                )
                for d in devedores[:MAX_COBRANCA]
            ],
            "lista_incompleta": len(devedores) > MAX_COBRANCA or None,
        }
    )
    if _quer_tabela(entrada):
        resultado[_TABELA] = _tabela_inadimplencia(inad, devedores, minimo)
    return resultado


_ACORDO = {  # os mesmos textos da tela (apps/web/src/lib/formato.ts)
    "aguardando_aprovacao": "aguardando o dono",
    "aguardando_aceite": "aguardando o aceite",
    "efetivando": "efetivando",
    "erro": "com erro",
    "ativo": "ativo",
    "quitado": "quitado",
    "quebrado": "quebrado",
    "recusado": "recusado",
    "contraproposta": "substituído",
    "cancelado": "cancelado",
}


def _situacao_cobranca(d: schemas.Devedor) -> str:
    partes = []
    if d.promessa_ate:
        partes.append(f"promessa até {data_br(d.promessa_ate)}")
    if d.acordo_status:
        status = d.acordo_status.value
        partes.append(f"acordo {_ACORDO.get(status, status.replace('_', ' '))}")
    if d.contestada:
        partes.append("contestada")
    if d.regua_pausada:
        partes.append("régua pausada")
    if d.cliente.cobranca_optout:
        partes.append("não quer mensagens")
    return "; ".join(partes)


def _tabela_inadimplencia(
    inad: schemas.Inadimplencia, devedores: list[schemas.Devedor], minimo: int | None
) -> schemas.AssistenteRelatorio:
    linhas = [
        [
            d.cliente.nome,
            _telefone(d.cliente.telefone),
            d.veiculo,
            d.parcelas_atrasadas,
            reais(d.valor_atrasado),
            d.dias_atraso,
            data_br(d.primeira_vencida),
            _situacao_cobranca(d),
        ]
        for d in devedores
    ]
    clientes = len({d.cliente.id for d in devedores})
    rodape = (
        f"{_plural(clientes, 'cliente', 'clientes')} · "
        f"{reais(sum((d.valor_atrasado for d in devedores), ZERO))} em atraso · "
        f"posição de {data_br(inad.hoje)}"
    )
    if inad.ilustrativo:
        rodape += " · inclui dados ilustrativos"
    titulo = "Clientes em atraso"
    if minimo:
        titulo += f" há {minimo} dias ou mais"
    colunas = ["Cliente", "Telefone", "Veículo", "Parcelas", "Em atraso", "Dias", "Desde", "Obs."]
    return _tabela(titulo, colunas, linhas, rodape, "/cobranca", "Em atraso")


def consultar_quitados(db: Session, usuario: Usuario, entrada: dict) -> dict:
    if not pode(usuario, P.cobranca_ver):
        raise ErroFerramenta("Este perfil não tem acesso à cobrança.")
    todos = bool(entrada.get("todos_os_anos"))
    ano = entrada.get("ano")
    if ano is not None and (not isinstance(ano, int) or not 2000 <= ano <= 2100):
        raise ErroFerramenta("ano inválido.")
    q = rotas_cobranca.quitados(db, usuario, None if todos else (ano or hoje().year))
    resultado = _limpo(
        {
            "periodo": "todos os anos" if q.ano is None else f"quitados em {q.ano}",
            "regra": "carnê da loja com todas as parcelas pagas; data = pagamento da última",
            "quantidade": q.quantidade,
            "total_pago_nesses_carnes": reais(q.total_pago),
            "anos_com_quitacao": q.anos,
            "observacao": "inclui dados ilustrativos (demonstração)" if q.ilustrativo else None,
            "lista": [
                {
                    "cliente": i.cliente.nome,
                    "veiculo": i.veiculo,
                    "data_venda": data_br(i.data_venda),
                    "quitado_em": data_br(i.quitado_em),
                    "parcelas_pagas": i.parcelas_pagas,
                    "valor_pago": reais(i.valor_pago),
                }
                for i in q.itens[:MAX_COBRANCA]
            ],
            "lista_incompleta": q.quantidade > MAX_COBRANCA or None,
        }
    )
    if _quer_tabela(entrada):
        rodape = f"{_plural(q.quantidade, 'carnê', 'carnês')} · {reais(q.total_pago)} pagos"
        if q.ilustrativo:
            rodape += " · inclui dados ilustrativos"
        resultado[_TABELA] = _tabela(
            "Quitaram o carnê" + (" (todos os anos)" if q.ano is None else f" em {q.ano}"),
            ["Cliente", "Veículo", "Venda", "Quitado em", "Parcelas", "Valor pago"],
            [
                [
                    i.cliente.nome,
                    i.veiculo,
                    data_br(i.data_venda),
                    data_br(i.quitado_em),
                    i.parcelas_pagas,
                    reais(i.valor_pago),
                ]
                for i in q.itens
            ],
            rodape,
            "/quitados" if q.ano is None else f"/quitados?ano={q.ano}",
            "Quitados",
        )
    return resultado


def consultar_a_receber(db: Session, usuario: Usuario, entrada: dict) -> dict:
    if not pode(usuario, P.cobranca_ver):
        raise ErroFerramenta("Este perfil não tem acesso à cobrança.")
    mes = _mes(entrada)
    f = rotas_cobranca.financeiro(mes=mes, usuario=usuario, db=db)  # a tela A receber
    resultado = _limpo(
        {
            "hoje": data_br(f.hoje),
            "a_receber_ate": data_br(f.ate),
            "a_receber_total": reais(f.a_receber_total),
            "a_receber_este_mes": reais(f.a_receber_mes_atual),
            "a_receber_mes_que_vem": reais(f.a_receber_mes_que_vem),
            "em_atraso": reais(f.em_atraso_total),
            "recebido_no_mes": {"mes": _mes_br(f.mes), "total": reais(f.recebido_total)},
            "a_receber_por_venda": [
                {
                    "cliente": x.cliente,
                    "veiculo": x.veiculo,
                    "parcelas": x.parcelas,
                    "valor": reais(x.valor),
                }
                for x in f.a_receber[:MAX_LISTA]
            ],
            "recebido_por_venda": [
                {
                    "cliente": x.cliente,
                    "veiculo": x.veiculo,
                    "parcelas": x.parcelas,
                    "valor": reais(x.valor),
                }
                for x in f.recebido[:MAX_LISTA]
            ],
            "observacao": "inclui dados ilustrativos (demonstração)" if f.ilustrativo else None,
        }
    )
    if _quer_tabela(entrada):
        recebido = entrada.get("lista") == "recebido"
        itens = f.recebido if recebido else f.a_receber
        if recebido:
            titulo = f"Recebido em {_mes_br(f.mes)}"
            rodape = f"{reais(f.recebido_total)} recebidos em {_mes_br(f.mes)}"
        else:
            titulo = f"A receber até {data_br(f.ate)}"
            rodape = f"{reais(f.a_receber_total)} a receber até {data_br(f.ate)}"
        if f.ilustrativo:
            rodape += " · inclui dados ilustrativos"
        resultado[_TABELA] = _tabela(
            titulo,
            ["Cliente", "Veículo", "Parcelas", "Valor"],
            [[x.cliente, x.veiculo, x.parcelas, reais(x.valor)] for x in itens],
            rodape,
            "/financeiro",
            "A receber",
        )
    return resultado


def consultar_comissoes(db: Session, usuario: Usuario, entrada: dict) -> dict:
    mes = _mes(entrada)
    ve_todas = pode(usuario, P.comissoes_ver_todas)
    vendedor_id: int | None = None
    if not ve_todas:  # como na tela: o vendedor vê só as próprias
        vendedor_id = usuario.id
    elif entrada.get("vendedor"):
        vendedor_id = _vendedor_por_nome(db, str(entrada["vendedor"])).id
    relatorio = rotas_comissoes.relatorio(db, mes, vendedor_id)
    resultado = _limpo(
        {
            "mes": _mes_br(mes),
            "escopo": "todos os vendedores" if ve_todas else "só as comissões de quem pergunta",
            "total": reais(relatorio.total),
            "pendente": reais(relatorio.pendente),
            "pago": reais(relatorio.total - relatorio.pendente),
            "por_vendedor": [
                {
                    "vendedor": g.vendedor.nome,
                    "vendas": g.vendas,
                    "total": reais(g.total),
                    "pago": reais(g.pago),
                    "pendente": reais(g.pendente),
                }
                for g in relatorio.por_vendedor
            ],
            "lista": [
                {
                    "data_venda": data_br(c.data_venda),
                    "veiculo": c.veiculo,
                    "valor_venda": reais(c.valor_venda),
                    "comissao": reais(c.valor),
                    "situacao": STATUS_COMISSAO.get(c.status, c.status.value),
                    "vendedor": c.vendedor.nome,
                }
                for c in relatorio.itens[:MAX_LISTA]
            ],
            "lista_incompleta": len(relatorio.itens) > MAX_LISTA or None,
        }
    )
    if _quer_tabela(entrada):
        rodape = (
            f"{_plural(len(relatorio.itens), 'comissão', 'comissões')} · "
            f"{reais(relatorio.total)} no total · {reais(relatorio.total - relatorio.pendente)} "
            f"pago · {reais(relatorio.pendente)} pendente"
        )
        resultado[_TABELA] = _tabela(
            f"Comissões de {_mes_br(mes)}" + ("" if ve_todas else " (suas)"),
            ["Data da venda", "Vendedor", "Veículo", "Valor da venda", "Comissão", "Situação"],
            [
                [
                    data_br(c.data_venda),
                    c.vendedor.nome,
                    c.veiculo,
                    reais(c.valor_venda),
                    reais(c.valor),
                    STATUS_COMISSAO.get(c.status, c.status.value),
                ]
                for c in relatorio.itens
            ],
            rodape,
            f"/comissoes?mes={mes}",
            "Comissões",
        )
    return resultado


def consultar_painel(db: Session, usuario: Usuario, entrada: dict) -> dict:
    if not pode(usuario, P.painel_ver):
        raise ErroFerramenta("Este perfil não tem acesso ao painel.")
    painel = rotas_painel.painel(meses=6, _=usuario, db=db)  # os números da tela /painel
    ve_custos = pode(usuario, P.custos_ver)

    def numeros(n: schemas.NumerosPeriodo) -> dict:
        dados: dict[str, Any] = {
            "vendas": n.vendas,
            "faturamento": reais(n.faturamento),
            "ticket_medio": reais(n.ticket_medio),
        }
        if ve_custos:
            dados.update(
                lucro=reais(n.lucro),
                imposto_estimado=reais(n.imposto),
                lucro_liquido=reais(n.lucro_liquido),
            )
        return _limpo(dados)

    estoque = painel.estoque
    return _limpo(
        {
            "hoje": data_br(painel.hoje),
            "mes_atual": {
                "mes": _mes_br(painel.mes_atual.mes),
                "total": numeros(painel.mes_atual.total),
                "moto": numeros(painel.mes_atual.moto),
                "carro": numeros(painel.mes_atual.carro),
            },
            "ultimos_6_meses": [{"mes": _mes_br(m.mes), **numeros(m.total)} for m in painel.meses],
            "estoque": _limpo(
                {
                    "em_estoque": estoque.em_estoque,
                    "por_situacao": {
                        SITUACAO[Situacao(s)]: n for s, n in estoque.por_situacao.items() if n
                    },
                    "capital_investido": reais(estoque.capital_investido) if ve_custos else None,
                    "valor_anunciado_a_venda": reais(estoque.potencial_venda),
                }
            ),
            "parados": {
                "alerta_dias": painel.dias_parado_alerta,
                "quantidade": len(painel.parados),
                "quantidade_e_no_minimo": len(painel.parados) >= 20 or None,
                "mais_antigos": [
                    {"veiculo": p.descricao, "situacao": SITUACAO[p.situacao], "dias": p.dias}
                    for p in painel.parados[:5]
                ],
            },
            "comissoes_do_mes": [
                {"vendedor": g.vendedor.nome, "vendas": g.vendas, "total": reais(g.total)}
                for g in painel.comissoes_mes
            ],
        }
    )


def consultar_aportes(db: Session, usuario: Usuario, entrada: dict) -> dict:
    if not pode(usuario, P.aportes_ver):
        raise ErroFerramenta("Este perfil não tem acesso a essa informação.")
    tudo = rotas_aportes.listar(_=usuario, db=db)  # a mesma consulta da tela de Aportes
    itens = tudo.itens
    periodo = None
    if entrada.get("inicio") or entrada.get("fim"):
        inicio = _data(entrada.get("inicio") or "2000-01-01", "inicio")
        fim = _data(entrada.get("fim") or hoje().isoformat(), "fim")
        if fim < inicio:
            raise ErroFerramenta("fim é anterior ao início.")
        itens = [a for a in itens if inicio <= a.data <= fim]
        periodo = f"{data_br(inicio)} a {data_br(fim)}"
    resultado = _limpo(
        {
            "periodo": periodo or "desde o primeiro registro",
            "quantidade": len(itens),
            "total": reais(sum((a.valor for a in itens), ZERO)),
            "total_geral_de_todos_os_aportes": reais(tudo.total),
            "lista": [
                {"data": data_br(a.data), "valor": reais(a.valor), "descricao": a.descricao}
                for a in itens[:MAX_LISTA]
            ],
            "lista_incompleta": len(itens) > MAX_LISTA or None,
        }
    )
    if _quer_tabela(entrada):
        resultado[_TABELA] = _tabela(
            "Aportes" + (f" de {periodo}" if periodo else ""),
            ["Data", "Descrição", "Valor"],
            [[data_br(a.data), a.descricao, reais(a.valor)] for a in itens],
            f"{_plural(len(itens), 'aporte', 'aportes')} · "
            f"{reais(sum((a.valor for a in itens), ZERO))}",
            "/aportes",
            "Aportes",
        )
    return resultado


# ---- Despesas da loja, lucro real do mês e metas


def consultar_despesas(db: Session, usuario: Usuario, entrada: dict) -> dict:
    if not pode(usuario, P.despesas_ver):
        raise ErroFerramenta("Este perfil não tem acesso a essa informação.")
    mes = _mes(entrada)
    dados = rotas_despesas.listar(mes=mes, categoria_id=None, _=usuario, db=db)  # a tela
    itens = dados.itens
    categoria = str(entrada.get("categoria") or "").strip().lower()
    if categoria:
        itens = [d for d in itens if categoria in d.categoria.nome.lower()]
        if not itens:
            nomes = ", ".join(t.categoria.nome for t in dados.por_categoria) or "nenhuma"
            raise ErroFerramenta(
                f"Nenhuma despesa de “{categoria}” em {_mes_br(mes)}. Categorias com despesa "
                f"no mês: {nomes}."
            )
    soma = sum((d.valor for d in itens), ZERO)
    resultado = _limpo(
        {
            "mes": _mes_br(mes),
            "categoria": categoria or None,
            "quantidade": len(itens),
            "total": reais(soma),
            "pago": reais(sum((d.valor for d in itens if d.paga), ZERO)),
            "a_pagar": reais(sum((d.valor for d in itens if not d.paga), ZERO)),
            "vencido_sem_pagar": reais(sum((d.valor for d in itens if d.vencida), ZERO)),
            "por_categoria": None
            if categoria
            else [
                {"categoria": t.categoria.nome, "total": reais(t.total), "quantidade": t.quantidade}
                for t in dados.por_categoria
            ],
            "ultimos_6_meses": None
            if categoria
            else [{"mes": _mes_br(m.mes), "total": reais(m.total)} for m in dados.por_mes],
            "lista": [
                {
                    "descricao": d.descricao,
                    "categoria": d.categoria.nome,
                    "valor": reais(d.valor),
                    "vencimento": data_br(d.vencimento) if d.vencimento else None,
                    "situacao": "paga" if d.paga else ("vencida" if d.vencida else "a pagar"),
                }
                for d in itens[:MAX_LISTA]
            ],
            "lista_incompleta": len(itens) > MAX_LISTA or None,
        }
    )
    if _quer_tabela(entrada):
        pago = sum((d.valor for d in itens if d.paga), ZERO)
        resultado[_TABELA] = _tabela(
            f"Despesas de {_mes_br(mes)}" + (f": {categoria}" if categoria else ""),
            ["Vencimento", "Descrição", "Categoria", "Valor", "Situação"],
            [
                [
                    data_br(d.vencimento) if d.vencimento else None,
                    d.descricao,
                    d.categoria.nome,
                    reais(d.valor),
                    "paga" if d.paga else ("vencida" if d.vencida else "a pagar"),
                ]
                for d in itens
            ],
            f"{_plural(len(itens), 'despesa', 'despesas')} · {reais(soma)} no total · "
            f"{reais(pago)} pago · {reais(soma - pago)} a pagar",
            "/despesas",
            "Despesas",
        )
    return resultado


def consultar_resultado(db: Session, usuario: Usuario, entrada: dict) -> dict:
    if not (pode(usuario, P.custos_ver) and pode(usuario, P.despesas_ver)):
        raise ErroFerramenta("Este perfil não tem acesso a essa informação.")
    mes = _mes(entrada)
    r = svc_resultado.resultado(db, svc_despesas.mes_de(mes), hoje(), 6)  # a conta da tela

    def mes_out(m: schemas.ResultadoMes) -> dict:
        return {
            "mes": _mes_br(m.mes),
            "vendas": m.vendas,
            "faturamento": reais(m.faturamento),
            "lucro_bruto": reais(m.lucro_bruto),
            "imposto_estimado": reais(m.imposto),
            "comissoes": reais(m.comissoes),
            "despesas": reais(m.despesas),
            "lucro_real": reais(m.resultado),
        }

    return _limpo(
        {
            "conta": "lucro real = lucro bruto − imposto estimado − comissões − despesas do mês "
            "(aportes não entram)",
            "mes": mes_out(r.atual),
            "mes_anterior": mes_out(r.anterior),
            # já calculada: o modelo copia, não faz conta
            "diferenca_do_lucro_real_para_o_mes_anterior": reais(
                r.atual.resultado - r.anterior.resultado
            ),
            "despesas_por_categoria": [
                {"categoria": linha.nome, "valor": reais(linha.valor)}
                for linha in r.despesas_por_categoria
            ],
            "despesas_ainda_a_pagar_no_mes": reais(r.despesas_a_pagar),
            "comissoes_por_vendedor": [
                {"vendedor": linha.nome, "valor": reais(linha.valor)}
                for linha in r.comissoes_por_vendedor
            ],
            "ultimos_meses": [
                {"mes": _mes_br(m.mes), "lucro_real": reais(m.resultado)} for m in r.serie
            ],
        }
    )


def consultar_metas(db: Session, usuario: Usuario, entrada: dict) -> dict:
    mes = _mes(entrada)
    alvo = svc_despesas.mes_de(mes)
    if pode(usuario, P.metas_ver_todas):
        metas = rotas_metas._do_mes(db, alvo).metas  # a mesma consulta da tela de Metas
    else:  # o vendedor vê só a própria
        metas = svc_metas.metas_do_mes(db, alvo, usuario.id)
    total, passados = svc_metas.dias(alvo, hoje())

    def meta_out(m: schemas.MetaOut) -> dict:
        definida = {
            "quantidade": m.quantidade,
            "faturamento": reais(m.faturamento),
            "quantidade_moto": m.quantidade_moto,
            "quantidade_carro": m.quantidade_carro,
            "faturamento_moto": reais(m.faturamento_moto),
            "faturamento_carro": reais(m.faturamento_carro),
        }
        return _limpo(
            {
                "vendedor": m.vendedor.nome,
                "meta": _limpo(definida),
                "realizado": {
                    "veiculos": m.realizado.quantidade,
                    "faturamento": reais(m.realizado.faturamento),
                    "motos": m.realizado_moto.quantidade,
                    "carros": m.realizado_carro.quantidade,
                },
                "percentual_da_meta_mais_atrasada": f"{m.percentual:.0f}%"
                if m.percentual is not None
                else None,
                "batida": m.batida,
            }
        )

    return _limpo(
        {
            "mes": _mes_br(mes),
            "dias_do_mes": total,
            "dias_passados": passados,
            "metas": [meta_out(m) for m in metas],
            "aviso": None if metas else "Nenhuma meta definida para este mês.",
        }
    )


# ---- Tabela FIPE ("quanto vale uma Biz 125 2021 na FIPE?"): cache do mês ou API Parallelum


def consultar_fipe(db: Session, usuario: Usuario, entrada: dict) -> dict:
    from app import fipe  # import tardio: só quem pergunta da FIPE carrega o cliente HTTP

    tipo = _tipo(entrada)
    marca = str(entrada.get("marca") or "").strip()
    modelo = str(entrada.get("modelo") or "").strip()
    if tipo is None or not marca or not modelo:
        raise ErroFerramenta("Informe tipo (moto ou carro), marca e modelo.")
    ano = entrada.get("ano")
    if ano is not None and (not isinstance(ano, int) or not 1950 <= ano <= 2100):
        raise ErroFerramenta("ano inválido.")
    try:
        achado = fipe.procurar(db, tipo, marca[:60], modelo[:80], ano)
    except fipe.FipeIndisponivel as erro:
        raise ErroFerramenta(str(erro)) from erro
    except fipe.FipeNaoEncontrado:
        achado = None
    if achado is None:
        raise ErroFerramenta(
            "Não achei esse veículo e ano na tabela FIPE. Confira marca, modelo e ano, ou use a "
            "consulta FIPE no cadastro do veículo."
        )
    return _limpo(
        {
            "veiculo_na_fipe": achado["descricao"],
            "valor_fipe": reais(achado["valor"]),
            "mes_de_referencia": achado["mes_referencia"],
            "codigo_fipe": achado["codigo_fipe"],
            "aviso": "a FIPE não respondeu agora: este é o valor guardado de outro mês"
            if achado["desatualizado"]
            else None,
        }
    )


# ---------------------------------------------------------------------------------------
# Definições para o modelo
# ---------------------------------------------------------------------------------------

_DATA = {"type": "string", "description": "AAAA-MM-DD"}
_TIPO = {"type": "string", "enum": ["moto", "carro"]}
_RELATORIO = {
    "type": "boolean",
    "description": "true quando a pessoa pede lista ou relatório: a tabela completa, com "
    "todos os itens, aparece na tela abaixo da sua resposta (com copiar e baixar)",
}


@dataclass(frozen=True)
class Ferramenta:
    nome: str
    descricao: str
    parametros: dict
    obrigatorios: tuple[str, ...]
    executar: Callable[[Session, Usuario, dict], dict]
    # None: todo perfil usa, com o recorte da tela; várias: precisa de todas
    permissao: P | tuple[P, ...] | None = None
    # basta uma destas (além de `permissao`)
    alguma: tuple[P, ...] | None = None

    def liberada(self, usuario: Usuario) -> bool:
        if self.alguma and not any(pode(usuario, p) for p in self.alguma):
            return False
        if self.permissao is None:
            return True
        exigidas = self.permissao if isinstance(self.permissao, tuple) else (self.permissao,)
        return all(pode(usuario, p) for p in exigidas)

    def esquema(self) -> dict:
        """JSON Schema dos parâmetros; cada provedor embrulha no próprio formato."""
        return {
            "type": "object",
            "properties": self.parametros,
            "required": list(self.obrigatorios),
            "additionalProperties": False,
        }


FERRAMENTAS: tuple[Ferramenta, ...] = (
    Ferramenta(
        "consultar_vendas",
        "Vendas registradas (sem as canceladas) entre duas datas, inclusive: quantidade, "
        "faturamento, ticket médio, divisão por tipo (moto/carro), forma de pagamento e "
        "vendedor, e a lista das vendas mais recentes. Lucro e imposto só vêm se o perfil vê "
        "custos. Para quem não vê todas as vendas, considera só as vendas da própria pessoa.",
        {
            "inicio": _DATA,
            "fim": _DATA,
            "tipo": _TIPO,
            "vendedor": {"type": "string", "description": "nome ou parte do nome do vendedor"},
            "relatorio": _RELATORIO,
        },
        ("inicio", "fim"),
        consultar_vendas,
        # o vendedor registra e não acompanha as vendas (decisão de 07/12/2026)
        alguma=(P.vendas_ver_todas, P.vendas_acompanhar),
    ),
    Ferramenta(
        "consultar_estoque",
        "Veículos do estoque (ou vendidos) com filtros: quantidade por situação e tipo, valor "
        "anunciado, valor investido (só se o perfil vê custos), quantos estão sem preço, sem "
        "valor de compra ou sem foto, e a lista completa dos veículos com id, marca, modelo, "
        "ano, cor, km, placa, situação, desde quando e dias parado, preço (e se aparece no "
        "site), foto, laudo e, se o perfil vê custos, valor de compra, custos e lucro previsto. "
        "Responde qualquer pergunta sobre o estoque (mais barato, mais antigo, por cor, por "
        "ano...). Para os detalhes de um veículo, use consultar_veiculo.",
        {
            "grupo": {
                "type": "string",
                "enum": ["estoque", "vendidos", "todos"],
                "description": "estoque (padrão): ainda não vendidos",
            },
            "situacao": {"type": "string", "enum": [s.value for s in Situacao]},
            "tipo": _TIPO,
            "busca": {"type": "string", "description": "marca, modelo, placa ou cor"},
            "parado_ha_dias": {
                "type": "integer",
                "description": "só os que estão na mesma situação há pelo menos N dias",
            },
            "relatorio": _RELATORIO,
        },
        (),
        consultar_estoque,
        P.estoque_ver,
    ),
    Ferramenta(
        "consultar_veiculo",
        "A ficha completa de UM veículo, como a tela mostra para o perfil: ano, cor, km, "
        "placa, chassi, RENAVAM, data da compra, observações, preço, fotos, laudo, FIPE "
        "guardada, custos lançados e valor de compra (só se o perfil vê custos), débitos em "
        "aberto e a venda (se houver e o perfil acompanha). Pelo id (da lista do estoque) ou "
        "por placa/marca/modelo/cor; se achar vários, devolve a lista para escolher.",
        {
            "id": {"type": "integer", "description": "id do veículo"},
            "busca": {"type": "string", "description": "placa, marca, modelo ou cor"},
        },
        (),
        consultar_veiculo,
        P.estoque_ver,
    ),
    Ferramenta(
        "consultar_inadimplencia",
        "Clientes em atraso (inadimplência), como a tela de Cobrança: quem deve, telefone, "
        "veículo, parcelas atrasadas, valor atrasado, há quantos dias, promessa de pagamento, "
        "acordo e contestação; com o total. Use para 'quem está devendo', 'clientes em "
        "atraso', 'relatório de inadimplência'.",
        {
            "dias_minimos": {
                "type": "integer",
                "description": "só quem está em atraso há pelo menos N dias",
            },
            "cliente": {"type": "string", "description": "nome ou parte do nome do cliente"},
            "relatorio": _RELATORIO,
        },
        (),
        consultar_inadimplencia,
        P.cobranca_ver,
    ),
    Ferramenta(
        "consultar_quitados",
        "Clientes que quitaram o carnê da loja (todas as parcelas pagas), com a data da "
        "quitação (pagamento da última parcela), o veículo e o valor pago. Padrão: os que "
        "quitaram no ano atual. Use para 'quem quitou este ano', 'quitamento', 'quem terminou "
        "de pagar'.",
        {
            "ano": {"type": "integer", "description": "ano da quitação; padrão: o atual"},
            "todos_os_anos": {"type": "boolean", "description": "true: todos os anos"},
            "relatorio": _RELATORIO,
        },
        (),
        consultar_quitados,
        P.cobranca_ver,
    ),
    Ferramenta(
        "consultar_a_receber",
        "Parcelas a receber (deste mês e do mês que vem), o total em atraso e o recebido num "
        "mês (o que o Asaas confirmou), por venda, como a tela A receber.",
        {
            "mes": {"type": "string", "description": "AAAA-MM do recebido; padrão: mês atual"},
            "relatorio": _RELATORIO,
            "lista": {
                "type": "string",
                "enum": ["a_receber", "recebido"],
                "description": "qual lista vai na tabela do relatório (padrão: a_receber)",
            },
        },
        (),
        consultar_a_receber,
        P.cobranca_ver,
    ),
    Ferramenta(
        "consultar_comissoes",
        "Comissões de um mês (pela data da venda): total, pago, pendente, por vendedor e a "
        "lista. Quem não vê todas as comissões recebe só as próprias.",
        {
            "mes": {"type": "string", "description": "AAAA-MM; padrão: mês atual"},
            "vendedor": {"type": "string", "description": "nome ou parte do nome do vendedor"},
            "relatorio": _RELATORIO,
        },
        (),
        consultar_comissoes,
        alguma=(P.comissoes_ver_todas, P.vendas_acompanhar),
    ),
    Ferramenta(
        "consultar_painel",
        "Os números da tela Painel: mês atual (vendas, faturamento, ticket médio, lucro, "
        "imposto estimado e lucro líquido, total e por moto/carro), os últimos 6 meses, "
        "resumo do estoque (capital investido, valor anunciado), veículos parados há muito "
        "tempo e comissões do mês.",
        {},
        (),
        consultar_painel,
        P.painel_ver,
    ),
    Ferramenta(
        "consultar_aportes",
        "Aportes: gastos pessoais do dono investidos na loja. Total e lista, de um período "
        "ou de todos.",
        {"inicio": _DATA, "fim": _DATA, "relatorio": _RELATORIO},
        (),
        consultar_aportes,
        P.aportes_ver,
    ),
    Ferramenta(
        "consultar_despesas",
        "Despesas da loja de um mês (pela competência; não inclui custo de veículo nem "
        "aportes): total, pago, a pagar, vencido, total por categoria, os últimos 6 meses e a "
        "lista. Filtro opcional por categoria (ex.: energia, aluguel, salários).",
        {
            "mes": {"type": "string", "description": "AAAA-MM; padrão: mês atual"},
            "categoria": {"type": "string", "description": "nome ou parte do nome da categoria"},
            "relatorio": _RELATORIO,
        },
        (),
        consultar_despesas,
        P.despesas_ver,
    ),
    Ferramenta(
        "consultar_resultado",
        "Lucro real de um mês: lucro bruto das vendas − imposto estimado − comissões − "
        "despesas da loja, com o mês anterior para comparar, despesas por categoria, comissões "
        "por vendedor e o lucro real dos últimos meses.",
        {"mes": {"type": "string", "description": "AAAA-MM; padrão: mês atual"}},
        (),
        consultar_resultado,
        (P.custos_ver, P.despesas_ver),
    ),
    Ferramenta(
        "consultar_metas",
        "Metas de venda do mês por vendedor (quantidade e/ou faturamento, total e por "
        "moto/carro) e o realizado até agora. Quem não vê todas as metas recebe só a própria.",
        {"mes": {"type": "string", "description": "AAAA-MM; padrão: mês atual"}},
        (),
        consultar_metas,
        alguma=(P.metas_ver_todas, P.vendas_acompanhar),
    ),
    Ferramenta(
        "consultar_fipe",
        "Valor da tabela FIPE de um veículo (referência de mercado, não é o preço da loja): "
        "tipo, marca, modelo e ano do modelo. Devolve o nome do veículo na FIPE, o valor, o mês "
        "de referência e o código FIPE. Se a versão exata não for dita, usa a mais simples do "
        "modelo: diga na resposta qual versão foi consultada.",
        {
            "tipo": _TIPO,
            "marca": {"type": "string", "description": "ex.: Honda"},
            "modelo": {"type": "string", "description": "ex.: Biz 125"},
            "ano": {"type": "integer", "description": "ano do modelo; vazio = o mais recente"},
        },
        ("tipo", "marca", "modelo"),
        consultar_fipe,
        # de valores, o vendedor vê só o preço de vitrine (07/12/2026)
        alguma=VALORES_ALEM_DA_VITRINE,
    ),
)
_POR_NOME = {f.nome: f for f in FERRAMENTAS}


def disponiveis(usuario: Usuario) -> list[Ferramenta]:
    """As ferramentas que o perfil pode usar (as outras nem são mostradas ao modelo)."""
    return [f for f in FERRAMENTAS if f.liberada(usuario)]


@dataclass
class Execucao:
    conteudo: str  # JSON para o modelo
    erro: bool
    relatorio: schemas.AssistenteRelatorio | None = None  # tabela para a tela


def executar(db: Session, usuario: Usuario, nome: str, entrada: Any) -> tuple[str, bool]:
    """Roda uma ferramenta. Devolve (conteúdo JSON, é_erro). Nunca levanta exceção."""
    feito = executar_completo(db, usuario, nome, entrada)
    return feito.conteudo, feito.erro


def executar_completo(db: Session, usuario: Usuario, nome: str, entrada: Any) -> Execucao:
    """Como `executar`, com a tabela do relatório quando o modelo pediu (`relatorio: true`)."""
    ferramenta = _POR_NOME.get(nome)
    try:
        if ferramenta is None or ferramenta not in disponiveis(usuario):
            raise ErroFerramenta("Ferramenta indisponível para este perfil.")
        if not isinstance(entrada, dict):
            raise ErroFerramenta("Parâmetros inválidos.")
        resultado = ferramenta.executar(db, usuario, entrada)
        tabela = resultado.pop(_TABELA, None)
        if tabela is not None:
            resultado["tabela_na_tela"] = (
                f"{len(tabela.linhas)} linhas, com todos os itens: não repita a lista"
            )
        conteudo = json.dumps(resultado, ensure_ascii=False, separators=(",", ":"))
        return Execucao(conteudo, False, tabela)
    except ErroFerramenta as erro:
        return Execucao(json.dumps({"erro": str(erro)}, ensure_ascii=False), True)
    except HTTPException as erro:  # validação das funções das rotas (ex.: mês inválido)
        db.rollback()
        return Execucao(json.dumps({"erro": str(erro.detail)}, ensure_ascii=False), True)
