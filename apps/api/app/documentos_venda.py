"""Contrato de compra e venda, recibo e termo de garantia da venda.

O mesmo mecanismo da notificação extrajudicial (`app/linha.py`): um modelo de texto com
variáveis entre chaves, editável pelo dono em Configurações, preenchido com os dados da venda.
Sem modelo salvo, vale o provisório do sistema, marcado "MODELO PROVISÓRIO" até o advogado da
loja mandar o texto dele. Os dados da loja (razão social, CNPJ, endereço, cidade) vêm do
ambiente do site (LOJA_*) e são preenchidos na página de impressão; o que faltar aparece
marcado para preencher à mão.

Recibo: o da venda (o que o comprador pagou no ato: entradas e troca) e um por entrada
(`parte`), para cada recebimento.
"""

from __future__ import annotations

from datetime import date, timedelta
from decimal import Decimal
from typing import Literal

from sqlalchemy.orm import Session

from app import linha
from app.models import ConfiguracaoVenda, TipoPagamento, Venda, VendaPagamento
from app.venda_pagamentos import MEIO, descrever, descrever_troca, moeda, so_no_ato

TipoDocumento = Literal["contrato", "recibo", "garantia"]
TIPOS: tuple[TipoDocumento, ...] = ("contrato", "recibo", "garantia")
TITULOS: dict[str, str] = {
    "contrato": "Contrato de compra e venda",
    "recibo": "Recibo",
    "garantia": "Termo de garantia",
}

AVISO_MODELO_PROVISORIO = "MODELO PROVISÓRIO — revisar com o advogado da loja"
GARANTIA_DIAS_PADRAO = 90  # até o dono configurar (confirmar com o advogado da loja)

# Variáveis dos três documentos. As da loja vêm do ambiente do site (LOJA_*), preenchidas na
# página de impressão; as outras, da venda.
VARIAVEIS: dict[str, str] = {
    "loja": "razão social da loja (LOJA_RAZAO_SOCIAL)",
    "cnpj": "CNPJ da loja (LOJA_CNPJ)",
    "endereco_loja": "endereço da loja (LOJA_ENDERECO)",
    "cidade_loja": "cidade da loja (LOJA_CIDADE)",
    "numero_venda": "número da venda",
    "data_venda": "data da venda (DD/MM/AAAA)",
    "data_hoje": "data de hoje (DD/MM/AAAA)",
    "vendedor": "nome do vendedor",
    "comprador": "nome do comprador",
    "cpf": "CPF/CNPJ do comprador",
    "endereco_comprador": "endereço do comprador",
    "telefone_comprador": "WhatsApp do comprador",
    "email_comprador": "e-mail do comprador",
    "veiculo": "veículo (marca, modelo e ano)",
    "cor": "cor do veículo",
    "km": "quilometragem na venda",
    "placa": "placa",
    "chassi": "chassi",
    "renavam": "RENAVAM",
    "valor": "valor da venda (R$)",
    "valor_extenso": "valor da venda por extenso",
    "preco_anunciado": "preço anunciado (R$)",
    "desconto": "desconto ou acréscimo sobre o anunciado (frase)",
    "forma_pagamento": "as partes do pagamento, uma depois da outra",
    "troca": "cláusula da troca (veículo recebido e avaliação)",
    "gravame": "cláusula da alienação (banco ou carnê da loja)",
    "prazo_transferencia": "fim do prazo de 30 dias para a transferência (DD/MM/AAAA)",
    "garantia_texto": "prazo da garantia (dias e/ou km)",
    "garantia_ate": "último dia da garantia (DD/MM/AAAA)",
    "garantia_cobertura": "o que a garantia cobre (Configurações)",
    "valor_recibo": "valor do recibo (R$)",
    "valor_recibo_extenso": "valor do recibo por extenso",
    "referente": "a que se refere o recibo",
    "forma_recibo": "como foi pago o valor do recibo",
    "data_recibo": "data do recebimento (DD/MM/AAAA)",
}

_CABECALHO = f"""{AVISO_MODELO_PROVISORIO}
(Rascunho do sistema, só para testar o preenchimento. Não use antes da revisão do advogado da \
loja.)
"""

