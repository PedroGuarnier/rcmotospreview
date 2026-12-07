"""Minha área: a área pessoal de cada usuário (contas, receitas e veículos da pessoa).

Regras de privacidade (pedido do Thiago, 07/12/2026):
- Só a própria pessoa vê a própria área. Não existe rota para ver a área de outra pessoa,
  nem para o dono. Toda consulta daqui filtra por `usuario_id`.
- Nada daqui entra nos números da loja (painel, resultado, relatório do contador, assistente):
  são tabelas próprias (`pessoal_*`), que nenhum desses módulos lê.
- O histórico vai para `pessoal_historico` (só a pessoa vê), não para o `audit_log` do dono.
- O dono libera a área pessoa a pessoa (`Usuario.acesso_area_pessoal`). Desligar esconde,
  não apaga: os dados voltam se ligar de novo. Apagar é só pela própria pessoa ("Apagar tudo").
- Os dados ficam no servidor da loja: o administrador técnico tem acesso ao banco e o backup
  diário copia tudo. A tela diz isso com todas as letras.

Dinheiro que o dono põe na loja continua sendo aporte (`/aportes`): a área pessoal é para o que
não tem relação com a RC Motos.
"""

from dataclasses import dataclass
from datetime import date, timedelta
from decimal import Decimal

from fastapi import HTTPException
from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session, selectinload

from app import despesas as base
from app import relatorio_contador as rel
from app.models import (
    CategoriaPessoal,
    HistoricoPessoal,
    ItemVeiculoPessoal,
    LancamentoPessoal,
    RecorrentePessoal,
    TipoPessoal,
    Usuario,
    VeiculoPessoal,
)

ZERO = Decimal("0.00")

CATEGORIAS_PADRAO: dict[TipoPessoal, list[str]] = {
    TipoPessoal.despesa: [
        "Moradia",
        "Contas da casa",
        "Mercado",
        "Veículos",
        "Saúde",
        "Educação",
        "Lazer",
        "Cartão de crédito",
        "Impostos",
        "Outras",
    ],
    TipoPessoal.receita: ["Salário e pró-labore", "Aluguel recebido", "Rendimentos", "Outras"],
}
CATEGORIA_VEICULOS = "Veículos"

ITEM_VEICULO: dict[ItemVeiculoPessoal, str] = {
    ItemVeiculoPessoal.ipva: "IPVA",
    ItemVeiculoPessoal.licenciamento: "Licenciamento",
    ItemVeiculoPessoal.seguro: "Seguro",
    ItemVeiculoPessoal.revisao: "Revisão",
    ItemVeiculoPessoal.manutencao: "Manutenção",
    ItemVeiculoPessoal.multa: "Multa",
    ItemVeiculoPessoal.financiamento: "Financiamento",
    ItemVeiculoPessoal.combustivel: "Combustível",
    ItemVeiculoPessoal.outro: "Outro",
}

# Avisos (na tela por enquanto; no WhatsApp quando a Meta aprovar): o que é do veículo avisa
# 15 dias antes, 7 dias antes e no dia, como os débitos da linha do veículo; as outras contas,
# 7 dias antes e no dia. Vencido aparece até ser pago (ou excluído).
AVISO_VEICULO_DIAS = 15
AVISO_CONTA_DIAS = 7
PROXIMOS_DIAS = 30  # "o que vence nos próximos dias" do resumo

XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"


# ---------- datas


def competencia_de(vencimento: date | None, pagamento: date | None, hoje: date) -> date:
    """Mês do lançamento: o do vencimento; sem vencimento, o do pagamento; sem os dois, o atual."""
    return base.primeiro_dia(vencimento or pagamento or hoje)


def conferir_data(dia: date | None, nome: str) -> None:
    if dia is not None and not base.ANO_MIN <= dia.year <= base.ANO_MAX:
        raise HTTPException(422, f"{nome} inválida: confira o ano.")


# ---------- categorias e veículos (sempre da própria pessoa)


