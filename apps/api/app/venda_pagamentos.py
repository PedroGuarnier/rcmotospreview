"""Venda nova: as partes do pagamento (entradas, troca, financiamento, parcelado na loja).

Regras (valem para a tela e para o assistente; `servicos.registrar_venda` é o caminho único):

- As partes somam EXATAMENTE o valor da venda, em centavos. Cada parte diz quanto cobre do
  valor: a entrada, a avaliação da troca, o valor financiado pelo banco e, no parcelado na
  loja, o principal (sem juros).
- Parcelado na loja: parcela pela Tabela Price com a taxa do crediário configurada pelo dono
  (0% = sem juros: principal ÷ parcelas). REGRA DOS CENTAVOS: todas as parcelas são iguais
  (o carnê do Asaas é um parcelamento de parcelas iguais) e a parcela é sempre arredondada
  PARA CIMA no centavo. Assim o carnê nunca recebe menos que o principal; a sobra do
  arredondamento (menos de 1 centavo por parcela) fica no total do carnê, aparece no resumo
  e não entra na soma das partes. Valor da parcela digitado à mão vale se o carnê cobrir o
  principal (nº de parcelas × parcela ≥ principal).
- Só uma alienação por venda: financiamento pelo banco OU parcelado na loja, um de cada.
- Troca: o veículo do cliente entra no estoque, na etapa Compra, pelo mesmo caminho do
  formulário (`criar_veiculo`), com valor de compra = avaliação e data de compra = data da
  venda. Não muda o lucro desta venda (é forma de receber). Placa ou chassi já cadastrado
  bloqueia. Precisa da permissão `vendas.troca` (cria estoque com valor de compra).
- Forma da venda (o campo antigo, usado em relatórios e na cobrança): parcelado na loja se
  houver parcelado; senão financiado se houver financiamento; senão à vista. A "entrada" da
  venda passa a ser tudo o que não é financiado nem parcelado (entradas + troca).
"""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass
from datetime import date, timedelta
from decimal import ROUND_CEILING, Decimal
from typing import Any

from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app import schemas
from app.models import (
    ConfiguracaoVenda,
    FormaPagamento,
    MeioPagamento,
    PosVenda,
    Situacao,
    SituacaoGravame,
    TipoPagamento,
    TipoVeiculo,
    Usuario,
    Veiculo,
    Venda,
    VendaPagamento,
)
from app.permissoes import P, pode
from app.tempo import hoje

# Só o seed --demo liga: os carnês dele são ilustrativos (nunca vão ao Asaas) e as vendas
# de exemplo são do passado, com 1º vencimento já vencido de propósito (a régua tem o que mostrar).
_ILUSTRATIVO: ContextVar[bool] = ContextVar("venda_ilustrativa", default=False)


@contextmanager
def dados_ilustrativos() -> Iterator[None]:
    """Vendas de exemplo do seed --demo: aceita 1º vencimento no passado."""
    marca = _ILUSTRATIVO.set(True)
    try:
        yield
    finally:
        _ILUSTRATIVO.reset(marca)


CENTAVO = Decimal("0.01")
DIAS_PRIMEIRO_VENCIMENTO = 30  # padrão do 1º vencimento do carnê: data da venda + 30 dias
PRIMEIRO_VENCIMENTO_MAXIMO = 120  # dias depois da venda
TAXA_MAXIMA = Decimal("10")  # % ao mês do crediário (o dono configura; acima disso é erro)

MEIO = {
    MeioPagamento.pix: "Pix",
    MeioPagamento.dinheiro: "dinheiro",
    MeioPagamento.debito: "cartão de débito",
    MeioPagamento.credito: "cartão de crédito",
    MeioPagamento.transferencia: "transferência",
}
TIPO = {
    TipoPagamento.entrada: "Entrada",
    TipoPagamento.troca: "Troca",
    TipoPagamento.financiamento: "Financiamento",
    TipoPagamento.parcelado_loja: "Parcelado na loja",
}


def moeda(valor: Decimal) -> str:
    texto = f"{valor:,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")
    return f"R$ {texto}"


def _data(dia: date | None) -> str:
    return dia.strftime("%d/%m/%Y") if dia else "—"


def _erro(codigo: int, mensagem: str) -> HTTPException:
    return HTTPException(codigo, mensagem)


# ---------- configuração (taxa do crediário e garantia)