MODELOS_PADRAO: dict[str, str] = {
    "contrato": _CABECALHO
    + """
CONTRATO DE COMPRA E VENDA DE VEÍCULO

VENDEDORA: {loja}, CNPJ {cnpj}, com endereço em {endereco_loja}.

COMPRADOR(A): {comprador}, CPF/CNPJ {cpf}, residente em {endereco_comprador}, WhatsApp \
{telefone_comprador}.

1. OBJETO. A VENDEDORA vende ao(à) COMPRADOR(A) o veículo {veiculo}, cor {cor}, placa {placa}, \
chassi {chassi}, RENAVAM {renavam}, com {km} km, no estado em que se encontra, examinado e \
aprovado pelo(a) COMPRADOR(A).

2. PREÇO. O preço é de {valor} ({valor_extenso}), pago assim: {forma_pagamento}.

3. TROCA. {troca}

4. ENTREGA. O veículo é entregue nesta data. A partir da entrega, o(a) COMPRADOR(A) responde \
por multas, tributos e fatos ligados ao uso do veículo.

5. TRANSFERÊNCIA. O(A) COMPRADOR(A) fará a transferência do veículo para o seu nome no órgão \
de trânsito em até 30 (trinta) dias, até {prazo_transferencia}.

6. ALIENAÇÃO. {gravame}

7. GARANTIA. {garantia_texto}, nos termos do termo de garantia entregue com este contrato.

8. FORO. Fica eleito o foro da comarca de {cidade_loja}.

{cidade_loja}, {data_venda}. Venda nº {numero_venda}.


______________________________________
{loja} — VENDEDORA


______________________________________
{comprador} — COMPRADOR(A)


Testemunhas: 1. _____________________________  2. _____________________________
""",
    "recibo": _CABECALHO
    + """
RECIBO

Valor: {valor_recibo}

Recebemos de {comprador}, CPF/CNPJ {cpf}, a quantia de {valor_recibo} \
({valor_recibo_extenso}), referente a {referente}.

Forma de pagamento: {forma_recibo}.

Veículo: {veiculo}, placa {placa}, chassi {chassi}. Venda nº {numero_venda}, de {data_venda}.

Por ser verdade, firmamos o presente recibo.

{cidade_loja}, {data_recibo}.


______________________________________
{loja}
CNPJ {cnpj}
""",
    "garantia": _CABECALHO
    + """
TERMO DE GARANTIA

{loja}, CNPJ {cnpj}, garante ao(à) comprador(a) {comprador}, CPF/CNPJ {cpf}, o veículo \
{veiculo}, cor {cor}, placa {placa}, chassi {chassi}, vendido em {data_venda} com {km} km.

PRAZO: {garantia_texto}, contados da entrega (até {garantia_ate}).

COBERTURA: {garantia_cobertura}.

NÃO COBRE: desgaste natural de peças (pneus, freios, embreagem, relação, bateria, lâmpadas), \
mau uso, acidente, falta da manutenção indicada, uso em competição, alteração ou conserto feito \
fora da loja sem autorização.

COMO USAR: dentro do prazo, procure a loja com este termo. O veículo é avaliado na oficina \
indicada pela loja antes de qualquer conserto.

Esta garantia não substitui a garantia legal do Código de Defesa do Consumidor.

{cidade_loja}, {data_venda}.


______________________________________
{loja}


______________________________________
{comprador}
""",
}

_UNIDADES = (
    "zero um dois três quatro cinco seis sete oito nove dez onze doze treze catorze quinze "
    "dezesseis dezessete dezoito dezenove"
).split()
_DEZENAS = "_ _ vinte trinta quarenta cinquenta sessenta setenta oitenta noventa".split()
_CENTENAS = (
    "_ cento duzentos trezentos quatrocentos quinhentos seiscentos setecentos oitocentos novecentos"
).split()


def _ate_mil(n: int) -> str:
    """1 a 999 por extenso."""
    if n == 100:
        return "cem"
    partes = []
    c, resto = divmod(n, 100)
    if c:
        partes.append(_CENTENAS[c])
    if resto:
        if resto < 20:
            partes.append(_UNIDADES[resto])
        else:
            d, u = divmod(resto, 10)
            partes.append(_DEZENAS[d] + (f" e {_UNIDADES[u]}" if u else ""))
    return " e ".join(partes)


def _inteiro(n: int) -> str:
    if n == 0:
        return "zero"
    grupos = []
    escalas = (("", ""), ("mil", "mil"), ("milhão", "milhões"), ("bilhão", "bilhões"))
    k = 0
    while n:
        n, g = divmod(n, 1000)
        if g:
            sing, plur = escalas[k]
            if k == 1:
                texto = "mil" if g == 1 else f"{_ate_mil(g)} mil"
            elif k > 1:
                texto = f"{_ate_mil(g)} {sing if g == 1 else plur}"
            else:
                texto = _ate_mil(g)
            grupos.append((g, texto))
        k += 1
    grupos.reverse()
    saida = grupos[0][1]
    for g, texto in grupos[1:]:
        # "mil e quinhentos", "mil e vinte"; "mil, duzentos e trinta" fica "mil duzentos e trinta"
        ligacao = " e " if g < 100 or g % 100 == 0 else " "
        saida += ligacao + texto
    return saida