def garantir_categorias(db: Session, usuario_id: int) -> None:
    """Cria as categorias padrão na primeira vez que a pessoa abre a área."""
    if db.scalar(select(CategoriaPessoal.id).where(CategoriaPessoal.usuario_id == usuario_id)):
        return
    for tipo, nomes in CATEGORIAS_PADRAO.items():
        for ordem, nome in enumerate(nomes):
            db.add(CategoriaPessoal(usuario_id=usuario_id, tipo=tipo, nome=nome, ordem=ordem))
    db.info["historico_pessoal_silencioso"] = True  # criadas pelo sistema, não pela pessoa
    try:
        db.flush()
    finally:
        db.info.pop("historico_pessoal_silencioso", None)


def obter_categoria(
    db: Session, usuario_id: int, categoria_id: int, tipo: TipoPessoal, *, para_lancar=True
) -> CategoriaPessoal:
    categoria = db.get(CategoriaPessoal, categoria_id)
    if categoria is None or categoria.usuario_id != usuario_id:
        raise HTTPException(422, "Categoria não encontrada.")
    if categoria.tipo != tipo:
        qual = "despesa" if tipo == TipoPessoal.despesa else "receita"
        raise HTTPException(422, f'"{categoria.nome}" não é uma categoria de {qual}.')
    if para_lancar and not categoria.ativa:
        raise HTTPException(422, f'A categoria "{categoria.nome}" está desativada.')
    return categoria


def categoria_veiculos(db: Session, usuario_id: int) -> CategoriaPessoal | None:
    """A categoria "Veículos" da pessoa (padrão dos gastos com o veículo), se ainda existir."""
    return db.scalar(
        select(CategoriaPessoal).where(
            CategoriaPessoal.usuario_id == usuario_id,
            CategoriaPessoal.tipo == TipoPessoal.despesa,
            func.lower(CategoriaPessoal.nome) == CATEGORIA_VEICULOS.lower(),
            CategoriaPessoal.ativa.is_(True),
        )
    )


def obter_veiculo(db: Session, usuario_id: int, veiculo_id: int) -> VeiculoPessoal:
    veiculo = db.get(VeiculoPessoal, veiculo_id)
    if veiculo is None or veiculo.usuario_id != usuario_id:
        raise HTTPException(422, "Veículo não encontrado.")
    return veiculo


# ---------- recorrentes


def gerar_recorrentes(
    db: Session,
    hoje: date,
    *,
    usuario_id: int | None = None,
    recorrente_id: int | None = None,
    gravar: bool = True,
) -> int:
    """Gera o lançamento de cada mês que já começou (até o mês de `hoje`), uma vez só.

    Mesmo cuidado da despesa da loja (`app/despesas.py`): `gerada_ate` marca até onde foi,
    a chave única (recorrente, mês) garante no banco e a linha fica travada enquanto gera.
    Sem `usuario_id` (agendador), só de quem está ativo e com a área liberada: quem teve a
    área desligada tem os meses gerados quando a área voltar (a pessoa abre e eles aparecem).
    """
    limite = base.primeiro_dia(hoje)
    consulta = (
        select(RecorrentePessoal)
        .join(Usuario, Usuario.id == RecorrentePessoal.usuario_id)
        .where(RecorrentePessoal.ativa.is_(True))
        .order_by(RecorrentePessoal.id)
        .with_for_update(of=RecorrentePessoal)
    )
    if usuario_id is not None:
        consulta = consulta.where(RecorrentePessoal.usuario_id == usuario_id)
    else:
        consulta = consulta.where(Usuario.ativo.is_(True), Usuario.acesso_area_pessoal.is_(True))
    if recorrente_id is not None:
        consulta = consulta.where(RecorrentePessoal.id == recorrente_id)
    geradas = 0
    for rec in db.scalars(consulta).all():
        mes = base.proxima_competencia(rec)
        while mes is not None and mes <= limite:
            existe = db.scalar(
                select(LancamentoPessoal.id).where(
                    LancamentoPessoal.recorrente_id == rec.id, LancamentoPessoal.competencia == mes
                )
            )
            if existe is None:
                db.add(
                    LancamentoPessoal(
                        usuario_id=rec.usuario_id,
                        tipo=rec.tipo,
                        categoria_id=rec.categoria_id,
                        veiculo_id=rec.veiculo_id,
                        item_veiculo=rec.item_veiculo,
                        descricao=rec.descricao,
                        valor=rec.valor,
                        competencia=mes,
                        vencimento=base.dia_no_mes(mes, rec.dia),
                        observacao=rec.observacao,
                        recorrente_id=rec.id,
                    )
                )
                geradas += 1
            rec.gerada_ate = mes
            mes = base.proxima_competencia(rec)
    if gravar:
        db.commit()
    else:
        db.rollback()
    return geradas