def configuracao(db: Session) -> ConfiguracaoVenda:
    """A linha única de configuração da venda (criada na primeira vez, com os padrões)."""
    cfg = db.get(ConfiguracaoVenda, 1)
    if cfg is None:
        cfg = ConfiguracaoVenda(id=1, crediario_taxa_mes=Decimal("0.00"), garantia_dias=90)
        db.add(cfg)
        db.flush()
    return cfg


def taxa_crediario(db: Session) -> Decimal:
    cfg = db.get(ConfiguracaoVenda, 1)
    return cfg.crediario_taxa_mes if cfg is not None else Decimal("0.00")


# ---------- Tabela Price


def parcela_price(principal: Decimal, taxa_mes: Decimal, parcelas: int) -> Decimal:
    """Parcela da Tabela Price, arredondada PARA CIMA no centavo (regra dos centavos).

    PMT = P × i ÷ (1 − (1 + i)^−n); com taxa 0, P ÷ n."""
    if parcelas < 1:
        raise ValueError("Número de parcelas inválido.")
    if taxa_mes <= 0:
        bruto = principal / parcelas
    else:
        i = taxa_mes / 100
        bruto = principal * i / (1 - (1 + i) ** -parcelas)
    return bruto.quantize(CENTAVO, rounding=ROUND_CEILING)


def sobra_arredondamento(principal: Decimal, taxa_mes: Decimal, parcelas: int) -> Decimal:
    """Quanto o carnê passa do principal (juros + sobra dos centavos)."""
    return parcela_price(principal, taxa_mes, parcelas) * parcelas - principal


# ---------- forma antiga → partes (assistente e chamadas antigas)


def partes_simples(
    *,
    valor: Decimal,
    forma: FormaPagamento,
    entrada: Decimal | None = None,
    banco: str | None = None,
    numero_parcelas: int | None = None,
    valor_parcela: Decimal | None = None,
    primeiro_vencimento: date | None = None,
    troca: schemas.PagamentoCriar | None = None,
) -> list[schemas.PagamentoCriar]:
    """Partes a partir da forma de pagamento (um campo por forma) e, se houver, da troca: o
    que sobra depois da entrada e da troca é pago à vista, pelo banco ou no carnê.
    ValueError quando entrada + troca passam do valor."""
    entrada = entrada or Decimal("0")
    partes: list[schemas.PagamentoCriar] = []
    if troca is not None:
        partes.append(troca)
    resto = valor - entrada - (troca.valor if troca else Decimal("0"))
    if resto < 0:
        raise ValueError(f"A entrada e a troca somam mais que o valor da venda ({moeda(valor)}).")
    if forma == FormaPagamento.a_vista:
        if entrada + resto > 0:
            partes.append(schemas.PagamentoCriar(tipo=TipoPagamento.entrada, valor=entrada + resto))
        return partes
    if entrada > 0:
        partes.append(schemas.PagamentoCriar(tipo=TipoPagamento.entrada, valor=entrada))
    if resto == 0:
        return partes
    if forma == FormaPagamento.financiado_banco:
        partes.append(
            schemas.PagamentoCriar(tipo=TipoPagamento.financiamento, valor=resto, banco=banco)
        )
    else:
        partes.append(
            schemas.PagamentoCriar(
                tipo=TipoPagamento.parcelado_loja,
                valor=resto,
                numero_parcelas=numero_parcelas,
                valor_parcela=valor_parcela,
                primeiro_vencimento=primeiro_vencimento,
            )
        )
    return partes


def partes_da_forma(dados: schemas.VendaCriar) -> list[schemas.PagamentoCriar]:
    """Monta as partes a partir da forma antiga (chamadas sem `pagamentos`)."""
    assert dados.forma is not None
    try:
        return partes_simples(
            valor=dados.valor,
            forma=dados.forma,
            entrada=dados.entrada,
            banco=dados.banco,
            numero_parcelas=dados.numero_parcelas,
            valor_parcela=dados.valor_parcela,
            primeiro_vencimento=dados.primeiro_vencimento,
        )
    except ValueError as exc:
        raise _erro(422, str(exc)) from exc


# ---------- conferência (antes de gravar)