def por_extenso(valor: Decimal) -> str:
    """R$ por extenso: 14900 → "catorze mil e novecentos reais"; 1.5 → "um real e cinquenta
    centavos"; 1000000 → "um milhão de reais"."""
    centavos_total = int((valor * 100).quantize(Decimal("1")))
    reais, centavos = divmod(centavos_total, 100)
    partes = []
    if reais:
        texto = _inteiro(reais)
        if reais % 1_000_000 == 0:
            texto += " de"
        partes.append(f"{texto} {'real' if reais == 1 else 'reais'}")
    if centavos:
        partes.append(f"{_inteiro(centavos)} {'centavo' if centavos == 1 else 'centavos'}")
    return " e ".join(partes) if partes else "zero real"


def _data(dia: date | None) -> str | None:
    return dia.strftime("%d/%m/%Y") if dia else None


def configuracao(db: Session) -> ConfiguracaoVenda | None:
    return db.get(ConfiguracaoVenda, 1)


def modelo(db: Session, tipo: str) -> tuple[str, bool]:
    """(texto do modelo, é o provisório?). Sem modelo salvo, vale o provisório do sistema."""
    cfg = configuracao(db)
    salvo = getattr(cfg, f"{tipo}_modelo", None) if cfg is not None else None
    if salvo and salvo.strip():
        return salvo, "MODELO PROVISÓRIO" in salvo
    return MODELOS_PADRAO[tipo], True


def texto_garantia(cfg: ConfiguracaoVenda | None) -> str | None:
    """ "90 dias ou 3.000 km, o que vier primeiro" (None = sem garantia configurada). Sem
    configuração salva, vale o padrão de 90 dias."""
    dias = cfg.garantia_dias if cfg else GARANTIA_DIAS_PADRAO
    km = cfg.garantia_km if cfg else None
    partes = []
    if dias:
        partes.append(f"{dias} dias")
    if km:
        partes.append(f"{km:,} km".replace(",", "."))
    if not partes:
        return None
    if len(partes) == 2:
        return f"{partes[0]} ou {partes[1]}, o que vier primeiro"
    return partes[0]


def _documento(valor: str | None) -> str | None:
    return linha._documento(valor)


def _telefone(numero: str | None) -> str | None:
    if not numero:
        return None
    if len(numero) == 11:
        return f"({numero[:2]}) {numero[2:7]}-{numero[7:]}"
    if len(numero) == 10:
        return f"({numero[:2]}) {numero[2:6]}-{numero[6:]}"
    return numero


def _clausula_troca(partes: list[VendaPagamento]) -> str:
    trocas = [p for p in partes if p.tipo == TipoPagamento.troca]
    if not trocas:
        return "Não houve veículo recebido na troca."
    itens = "; ".join(
        f"{descrever_troca(p.troca or {})}, avaliado em {moeda(p.valor)}" for p in trocas
    )
    return (
        f"Como parte do pagamento, a VENDEDORA recebe do(a) COMPRADOR(A): {itens}. O(A) "
        "COMPRADOR(A) declara que o veículo da troca é seu, está livre de ônus, e responde por "
        "multas, tributos e débitos dele até esta data."
    )


def _clausula_gravame(partes: list[VendaPagamento]) -> str:
    for p in partes:
        if p.tipo == TipoPagamento.financiamento:
            contrato = f", contrato nº {p.contrato}" if p.contrato else ""
            banco = p.banco or "banco ou financeira indicado no contrato de financiamento"
            return (
                f"O valor de {moeda(p.valor)} é pago pelo financiamento de {banco}{contrato}; o "
                "veículo fica alienado fiduciariamente a esse credor até a quitação."
            )
        if p.tipo == TipoPagamento.parcelado_loja and p.numero_parcelas and p.valor_parcela:
            return (
                f"O saldo de {moeda(p.valor)} é pago em {p.numero_parcelas} parcelas mensais de "
                f"{moeda(p.valor_parcela)}, pelo carnê emitido pela VENDEDORA, com 1º vencimento "
                f"em {_data(p.primeiro_vencimento)}. O veículo fica alienado fiduciariamente à "
                "VENDEDORA até a quitação da última parcela."
            )
    return "Não há alienação fiduciária: o pagamento é feito na entrega."