# ---------- avisos


@dataclass
class Alerta:
    lancamento: LancamentoPessoal
    dias: int  # negativo = vencido há N dias
    gravidade: str  # vencido | hoje | semana | quinzena


def _gravidade(dias: int) -> str:
    if dias < 0:
        return "vencido"
    if dias == 0:
        return "hoje"
    return "semana" if dias <= 7 else "quinzena"


def alertas(db: Session, usuario_id: int, hoje: date) -> list[Alerta]:
    """O que precisa de atenção: conta vencida ou vencendo (veículo: 15 dias; outras: 7 dias)
    e receita prevista que passou da data sem ser recebida. Veículo guardado não avisa."""
    ate = hoje + timedelta(days=AVISO_VEICULO_DIAS)
    candidatos = db.scalars(
        select(LancamentoPessoal)
        .outerjoin(VeiculoPessoal, VeiculoPessoal.id == LancamentoPessoal.veiculo_id)
        .where(
            LancamentoPessoal.usuario_id == usuario_id,
            LancamentoPessoal.data_pagamento.is_(None),
            LancamentoPessoal.vencimento.is_not(None),
            LancamentoPessoal.vencimento <= ate,
            func.coalesce(VeiculoPessoal.ativo, True).is_(True),
        )
        .options(selectinload(LancamentoPessoal.categoria), selectinload(LancamentoPessoal.veiculo))
        .order_by(LancamentoPessoal.vencimento, LancamentoPessoal.id)
    ).all()
    saida: list[Alerta] = []
    for lanc in candidatos:
        dias = (lanc.vencimento - hoje).days
        if lanc.tipo == TipoPessoal.receita:
            if dias >= 0:
                continue  # receita só avisa quando atrasa
        elif dias > (AVISO_VEICULO_DIAS if lanc.veiculo_id else AVISO_CONTA_DIAS):
            continue
        saida.append(Alerta(lanc, dias, _gravidade(dias)))
    return saida


# ---------- resumo do mês


def lancamentos_do_mes(db: Session, usuario_id: int, mes: date) -> list[LancamentoPessoal]:
    return list(
        db.scalars(
            select(LancamentoPessoal)
            .where(LancamentoPessoal.usuario_id == usuario_id, LancamentoPessoal.competencia == mes)
            .options(
                selectinload(LancamentoPessoal.categoria), selectinload(LancamentoPessoal.veiculo)
            )
            .order_by(
                LancamentoPessoal.data_pagamento.is_not(None),  # pendentes primeiro
                func.coalesce(LancamentoPessoal.vencimento, LancamentoPessoal.data_pagamento),
                LancamentoPessoal.id,
            )
        )
    )


@dataclass
class Totais:
    entradas: Decimal = ZERO
    recebido: Decimal = ZERO
    a_receber: Decimal = ZERO
    saidas: Decimal = ZERO
    pago: Decimal = ZERO
    a_pagar: Decimal = ZERO
    vencido: Decimal = ZERO

    @property
    def saldo_previsto(self) -> Decimal:
        return self.entradas - self.saidas

    @property
    def saldo_realizado(self) -> Decimal:
        return self.recebido - self.pago