@dataclass
class Plano:
    """As partes conferidas, com o que o servidor calculou (parcela, vencimento, taxa)."""

    partes: list[schemas.PagamentoCriar]
    forma: FormaPagamento
    taxa_mes: Decimal

    def do_tipo(self, tipo: TipoPagamento) -> list[schemas.PagamentoCriar]:
        return [p for p in self.partes if p.tipo == tipo]

    @property
    def parcelado(self) -> schemas.PagamentoCriar | None:
        return next(iter(self.do_tipo(TipoPagamento.parcelado_loja)), None)

    @property
    def financiamento(self) -> schemas.PagamentoCriar | None:
        return next(iter(self.do_tipo(TipoPagamento.financiamento)), None)


def forma_das_partes(partes: list[schemas.PagamentoCriar]) -> FormaPagamento:
    tipos = {p.tipo for p in partes}
    if TipoPagamento.parcelado_loja in tipos:
        return FormaPagamento.parcelado_loja
    if TipoPagamento.financiamento in tipos:
        return FormaPagamento.financiado_banco
    return FormaPagamento.a_vista


def diferenca(valor: Decimal, partes: list[schemas.PagamentoCriar]) -> Decimal:
    """valor − soma das partes: positivo = falta; negativo = sobra."""
    return valor - sum((p.valor for p in partes), Decimal("0"))


def _placa(placa: str) -> str:
    return f"{placa[:3]}-{placa[3:]}"


def _conferir_troca(db: Session, partes: list[schemas.PagamentoCriar], vendido: Veiculo) -> None:
    vistos: dict[tuple[str, str], int] = {}
    for n, parte in enumerate(partes, start=1):
        troca = parte.troca
        assert troca is not None
        for campo, valor, nome in (
            (Veiculo.placa, troca.placa, "placa"),
            (Veiculo.chassi, troca.chassi, "chassi"),
        ):
            if not valor:
                continue
            texto = _placa(valor) if nome == "placa" else valor
            artigo = "a placa" if nome == "placa" else "o chassi"
            if (nome, valor) in vistos:
                raise _erro(
                    status.HTTP_409_CONFLICT,
                    f"Veículo da troca: {artigo} {texto} aparece em duas trocas desta venda.",
                )
            vistos[(nome, valor)] = n
            if getattr(vendido, nome) == valor:
                raise _erro(
                    status.HTTP_409_CONFLICT,
                    f"Veículo da troca: {artigo} {texto} é do próprio veículo que está sendo "
                    "vendido. Confira os dados da troca.",
                )
            outro = db.scalar(select(Veiculo).where(campo == valor))
            if outro is not None:
                raise _erro(
                    status.HTTP_409_CONFLICT,
                    f"Veículo da troca: {artigo} {texto} já está cadastrad"
                    f"{'a' if nome == 'placa' else 'o'} no sistema ({outro.descricao}). "
                    "Confira os dados; se é o mesmo veículo voltando para a loja, fale com o dono "
                    "antes de registrar a venda.",
                )