def _desconto(venda: Venda) -> str:
    anunciado = venda.preco_anunciado
    if anunciado is None:
        return "sem preço anunciado"
    dif = venda.valor - anunciado
    if dif == 0:
        return f"pelo preço anunciado ({moeda(anunciado)})"
    if dif < 0:
        return f"desconto de {moeda(-dif)} sobre o preço anunciado de {moeda(anunciado)}"
    return f"acréscimo de {moeda(dif)} sobre o preço anunciado de {moeda(anunciado)}"


def valores(
    db: Session, venda: Venda, dia: date, parte: VendaPagamento | None = None
) -> dict[str, str | None]:
    """Valores da venda para os documentos (None = não cadastrado: a página marca para
    preencher). Os da loja ficam de fora: vêm do ambiente do site (LOJA_*)."""
    veiculo = venda.veiculo
    cliente = venda.cliente
    notificacao = linha.valores_notificacao(venda, dia)
    cfg = configuracao(db)
    partes = list(venda.pagamentos)
    garantia = texto_garantia(cfg)
    dias_garantia = cfg.garantia_dias if cfg is not None else GARANTIA_DIAS_PADRAO
    garantia_ate = (
        _data(venda.data_venda + timedelta(days=dias_garantia)) if dias_garantia else None
    )
    dados: dict[str, str | None] = {
        "numero_venda": str(venda.id),
        "data_venda": _data(venda.data_venda),
        "data_hoje": _data(dia),
        "vendedor": venda.vendedor.nome if venda.vendedor else None,
        "comprador": cliente.nome,
        "cpf": _documento(cliente.cpf_cnpj),
        "endereco_comprador": cliente.endereco_completo,
        "telefone_comprador": _telefone(cliente.telefone),
        "email_comprador": cliente.email,
        "veiculo": notificacao["veiculo"],
        "cor": veiculo.cor,
        "km": f"{veiculo.km:,}".replace(",", ".") if veiculo.km is not None else None,
        "placa": notificacao["placa"],
        "chassi": veiculo.chassi,
        "renavam": veiculo.renavam,
        "valor": moeda(venda.valor),
        "valor_extenso": por_extenso(venda.valor),
        "preco_anunciado": moeda(venda.preco_anunciado) if venda.preco_anunciado else None,
        "desconto": _desconto(venda),
        "forma_pagamento": "; ".join(descrever(p, a_vista=so_no_ato(partes)) for p in partes)
        or None,
        "troca": _clausula_troca(partes),
        "gravame": _clausula_gravame(partes),
        "prazo_transferencia": _data(linha.prazo_transferencia(venda)),
        "garantia_texto": garantia,
        "garantia_ate": garantia_ate,
        "garantia_cobertura": cfg.garantia_cobertura if cfg else None,
    }
    dados.update(_valores_recibo(venda, partes, parte))
    return dados


def _valores_recibo(
    venda: Venda, partes: list[VendaPagamento], parte: VendaPagamento | None
) -> dict[str, str | None]:
    veiculo = f"{venda.veiculo.marca} {venda.veiculo.modelo}"
    if parte is not None:  # recibo de uma entrada
        meio = MEIO[parte.meio] if parte.meio else None
        return {
            "valor_recibo": moeda(parte.valor),
            "valor_recibo_extenso": por_extenso(parte.valor),
            "referente": f"entrada da compra do veículo {veiculo} (venda nº {venda.id}, valor "
            f"total {moeda(venda.valor)})",
            "forma_recibo": meio,
            "data_recibo": _data(parte.recebido_em or venda.data_venda),
        }
    # Recibo da venda: o que o comprador pagou no ato (entradas e troca). O que vem do banco
    # ou do carnê não entra: tem recibo próprio (do banco; do Asaas, a cada parcela).
    no_ato = [p for p in partes if p.tipo in (TipoPagamento.entrada, TipoPagamento.troca)]
    total = sum((p.valor for p in no_ato), Decimal("0"))
    restante = venda.valor - total
    referente = f"pagamento da compra do veículo {veiculo} (venda nº {venda.id})"
    if restante > 0:
        resto = [p for p in partes if p.tipo not in (TipoPagamento.entrada, TipoPagamento.troca)]
        como = " e ".join(
            "financiamento" if p.tipo == TipoPagamento.financiamento else "carnê da loja"
            for p in resto
        )
        referente += (
            f", valor total {moeda(venda.valor)}; o restante, {moeda(restante)}, é pago pelo {como}"
        )
    return {
        "valor_recibo": moeda(total) if total > 0 else None,
        "valor_recibo_extenso": por_extenso(total) if total > 0 else None,
        "referente": referente,
        "forma_recibo": "; ".join(descrever(p, a_vista=so_no_ato(partes)) for p in no_ato) or None,
        "data_recibo": _data(venda.data_venda),
    }