def totais(itens: list[LancamentoPessoal], hoje: date) -> Totais:
    t = Totais()
    for lanc in itens:
        if lanc.tipo == TipoPessoal.receita:
            t.entradas += lanc.valor
            if lanc.quitado:
                t.recebido += lanc.valor
            else:
                t.a_receber += lanc.valor
        else:
            t.saidas += lanc.valor
            if lanc.quitado:
                t.pago += lanc.valor
            else:
                t.a_pagar += lanc.valor
                if lanc.vencimento and lanc.vencimento < hoje:
                    t.vencido += lanc.valor
    return t


def totais_por_mes(db: Session, usuario_id: int, ate: date, meses: int = 6) -> list[dict]:
    """Entradas e saídas de cada um dos últimos `meses` meses (até `ate`, inclusive)."""
    desde = base.somar_meses(ate, -(meses - 1))
    linhas = db.execute(
        select(
            LancamentoPessoal.competencia, LancamentoPessoal.tipo, func.sum(LancamentoPessoal.valor)
        )
        .where(
            LancamentoPessoal.usuario_id == usuario_id,
            LancamentoPessoal.competencia >= desde,
            LancamentoPessoal.competencia <= ate,
        )
        .group_by(LancamentoPessoal.competencia, LancamentoPessoal.tipo)
    ).all()
    saida = []
    for i in range(meses):
        mes = base.somar_meses(desde, i)
        soma = {tipo: Decimal(v) for m, tipo, v in linhas if m == mes}
        saida.append(
            {
                "mes": base.texto_mes(mes),
                "entradas": soma.get(TipoPessoal.receita, ZERO),
                "saidas": soma.get(TipoPessoal.despesa, ZERO),
            }
        )
    return saida


def proximos(db: Session, usuario_id: int, hoje: date, limite: int = 8) -> list[LancamentoPessoal]:
    """Contas e receitas pendentes que vencem de hoje até PROXIMOS_DIAS dias (qualquer mês)."""
    return list(
        db.scalars(
            select(LancamentoPessoal)
            .where(
                LancamentoPessoal.usuario_id == usuario_id,
                LancamentoPessoal.data_pagamento.is_(None),
                LancamentoPessoal.vencimento >= hoje,
                LancamentoPessoal.vencimento <= hoje + timedelta(days=PROXIMOS_DIAS),
            )
            .options(
                selectinload(LancamentoPessoal.categoria), selectinload(LancamentoPessoal.veiculo)
            )
            .order_by(LancamentoPessoal.vencimento, LancamentoPessoal.id)
            .limit(limite)
        )
    )


# ---------- baixar e apagar tudo


def _aba_lancamentos(itens: list[LancamentoPessoal], hoje: date) -> rel.Aba:
    aba = rel.Aba(
        slug="lancamentos",
        nome="Lançamentos",
        colunas=[
            "Mês",
            "Tipo",
            "Categoria",
            "Descrição",
            "Veículo",
            "Item do veículo",
            "Valor (R$)",
            "Vencimento",
            "Pago / recebido em",
            "Situação",
            "Observação",
        ],
        larguras=[10, 10, 20, 36, 22, 16, 14, 13, 16, 14, 40],
    )
    for lanc in itens:
        if lanc.quitado:
            situacao = "Recebida" if lanc.tipo == TipoPessoal.receita else "Paga"
        elif lanc.vencimento and lanc.vencimento < hoje:
            situacao = "Atrasada" if lanc.tipo == TipoPessoal.receita else "Vencida"
        else:
            situacao = "A receber" if lanc.tipo == TipoPessoal.receita else "A pagar"
        aba.linhas.append(
            [
                lanc.competencia.strftime("%m/%Y"),
                "Receita" if lanc.tipo == TipoPessoal.receita else "Despesa",
                lanc.categoria.nome,
                lanc.descricao,
                lanc.veiculo.descricao if lanc.veiculo else None,
                ITEM_VEICULO.get(lanc.item_veiculo) if lanc.item_veiculo else None,
                lanc.valor,
                lanc.vencimento,
                lanc.data_pagamento,
                situacao,
                lanc.observacao,
            ]
        )
    return aba