def conferir(
    db: Session,
    dados: schemas.VendaCriar,
    usuario: Usuario,
    veiculo: Veiculo,
    data_venda: date,
) -> Plano:
    """Confere as partes contra o valor e as regras de cada tipo (sem gravar nada)."""
    partes = [p.model_copy(deep=True) for p in (dados.pagamentos or partes_da_forma(dados))]
    for parte in partes:  # sempre em centavos ("3000" → 3000.00)
        parte.valor = parte.valor.quantize(CENTAVO)
        if parte.valor_parcela is not None:
            parte.valor_parcela = parte.valor_parcela.quantize(CENTAVO)
    falta = diferenca(dados.valor, partes)
    if falta > 0:
        raise _erro(
            422,
            f"As partes do pagamento somam {moeda(dados.valor - falta)}: faltam {moeda(falta)} "
            f"para fechar o valor da venda ({moeda(dados.valor)}).",
        )
    if falta < 0:
        raise _erro(
            422,
            f"As partes do pagamento somam {moeda(dados.valor - falta)}: passam {moeda(-falta)} "
            f"do valor da venda ({moeda(dados.valor)}).",
        )
    plano = Plano(partes=partes, forma=forma_das_partes(partes), taxa_mes=taxa_crediario(db))
    if len(plano.do_tipo(TipoPagamento.parcelado_loja)) > 1:
        raise _erro(422, "Use um parcelado na loja só (um carnê por venda).")
    if len(plano.do_tipo(TipoPagamento.financiamento)) > 1:
        raise _erro(422, "Use um financiamento só por venda.")
    if plano.parcelado and plano.financiamento:
        raise _erro(
            422,
            "Use financiamento pelo banco ou parcelado na loja, não os dois na mesma venda "
            "(o veículo só pode ter uma alienação).",
        )

    for parte in plano.do_tipo(TipoPagamento.entrada):
        if parte.recebido_em is not None and parte.recebido_em > hoje():
            raise _erro(422, "A data de recebimento da entrada não pode ser futura.")

    trocas = plano.do_tipo(TipoPagamento.troca)
    if trocas:
        if not pode(usuario, P.vendas_troca):
            raise _erro(
                status.HTTP_403_FORBIDDEN,
                "Venda com troca: o veículo recebido entra no estoque com valor de compra, e o "
                "seu perfil não faz isso. Peça ao gerente ou ao dono para registrar.",
            )
        _conferir_troca(db, trocas, veiculo)

    parcelado = plano.parcelado
    if parcelado is not None:
        n = parcelado.numero_parcelas
        assert n is not None
        sugerida = parcela_price(parcelado.valor, plano.taxa_mes, n)
        if parcelado.valor_parcela is None:
            parcelado.valor_parcela = sugerida
        elif parcelado.valor_parcela * n < parcelado.valor:
            minimo = parcela_price(parcelado.valor, Decimal("0"), n)
            raise _erro(
                422,
                f"O carnê não cobre o valor parcelado: {n}× {moeda(parcelado.valor_parcela)} = "
                f"{moeda(parcelado.valor_parcela * n)}, menos que {moeda(parcelado.valor)}. "
                f"A parcela precisa ser de pelo menos {moeda(minimo)}"
                + (f" (pela taxa do crediário, {moeda(sugerida)})." if sugerida != minimo else "."),
            )
        if parcelado.primeiro_vencimento is None:
            parcelado.primeiro_vencimento = data_venda + timedelta(days=DIAS_PRIMEIRO_VENCIMENTO)
        if parcelado.primeiro_vencimento <= data_venda:
            raise _erro(422, "O 1º vencimento do carnê precisa ser depois da data da venda.")
        if parcelado.primeiro_vencimento < hoje() and not _ILUSTRATIVO.get():
            # Venda lançada com data antiga: o padrão (venda + 30 dias) pode já ter passado, e o
            # Asaas não aceita carnê com vencimento no passado (o carnê ficaria com erro).
            raise _erro(
                422,
                f"O 1º vencimento do carnê ({_data(parcelado.primeiro_vencimento)}) já passou: o "
                "Asaas não cria carnê com vencimento no passado. Escolha uma data a partir de "
                f"hoje ({_data(hoje())}).",
            )
        if parcelado.primeiro_vencimento > data_venda + timedelta(days=PRIMEIRO_VENCIMENTO_MAXIMO):
            raise _erro(
                422,
                f"O 1º vencimento do carnê pode ser no máximo {PRIMEIRO_VENCIMENTO_MAXIMO} dias "
                "depois da venda.",
            )
    return plano


# ---------- gravação (na transação da venda)


def descrever_troca(troca: Any) -> str:
    """ "Honda Biz 125 2019/2019, prata, placa ABC-1D23, 25.000 km" (dict gravado ou o schema)"""
    if hasattr(troca, "model_dump"):
        troca = troca.model_dump(mode="json")
    anos = "/".join(
        str(a) for a in (troca.get("ano_fabricacao"), troca.get("ano_modelo")) if a is not None
    )
    nome = " ".join(p for p in (troca.get("marca"), troca.get("modelo"), anos) if p)
    partes = [nome]
    if troca.get("cor"):
        partes.append(str(troca["cor"]).lower())
    if troca.get("placa"):
        partes.append(f"placa {_placa(troca['placa'])}")
    if troca.get("chassi"):
        partes.append(f"chassi {troca['chassi']}")
    if troca.get("km") is not None:
        km = f"{troca['km']:,}".replace(",", ".")
        partes.append(f"{km} km")
    return ", ".join(partes)


def so_no_ato(partes: list[VendaPagamento] | list[schemas.PagamentoCriar]) -> bool:
    """Venda à vista: todas as partes são recebimentos no ato (nada de troca, banco ou carnê)."""
    return bool(partes) and all(p.tipo == TipoPagamento.entrada for p in partes)


def descrever(parte: VendaPagamento | schemas.PagamentoCriar, *, a_vista: bool = False) -> str:
    """Uma linha para tela e documentos: "Entrada (Pix): R$ 2.000,00". Na venda à vista
    (`a_vista`, ver `so_no_ato`) o recebimento sai como "À vista (Pix): …": "entrada" no
    contrato daria a entender que falta um saldo."""
    t = parte.tipo
    if t == TipoPagamento.entrada:
        meio = f" ({MEIO[parte.meio]})" if parte.meio else ""
        return f"{'À vista' if a_vista else 'Entrada'}{meio}: {moeda(parte.valor)}"
    if t == TipoPagamento.troca:
        troca = descrever_troca(parte.troca or {})
        return f"Troca ({troca}), avaliada em {moeda(parte.valor)}"
    if t == TipoPagamento.financiamento:
        texto = f"Financiamento ({parte.banco or 'banco a informar'}): {moeda(parte.valor)}"
        if parte.numero_parcelas and parte.valor_parcela:
            texto += f" em {parte.numero_parcelas}× {moeda(parte.valor_parcela)} no banco"
        return texto
    texto = f"Parcelado na loja: {moeda(parte.valor)}"
    if parte.numero_parcelas and parte.valor_parcela:
        texto += (
            f" em {parte.numero_parcelas}× {moeda(parte.valor_parcela)}"
            f" (1º vencimento {_data(parte.primeiro_vencimento)})"
        )
    return texto


def _veiculo_da_troca(
    db: Session, venda: Venda, parte: schemas.PagamentoCriar, usuario: Usuario
) -> Veiculo:
    from app.rotas.veiculos import criar_veiculo  # import aqui: as rotas importam servicos

    troca = parte.troca
    assert troca is not None
    obs = (
        f"Entrou na troca da venda nº {venda.id} ({venda.veiculo.descricao}), comprador "
        f"{venda.cliente.nome}, avaliado em {moeda(parte.valor)}."
    )
    if parte.observacao:
        obs += f"\n{parte.observacao}"
    dados = schemas.VeiculoCriar(
        **troca.model_dump(),
        valor_compra=parte.valor,
        data_compra=venda.data_venda,
        situacao=Situacao.compra,
        observacoes=obs,
    )
    return criar_veiculo(db, dados, usuario, commit=False)


def gravar(db: Session, venda: Venda, plano: Plano, usuario: Usuario) -> None:
    """Grava as partes, preenche os campos antigos da venda (forma, entrada, plano do carnê),
    cria os veículos da troca e liga o financiamento ao gravame. Na transação da venda."""
    venda.forma = plano.forma
    fora = (TipoPagamento.financiamento, TipoPagamento.parcelado_loja)
    if plano.forma == FormaPagamento.a_vista:
        venda.entrada = None
    else:
        venda.entrada = sum((p.valor for p in plano.partes if p.tipo not in fora), Decimal("0"))
    financiamento, parcelado = plano.financiamento, plano.parcelado
    venda.banco = financiamento.banco if financiamento else None
    if parcelado is not None:
        venda.numero_parcelas = parcelado.numero_parcelas
        venda.valor_parcela = parcelado.valor_parcela
        venda.primeiro_vencimento = parcelado.primeiro_vencimento
    else:
        venda.numero_parcelas = venda.valor_parcela = venda.primeiro_vencimento = None
    db.flush()  # a venda precisa do número (vai na observação do veículo da troca)

    # Os veículos da troca primeiro (cada um faz flush ao conferir a placa no banco)
    veiculos_troca = {
        ordem: _veiculo_da_troca(db, venda, parte, usuario)
        for ordem, parte in enumerate(plano.partes)
        if parte.tipo == TipoPagamento.troca
    }
    for ordem, parte in enumerate(plano.partes):
        linha = VendaPagamento(
            venda=venda,
            ordem=ordem,
            tipo=parte.tipo,
            valor=parte.valor,
            meio=parte.meio,
            recebido_em=(parte.recebido_em or venda.data_venda)
            if parte.tipo == TipoPagamento.entrada
            else None,
            banco=parte.banco,
            contrato=parte.contrato,
            numero_parcelas=parte.numero_parcelas,
            valor_parcela=parte.valor_parcela,
            primeiro_vencimento=parte.primeiro_vencimento,
            taxa_mes=plano.taxa_mes if parte.tipo == TipoPagamento.parcelado_loja else None,
            observacao=parte.observacao,
        )
        if parte.tipo == TipoPagamento.troca:
            assert parte.troca is not None
            linha.troca = parte.troca.model_dump(mode="json")
            linha.veiculo_troca = veiculos_troca[ordem]
        db.add(linha)

    # Financiamento: banco e contrato vão para o gravame da linha do veículo (o mesmo lugar
    # que a equipe edita depois), sem duplicar. A situação fica "sem registro" até a equipe
    # marcar o registro na B3.
    if financiamento is not None and (financiamento.banco or financiamento.contrato):
        db.add(
            PosVenda(
                venda=venda,
                gravame_situacao=SituacaoGravame.sem_gravame,
                gravame_credor=financiamento.banco,
                gravame_contrato=financiamento.contrato,
            )
        )
    db.flush()