def exportar(db: Session, usuario: Usuario, hoje: date, formato: str) -> tuple[bytes, str, str]:
    """Tudo da área pessoal da pessoa: .xlsx (lançamentos, recorrentes e veículos) ou .csv
    (lançamentos). Devolve (conteúdo, nome do arquivo, tipo)."""
    itens = list(
        db.scalars(
            select(LancamentoPessoal)
            .where(LancamentoPessoal.usuario_id == usuario.id)
            .options(
                selectinload(LancamentoPessoal.categoria), selectinload(LancamentoPessoal.veiculo)
            )
            .order_by(LancamentoPessoal.competencia.desc(), LancamentoPessoal.vencimento)
        )
    )
    lancamentos = _aba_lancamentos(itens, hoje)
    nome = f"minha-area-{hoje:%Y-%m-%d}"
    if formato == "csv":
        return rel.csv_da_aba(lancamentos), f"{nome}.csv", "text/csv; charset=utf-8"

    recorrentes = rel.Aba(
        slug="recorrentes",
        nome="Recorrentes",
        colunas=["Tipo", "Categoria", "Descrição", "Valor (R$)", "Dia", "Desde", "Até", "Situação"],
        larguras=[10, 20, 36, 14, 6, 10, 10, 12],
    )
    for r in db.scalars(
        select(RecorrentePessoal)
        .where(RecorrentePessoal.usuario_id == usuario.id)
        .options(selectinload(RecorrentePessoal.categoria))
        .order_by(RecorrentePessoal.id)
    ):
        recorrentes.linhas.append(
            [
                "Receita" if r.tipo == TipoPessoal.receita else "Despesa",
                r.categoria.nome,
                r.descricao,
                r.valor,
                r.dia,
                r.inicio.strftime("%m/%Y"),
                r.fim.strftime("%m/%Y") if r.fim else None,
                "Ativa" if r.ativa else "Pausada",
            ]
        )
    veiculos = rel.Aba(
        slug="veiculos",
        nome="Veículos",
        colunas=["Veículo", "Tipo", "Placa", "Ano", "Cor", "Situação", "Observação"],
        larguras=[28, 8, 10, 6, 12, 12, 40],
    )
    for v in db.scalars(
        select(VeiculoPessoal)
        .where(VeiculoPessoal.usuario_id == usuario.id)
        .order_by(VeiculoPessoal.id)
    ):
        veiculos.linhas.append(
            [
                v.descricao,
                v.tipo.value.capitalize(),
                v.placa,
                v.ano,
                v.cor,
                "Em uso" if v.ativo else "Guardado/vendido",
                v.observacao,
            ]
        )
    conteudo = rel.xlsx(
        [lancamentos, recorrentes, veiculos], hoje, titulo_livro=f"Minha área — {usuario.nome}"
    )
    return conteudo, f"{nome}.xlsx", XLSX


def apagar_tudo(db: Session, usuario_id: int) -> list[str]:
    """Apaga a área pessoal inteira da pessoa (lançamentos, recorrentes, veículos, categorias e
    o histórico). Devolve os comprovantes para apagar do disco depois do commit.

    Por SQL direto, de propósito: o histórico pessoal também é apagado (é o pedido da pessoa),
    então não faz sentido gerar uma linha de histórico por registro apagado."""
    arquivos = [
        a
        for a in db.scalars(
            select(LancamentoPessoal.comprovante_arquivo).where(
                LancamentoPessoal.usuario_id == usuario_id,
                LancamentoPessoal.comprovante_arquivo.is_not(None),
            )
        )
        if a
    ]
    for modelo in (
        LancamentoPessoal,
        RecorrentePessoal,
        VeiculoPessoal,
        CategoriaPessoal,
        HistoricoPessoal,
    ):
        db.execute(delete(modelo).where(modelo.usuario_id == usuario_id))
    return arquivos