# ---------- cancelamento da venda: o veículo da troca


def _troca_intacta(veiculo: Veiculo, parte: VendaPagamento) -> str | None:
    """Por que o veículo da troca não pode sair sozinho do estoque (None = pode)."""
    if veiculo.vendas:
        return "já foi vendido"
    if veiculo.situacao != Situacao.compra:
        return "já mudou de etapa"
    if veiculo.custos or veiculo.fotos or veiculo.debitos:
        return "já tem custos, fotos ou débitos lançados"
    troca = parte.troca or {}
    campos = ("tipo", "marca", "modelo", "ano_fabricacao", "ano_modelo", "cor", "km", "placa")
    campos += ("chassi", "renavam")
    for campo in campos:
        atual = getattr(veiculo, campo)
        if isinstance(atual, TipoVeiculo):
            atual = atual.value
        if atual != troca.get(campo):
            return "teve os dados alterados"
    if veiculo.valor_compra != parte.valor or veiculo.preco_venda is not None:
        return "teve os valores alterados"
    if veiculo.renave_entrada_em is not None:
        return "já tem a entrada no RENAVE anotada"
    # Qualquer outra edição depois do cadastro (observações, protocolo…): `atualizado_em` só
    # muda numa transação depois da venda. Laudo de procedência consultado depois também conta.
    if veiculo.atualizado_em > veiculo.criado_em:
        return "teve os dados alterados"
    if any(laudo.criado_em > veiculo.criado_em for laudo in veiculo.laudos):
        return "já tem consulta de procedência feita depois da troca"
    return None


def desfazer_trocas(db: Session, venda: Venda) -> list[str]:
    """No cancelamento da venda: tira do estoque os veículos da troca que ninguém mexeu.
    Se algum já foi alterado ou vendido, recusa o cancelamento inteiro com a explicação."""
    saem: list[Veiculo] = []
    for parte in venda.pagamentos:
        if parte.tipo != TipoPagamento.troca or parte.veiculo_troca_id is None:
            continue
        veiculo = db.scalar(
            select(Veiculo).where(Veiculo.id == parte.veiculo_troca_id).with_for_update()
        )
        if veiculo is None:
            continue
        motivo = _troca_intacta(veiculo, parte)
        if motivo:
            raise _erro(
                status.HTTP_409_CONFLICT,
                f"O veículo recebido na troca ({veiculo.descricao}) {motivo} no estoque. "
                "Ele não pode sair sozinho: resolva o veículo da troca primeiro (o dono pode "
                "desfazer as mudanças ou excluí-lo) e cancele a venda depois.",
            )
        saem.append(veiculo)
    removidos = []
    for veiculo in saem:
        removidos.append(veiculo.descricao)
        for parte in venda.pagamentos:
            if parte.veiculo_troca_id == veiculo.id:
                parte.veiculo_troca = None
        db.delete(veiculo)
    return removidos


def veiculos_da_troca(db: Session, veiculo_ids: list[int]) -> dict[int, int]:
    """veículo → venda em que entrou na troca (para mostrar a origem no estoque)."""
    if not veiculo_ids:
        return {}
    linhas = db.execute(
        select(VendaPagamento.veiculo_troca_id, VendaPagamento.venda_id).where(
            VendaPagamento.veiculo_troca_id.in_(veiculo_ids)
        )
    ).all()
    return {v: venda for v, venda in linhas if v is not None}
