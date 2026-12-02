"""Documentos da venda: contrato de compra e venda, recibo, termo de garantia, termo de
responsabilidade (entrega) e termo de devolução (distrato, só da venda cancelada).

O mesmo mecanismo da notificação extrajudicial (`app/linha.py`): um texto de modelo com
variáveis entre chaves, preenchido com os dados da venda. O texto vem da biblioteca de modelos
(`app/modelos_documento.py`: o padrão do tipo, ou outro escolhido na emissão); sem padrão,
vale o provisório do sistema (abaixo), marcado "MODELO PROVISÓRIO" até o advogado da loja
mandar o texto dele. Formatação do texto: uma linha por parágrafo, linha só de maiúsculas é
título e `**assim**` é negrito. Os dados da loja (razão social, CNPJ, endereço, cidade) vêm do
ambiente do site (LOJA_*) e são preenchidos na página de impressão; o que faltar aparece
marcado para preencher à mão.

Recibo: o da venda (o que o comprador pagou no ato: entradas e troca) e um por entrada
(`parte`), para cada recebimento.
"""

from __future__ import annotations

from datetime import date, datetime, time, timedelta
from decimal import Decimal
from typing import Literal
from zoneinfo import ZoneInfo

from sqlalchemy.orm import Session

from app import linha
from app.config import obter_config
from app.models import (
    ConfiguracaoVenda,
    DevolucaoVenda,
    FormaDevolucao,
    SituacaoParcela,
    StatusVenda,
    TipoPagamento,
    Venda,
    VendaPagamento,
)
from app.venda_pagamentos import MEIO, descrever, descrever_troca, moeda, so_no_ato

TipoDocumento = Literal["contrato", "recibo", "garantia", "responsabilidade", "devolucao"]
TIPOS: tuple[TipoDocumento, ...] = (
    "contrato",
    "recibo",
    "garantia",
    "responsabilidade",
    "devolucao",
)
TITULOS: dict[str, str] = {
    "contrato": "Contrato de compra e venda",
    "recibo": "Recibo",
    "garantia": "Termo de garantia",
    "responsabilidade": "Termo de responsabilidade",
    "devolucao": "Termo de devolução",
}
# Documento que só existe na venda cancelada (os outros saem da venda ativa e continuam
# acessíveis depois do cancelamento, marcados "venda cancelada").
SO_DA_CANCELADA: frozenset[str] = frozenset({"devolucao"})

AVISO_MODELO_PROVISORIO = "MODELO PROVISÓRIO — revisar com o advogado da loja"
GARANTIA_DIAS_PADRAO = 90  # até o dono configurar (confirmar com o advogado da loja)

# Já com a preposição: "devolve R$ 100,00 por Pix", "em dinheiro".
FORMA_DEVOLUCAO: dict[FormaDevolucao, str] = {
    FormaDevolucao.pix: "por Pix",
    FormaDevolucao.dinheiro: "em dinheiro",
    FormaDevolucao.transferencia: "por transferência bancária",
    FormaDevolucao.estorno_cartao: "por estorno no cartão",
    FormaDevolucao.outro: "de outra forma (ver observações)",
}

# Variáveis dos documentos da venda. As da loja vêm do ambiente do site (LOJA_*), preenchidas
# na página de impressão; as outras, da venda.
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
    "km": "quilometragem do cadastro do veículo",
    "placa": "placa",
    "chassi": "chassi",
    "renavam": "RENAVAM",
    "valor": "valor da venda (R$)",
    "valor_extenso": "valor da venda por extenso",
    "preco_anunciado": "preço anunciado (R$)",
    "desconto": "desconto ou acréscimo sobre o anunciado (frase)",
    "forma_pagamento": "as partes do pagamento, uma depois da outra",
    "troca": "cláusula da troca (veículo recebido e avaliação)",
    "gravame": "cláusula da alienação (banco ou carnê da loja, com juros e total)",
    "taxa_juros_mes": "juros do crediário da loja ao mês (ex.: 2,50% ao mês)",
    "taxa_juros_ano": "taxa efetiva anual do crediário (ex.: 34,49% ao ano)",
    "total_parcelado": "total a pagar no crediário (nº de parcelas × parcela, R$)",
    "total_parcelado_extenso": "total a pagar no crediário por extenso",
    "multa_atraso": "multa por atraso da parcela (ex.: 2,00%)",
    "juros_atraso": "juros de mora da parcela em atraso (ex.: 1,00% ao mês)",
    "prazo_transferencia": "fim do prazo de 30 dias para a transferência (DD/MM/AAAA)",
    "garantia_texto": "prazo da garantia (dias e/ou km)",
    "garantia_ate": "último dia da garantia, contado da entrega (DD/MM/AAAA)",
    "garantia_km_ate": "km no hodômetro em que a garantia acaba",
    "garantia_clausula": "cláusula da garantia (prazo, até quando; ou “não há garantia "
    "contratual”)",
    "garantia_cobertura": "o que a garantia cobre (Configurações)",
    "valor_recibo": "valor do recibo (R$)",
    "valor_recibo_extenso": "valor do recibo por extenso",
    "referente": "a que se refere o recibo, já com “ao”/“à” (escreva “referente {referente}”)",
    "recebimento_recibo": "o que foi recebido, com o dinheiro e o veículo da troca separados",
    "forma_recibo": "como foi pago o valor do recibo",
    "data_recibo": "data do recebimento (DD/MM/AAAA)",
    "data_entrega": "data da entrega do veículo ao comprador (DD/MM/AAAA)",
    "hora_entrega": "hora da entrega do veículo ao comprador (ex.: 14h30)",
    "km_entrega": "quilometragem na entrega",
    "troca_responsabilidade": "cláusula do veículo da troca recebido pela loja na entrega",
}

# Só no termo de devolução (venda cancelada).
VARIAVEIS_DEVOLUCAO: dict[str, str] = {
    "data_cancelamento": "data do cancelamento da venda (DD/MM/AAAA)",
    "motivo_cancelamento": "motivo do cancelamento",
    "data_devolucao": "data da devolução do veículo (DD/MM/AAAA)",
    "hora_devolucao": "hora da devolução do veículo (ex.: 14h30)",
    "km_devolucao": "quilometragem na devolução",
    "valor_pago": "quanto o comprador pagou à loja (entradas e parcelas, R$)",
    "valor_pago_extenso": "quanto o comprador pagou, por extenso",
    "valor_devolvido": "valor devolvido ao comprador (R$)",
    "valor_devolvido_extenso": "valor devolvido por extenso",
    "forma_devolucao": "como a loja devolveu o valor, já com a preposição (“por Pix”, "
    "“em dinheiro”)",
    "valor_retido": "valor retido pela loja (R$; “nenhum” se não reteve)",
    "valor_retido_extenso": "valor retido por extenso",
    "motivo_retencao": "motivo da retenção",
    "devolucao_valores": "cláusula dos valores: o que foi pago, devolvido e retido",
    "quitacao": "cláusula da quitação (com a ressalva do financiamento, se houver)",
    "troca_devolvida": "cláusula do veículo da troca devolvido ao comprador",
    "situacao_pagamentos": "cláusula do que foi pago (entradas, financiamento, carnê cancelado)",
    "observacoes_devolucao": "estado do veículo e observações da devolução",
}


def variaveis(tipo: str) -> dict[str, str]:
    """As variáveis que o modelo deste tipo pode usar."""
    if tipo in SO_DA_CANCELADA:
        return {**VARIAVEIS, **VARIAVEIS_DEVOLUCAO}
    return VARIAVEIS


_CABECALHO = f"""{AVISO_MODELO_PROVISORIO}
(Rascunho do sistema, só para testar o preenchimento. Não use antes da revisão do advogado da \
loja.)
"""

_ASSINATURAS = """

______________________________________
{loja} — VENDEDORA


______________________________________
{comprador} — COMPRADOR(A)


Testemunhas: 1. _____________________________  2. _____________________________
"""

MODELOS_PADRAO: dict[str, str] = {
    "contrato": _CABECALHO
    + """
CONTRATO DE COMPRA E VENDA DE VEÍCULO

**VENDEDORA:** {loja}, CNPJ {cnpj}, com endereço em {endereco_loja}.

**COMPRADOR(A):** {comprador}, CPF/CNPJ {cpf}, residente em {endereco_comprador}, WhatsApp \
{telefone_comprador}.

**1. OBJETO.** A VENDEDORA vende ao(à) COMPRADOR(A) o veículo {veiculo}, cor {cor}, placa \
{placa}, chassi {chassi}, RENAVAM {renavam}, com {km} km, no estado em que se encontra, \
examinado e aprovado pelo(a) COMPRADOR(A).

**2. PREÇO.** O preço é de {valor} ({valor_extenso}), pago assim: {forma_pagamento}.

**3. TROCA.** {troca}

**4. ENTREGA.** A entrega do veículo ao(à) COMPRADOR(A) fica registrada, com data e hora, \
no termo de responsabilidade assinado na entrega. A partir dela, o(a) COMPRADOR(A) responde \
por multas, tributos e fatos ligados ao uso do veículo, como detalha esse termo.

**5. TRANSFERÊNCIA.** O(A) COMPRADOR(A) fará a transferência do veículo para o seu nome no \
órgão de trânsito em até 30 (trinta) dias, até {prazo_transferencia}.

**6. ALIENAÇÃO.** {gravame}

**7. GARANTIA.** {garantia_clausula}

**8. FORO.** Fica eleito o foro da comarca de {cidade_loja}.

{cidade_loja}, {data_venda}. Venda nº {numero_venda}.
"""
    + _ASSINATURAS,
    "recibo": _CABECALHO
    + """
RECIBO

**Valor: {valor_recibo}**

Recebemos de {comprador}, CPF/CNPJ {cpf}, {recebimento_recibo}, referente {referente}.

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
{veiculo}, cor {cor}, placa {placa}, chassi {chassi}, vendido em {data_venda} e entregue com \
{km_entrega} km.

**PRAZO:** {garantia_clausula}

**COBERTURA:** {garantia_cobertura}.

**NÃO COBRE:** desgaste natural de peças (pneus, freios, embreagem, relação, bateria, \
lâmpadas), mau uso, acidente, falta da manutenção indicada, uso em competição, alteração ou \
conserto feito fora da loja sem autorização.

**COMO USAR:** dentro do prazo, procure a loja com este termo. O veículo é avaliado na oficina \
indicada pela loja antes de qualquer conserto.

Esta garantia não substitui a garantia legal do Código de Defesa do Consumidor.

{cidade_loja}, {data_venda}.


______________________________________
{loja}


______________________________________
{comprador}
""",
    "responsabilidade": _CABECALHO
    + """
TERMO DE RESPONSABILIDADE NA ENTREGA DO VEÍCULO

**VENDEDORA:** {loja}, CNPJ {cnpj}, com endereço em {endereco_loja}.

**COMPRADOR(A):** {comprador}, CPF/CNPJ {cpf}, residente em {endereco_comprador}, WhatsApp \
{telefone_comprador}.

**VEÍCULO:** {veiculo}, cor {cor}, placa {placa}, chassi {chassi}, RENAVAM {renavam}, com \
{km_entrega} km na entrega. Venda nº {numero_venda}, de {data_venda}.

**1. ENTREGA.** O(A) COMPRADOR(A) recebe o veículo em {data_entrega}, no horário de \
{hora_entrega}.

**2. RESPONSABILIDADE.** A partir da data e da hora da entrega, o(a) COMPRADOR(A) assume a \
responsabilidade pelo veículo e pelo seu uso: multas e pontuação na habilitação por infrações \
de trânsito, tributos e encargos que recaírem sobre o veículo a partir da entrega, e a \
responsabilidade civil e criminal por fatos ligados ao veículo, inclusive acidentes e danos a \
terceiros.

**3. INDICAÇÃO DO CONDUTOR.** Enquanto o veículo estiver em nome da VENDEDORA, o(a) \
COMPRADOR(A) se compromete a assinar a indicação de condutor e a entregar cópia da sua CNH \
quando a VENDEDORA receber notificação de autuação de infração cometida a partir da entrega, \
dentro do prazo da notificação, para que a pontuação vá para a habilitação dele(a).

**4. TRANSFERÊNCIA.** O(A) COMPRADOR(A) se compromete a transferir o veículo para o seu nome \
no órgão de trânsito em até 30 (trinta) dias da compra, até {prazo_transferencia} (Código de \
Trânsito Brasileiro, art. 123, § 1º).

**5. COMUNICAÇÃO DE VENDA.** O(A) COMPRADOR(A) está ciente de que a VENDEDORA pode fazer a \
comunicação de venda do veículo ao órgão de trânsito (Código de Trânsito Brasileiro, art. 134).

**6. VEÍCULO DA TROCA.** {troca_responsabilidade}

**7. VISTORIA E ITENS RECEBIDOS.** O(A) COMPRADOR(A) declara que recebeu o veículo \
vistoriado, no estado em que se encontra, e os itens marcados abaixo:

(   ) CRLV (documento do veículo)
(   ) Chave reserva
(   ) Manual do proprietário
(   ) Ferramentas
(   ) Outros: __________________________________________

{cidade_loja}, {data_entrega}.
"""
    + _ASSINATURAS,
    "devolucao": _CABECALHO
    + """
TERMO DE DEVOLUÇÃO DE VEÍCULO E DISTRATO

**VENDEDORA:** {loja}, CNPJ {cnpj}, com endereço em {endereco_loja}.

**COMPRADOR(A):** {comprador}, CPF/CNPJ {cpf}, residente em {endereco_comprador}.

**1. OBJETO.** As partes desfazem a compra e venda nº {numero_venda}, de {data_venda}, do \
veículo {veiculo}, cor {cor}, placa {placa}, chassi {chassi}, RENAVAM {renavam}, pelo valor de \
{valor} ({valor_extenso}). Motivo: {motivo_cancelamento}.

**2. DEVOLUÇÃO DO VEÍCULO.** O(A) COMPRADOR(A) devolve o veículo à VENDEDORA em \
{data_devolucao}, no horário de {hora_devolucao}, com {km_devolucao} km. Estado do veículo e \
observações: {observacoes_devolucao}.

**3. VALORES.** {devolucao_valores}

**4. VEÍCULO DA TROCA.** {troca_devolvida}

**5. PAGAMENTOS DA VENDA.** {situacao_pagamentos}

**6. PERÍODO DE USO.** O(A) COMPRADOR(A) continua responsável pelas multas, pela pontuação, \
pelos tributos e pelos demais encargos ligados ao uso do veículo entre a entrega \
({data_entrega}, no horário de {hora_entrega}) e a devolução ({data_devolucao}, no horário de \
{hora_devolucao}), ainda que cobrados depois da devolução.

**7. QUITAÇÃO.** {quitacao}

{cidade_loja}, {data_devolucao}.
"""
    + _ASSINATURAS,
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


def tem_garantia(cfg: ConfiguracaoVenda | None) -> bool:
    """A loja dá garantia contratual (dias e/ou km)? Sem ela, não há termo de garantia."""
    return texto_garantia(cfg) is not None


def _percentual(valor: Decimal) -> str:
    return f"{valor:.2f}".replace(".", ",") + "%"


def _garantia(cfg: ConfiguracaoVenda | None, venda: Venda) -> dict[str, str | None]:
    """Prazo da garantia contado da ENTREGA (a data e o km da entrega). Sem a entrega
    informada, o último dia fica para preencher (o sistema não conta da data da venda)."""
    dias = cfg.garantia_dias if cfg is not None else GARANTIA_DIAS_PADRAO
    km = cfg.garantia_km if cfg is not None else None
    entregue = venda.entregue_em.astimezone(_fuso()).date() if venda.entregue_em else None
    ate = _data(entregue + timedelta(days=dias)) if dias and entregue else None
    km_ate = _km(venda.km_entrega + km) if km and venda.km_entrega is not None else None
    texto = texto_garantia(cfg)
    if texto is None:
        clausula = (
            "Não há garantia contratual. Vale a garantia legal do Código de Defesa do Consumidor."
        )
    else:
        limites = []
        if dias:
            limites.append(f"até {ate}" if ate else None)
        if km:
            limites.append(f"até {km_ate} km no hodômetro" if km_ate else None)
        conhecidos = [x for x in limites if x]
        quando = (
            f" ({' ou '.join(conhecidos)})"
            if conhecidos and len(conhecidos) == len(limites)
            else ""
        )
        rodados = " rodados" if km and not dias else ""
        clausula = (
            f"{texto}{rodados}, contados da entrega{quando}, nos termos do termo de garantia "
            "entregue com o veículo."
        )
    return {
        "garantia_texto": texto,
        "garantia_ate": ate,
        "garantia_km_ate": km_ate,
        "garantia_clausula": clausula,
    }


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


def as_hora(momento: datetime) -> str:
    """ "às 14h30", "à 1h05", "à 0h30" (com a crase certa)."""
    texto = hora(momento)
    return f"à {texto}" if momento.astimezone(_fuso()).hour <= 1 else f"às {texto}"


def _momento_entrega(venda: Venda) -> str | None:
    """ "em 29/11/2026, às 14h30" (None: entrega não informada)."""
    if not venda.entregue_em:
        return None
    dia = venda.entregue_em.astimezone(_fuso()).date()
    return f"em {_data(dia)}, {as_hora(venda.entregue_em)}"


def _clausula_troca(venda: Venda, partes: list[VendaPagamento]) -> str:
    trocas = [p for p in partes if p.tipo == TipoPagamento.troca]
    if not trocas:
        return "Não houve veículo recebido na troca."
    itens = "; ".join(
        f"{descrever_troca(p.troca or {})}, avaliado em {moeda(p.valor)}" for p in trocas
    )
    quando = _momento_entrega(venda)
    ate = (
        f"até a entrega dele à VENDEDORA, {quando}"
        if quando
        else "até a entrega dele à VENDEDORA, registrada com data e hora no termo de "
        "responsabilidade"
    )
    return (
        f"Como parte do pagamento, a VENDEDORA recebe do(a) COMPRADOR(A): {itens}. O(A) "
        "COMPRADOR(A) declara que o veículo da troca é seu, está livre de ônus, e responde por "
        f"multas, tributos e débitos dele {ate}."
    )


def _troca_na_entrega(partes: list[VendaPagamento]) -> str:
    """Termo de responsabilidade: na mesma data e hora, a loja recebe o veículo da troca."""
    trocas = [p for p in partes if p.tipo == TipoPagamento.troca]
    if not trocas:
        return "Não houve veículo recebido na troca."
    itens = "; ".join(descrever_troca(p.troca or {}) for p in trocas)
    plural = len(trocas) > 1
    return (
        f"Na mesma data e hora da entrega, a VENDEDORA recebe "
        f"{'os veículos' if plural else 'o veículo'} da troca ({itens}) e passa a responder "
        f"{'por eles' if plural else 'por ele'}: multas, tributos e encargos de antes da "
        "entrega continuam por conta do(a) COMPRADOR(A)."
    )


def _crediario(venda: Venda, partes: list[VendaPagamento]) -> dict[str, str | None]:
    """Juros, total e encargos do crediário da loja (CDC art. 52: taxa efetiva anual, juros de
    mora e soma total a pagar). Sem crediário na venda: "não se aplica"."""
    parte = next((p for p in partes if p.tipo == TipoPagamento.parcelado_loja), None)
    if parte is None:
        nada = "não se aplica"
        return dict.fromkeys(
            (
                "taxa_juros_mes",
                "taxa_juros_ano",
                "total_parcelado",
                "total_parcelado_extenso",
                "multa_atraso",
                "juros_atraso",
            ),
            nada,
        )
    taxa = parte.taxa_mes if parte.taxa_mes is not None else Decimal("0")
    anual = ((1 + taxa / 100) ** 12 - 1) * 100
    total = (
        parte.valor_parcela * parte.numero_parcelas
        if parte.valor_parcela and parte.numero_parcelas
        else None
    )
    carne = venda.cobranca
    multa = carne.multa_percentual if carne is not None else None
    juros = carne.juros_mes_percentual if carne is not None else None
    return {
        "taxa_juros_mes": f"{_percentual(taxa)} ao mês",
        "taxa_juros_ano": f"{_percentual(anual)} ao ano",
        "total_parcelado": moeda(total) if total else None,
        "total_parcelado_extenso": por_extenso(total) if total else None,
        # carnê sem multa ou sem juros configurados (Configurações → Cobrança): não há
        "multa_atraso": _percentual(multa) if multa else ("sem multa" if carne else None),
        "juros_atraso": f"{_percentual(juros)} ao mês"
        if juros
        else ("sem juros de mora" if carne else None),
    }


def _clausula_gravame(venda: Venda, partes: list[VendaPagamento]) -> str:
    for p in partes:
        if p.tipo == TipoPagamento.financiamento:
            contrato = f", contrato nº {p.contrato}" if p.contrato else ""
            banco = p.banco or "banco ou financeira indicado no contrato de financiamento"
            return (
                f"O valor de {moeda(p.valor)} é pago pelo financiamento de {banco}{contrato}; o "
                "veículo fica alienado fiduciariamente a esse credor até a quitação."
            )
        if p.tipo == TipoPagamento.parcelado_loja and p.numero_parcelas and p.valor_parcela:
            c = _crediario(venda, partes)
            taxa = p.taxa_mes or Decimal("0")
            juros = (
                f"com juros de {c['taxa_juros_mes']} ({c['taxa_juros_ano']})"
                if taxa > 0
                else "sem juros"
            )
            carne = venda.cobranca
            encargos = []
            if carne is not None and carne.multa_percentual:
                encargos.append(f"multa de {c['multa_atraso']}")
            if carne is not None and carne.juros_mes_percentual:
                encargos.append(f"juros de mora de {c['juros_atraso']}")
            atraso = f" Em atraso, a parcela tem {' e '.join(encargos)}." if encargos else ""
            return (
                f"O saldo de {moeda(p.valor)} é financiado pela VENDEDORA {juros}, em "
                f"{p.numero_parcelas} parcelas mensais de {moeda(p.valor_parcela)}, total de "
                f"{c['total_parcelado']} ({c['total_parcelado_extenso']}), pelo carnê emitido "
                f"pela VENDEDORA, com 1º vencimento em {_data(p.primeiro_vencimento)}.{atraso} O "
                "veículo fica alienado fiduciariamente à VENDEDORA até a quitação da última "
                "parcela."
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
        "troca": _clausula_troca(venda, partes),
        "gravame": _clausula_gravame(venda, partes),
        "prazo_transferencia": _data(linha.prazo_transferencia(venda)),
        "garantia_cobertura": cfg.garantia_cobertura if cfg else None,
        "troca_responsabilidade": _troca_na_entrega(partes),
    }
    dados.update(_garantia(cfg, venda))
    dados.update(_crediario(venda, partes))
    dados.update(_valores_recibo(venda, partes, parte))
    dados.update(_valores_entrega(venda))
    if venda.status == StatusVenda.cancelada:
        dados.update(_valores_devolucao(venda, partes))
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
            "recebimento_recibo": f"a quantia de {moeda(parte.valor)} ({por_extenso(parte.valor)})",
            "referente": f"à entrada da compra do veículo {veiculo} (venda nº {venda.id}, valor "
            f"total {moeda(venda.valor)})",
            "forma_recibo": meio,
            "data_recibo": _data(parte.recebido_em or venda.data_venda),
        }
    # Recibo da venda: o que o comprador pagou no ato (entradas e troca). O que vem do banco
    # ou do carnê não entra: tem recibo próprio (do banco; do Asaas, a cada parcela).
    no_ato = [p for p in partes if p.tipo in (TipoPagamento.entrada, TipoPagamento.troca)]
    total = sum((p.valor for p in no_ato), Decimal("0"))
    restante = venda.valor - total
    referente = f"ao pagamento da compra do veículo {veiculo} (venda nº {venda.id})"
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
        "recebimento_recibo": _recebimento(no_ato) if total > 0 else None,
        "referente": referente,
        "forma_recibo": "; ".join(descrever(p, a_vista=so_no_ato(partes)) for p in no_ato) or None,
        "data_recibo": _data(venda.data_venda),
    }


def _recebimento(no_ato: list[VendaPagamento]) -> str:
    """ "a quantia de R$ 9.900,00 (…)" ou, com troca, "o valor de R$ 12.900,00 (…), sendo
    R$ 9.900,00 em dinheiro (Pix) e R$ 3.000,00 no veículo recebido na troca (…)": quantia é
    dinheiro, e a loja não dá recibo de dinheiro que não recebeu."""
    dinheiro = [p for p in no_ato if p.tipo == TipoPagamento.entrada]
    trocas = [p for p in no_ato if p.tipo == TipoPagamento.troca]
    em_dinheiro = sum((p.valor for p in dinheiro), Decimal("0"))
    em_troca = sum((p.valor for p in trocas), Decimal("0"))
    total = em_dinheiro + em_troca
    if not trocas:
        return f"a quantia de {moeda(total)} ({por_extenso(total)})"
    veiculos = "; ".join(descrever_troca(p.troca or {}) for p in trocas)
    recebido = "nos veículos recebidos" if len(trocas) > 1 else "no veículo recebido"
    na_troca = f"{recebido} na troca ({veiculos})"
    if not dinheiro:
        return f"o valor de {moeda(total)} ({por_extenso(total)}), {na_troca}"
    meios = sorted({MEIO[p.meio] for p in dinheiro if p.meio})
    como = f" ({', '.join(meios)})" if meios else ""
    return (
        f"o valor de {moeda(total)} ({por_extenso(total)}), sendo {moeda(em_dinheiro)} em "
        f"dinheiro{como} e {moeda(em_troca)} {na_troca}"
    )


# ---------- termo de responsabilidade: entrega


def _fuso() -> ZoneInfo:
    return ZoneInfo(obter_config().fuso_horario)


def hora(momento: datetime) -> str:
    """14h30, 9h05 (no fuso da loja)."""
    local = momento.astimezone(_fuso())
    return f"{local.hour}h{local.minute:02d}"


def _km(valor: int | None) -> str | None:
    return f"{valor:,}".replace(",", ".") if valor is not None else None


def _valores_entrega(venda: Venda) -> dict[str, str | None]:
    """Data e hora da entrega (sem entrega informada, ficam para preencher à mão: o sistema
    não chuta a hora em que o comprador passou a responder pelo veículo)."""
    entregue = venda.entregue_em
    return {
        "data_entrega": _data(entregue.astimezone(_fuso()).date()) if entregue else None,
        "hora_entrega": hora(entregue) if entregue else None,
        "km_entrega": _km(venda.km_entrega),
    }


# ---------- termo de devolução (venda cancelada)


def _clausula_troca_devolvida(partes: list[VendaPagamento]) -> str:
    trocas = [p for p in partes if p.tipo == TipoPagamento.troca]
    if not trocas:
        return "Não houve veículo recebido na troca."
    itens = "; ".join(
        f"{descrever_troca(p.troca or {})}, avaliado em {moeda(p.valor)} na venda" for p in trocas
    )
    plural = len(trocas) > 1
    return (
        f"A VENDEDORA devolve ao(à) COMPRADOR(A) {'os veículos' if plural else 'o veículo'} "
        f"que recebeu como parte do pagamento: {itens}. A VENDEDORA responde pelas multas, "
        f"pelos tributos e pelos demais encargos {'deles' if plural else 'dele'} entre o "
        "recebimento e a devolução; os de antes do recebimento continuam por conta do(a) "
        "COMPRADOR(A)."
    )


def valor_pago(venda: Venda) -> Decimal:
    """Quanto o comprador pagou à loja em dinheiro: as entradas e as parcelas do carnê pagas
    (as estornadas já voltaram a ele pelo Asaas). Financiamento é do banco; troca é veículo."""
    entradas = sum(
        (p.valor for p in venda.pagamentos if p.tipo == TipoPagamento.entrada), Decimal("0")
    )
    carne = venda.cobranca
    parcelas = (
        sum(
            (x.valor_pago or x.valor for x in carne.parcelas if x.situacao == SituacaoParcela.paga),
            Decimal("0"),
        )
        if carne is not None
        else Decimal("0")
    )
    return entradas + parcelas


def _situacao_pagamentos(venda: Venda, partes: list[VendaPagamento]) -> str:
    """O que foi pago e como ficou cada parte depois do cancelamento. Só registra: estorno e
    quitação de financiamento não são feitos pelo sistema."""
    frases: list[str] = []
    entradas = [p for p in partes if p.tipo == TipoPagamento.entrada]
    if entradas:
        total = sum((p.valor for p in entradas), Decimal("0"))
        lista = "; ".join(descrever(p, a_vista=so_no_ato(partes)) for p in entradas)
        frases.append(
            f"No ato da venda, o(a) COMPRADOR(A) pagou {moeda(total)} à VENDEDORA ({lista})."
        )
    for p in partes:
        if p.tipo != TipoPagamento.financiamento:
            continue
        banco = p.banco or "banco ou financeira indicado no contrato de financiamento"
        contrato = f", contrato nº {p.contrato}" if p.contrato else ""
        dev = venda.devolucao
        situacao = (
            _sem_ponto(dev.financiamento_situacao)
            if dev is not None and dev.financiamento_situacao
            else "______________________________________ (preencher)"
        )
        frases.append(
            f"O valor de {moeda(p.valor)} estava previsto por financiamento de {banco}"
            f"{contrato}. Situação do financiamento e quem o quita junto ao banco ou à "
            f"financeira, inclusive a baixa do gravame: {situacao}."
        )
    carne = venda.cobranca
    parcelado = next((p for p in partes if p.tipo == TipoPagamento.parcelado_loja), None)
    if parcelado is not None:
        plano = (
            f" ({parcelado.numero_parcelas} parcelas de {moeda(parcelado.valor_parcela)})"
            if parcelado.numero_parcelas and parcelado.valor_parcela
            else ""
        )
        frase = (
            f"O carnê da VENDEDORA{plano} foi cancelado com o cancelamento da venda: as "
            "parcelas em aberto não serão cobradas."
        )
        estornadas = (
            sum(1 for x in carne.parcelas if x.situacao == SituacaoParcela.estornada)
            if carne is not None
            else 0
        )
        if estornadas:
            frase += (
                f" {estornadas} parcela{'s' if estornadas > 1 else ''} paga"
                f"{'s' if estornadas > 1 else ''} "
                f"{'foram estornadas' if estornadas > 1 else 'foi estornada'} ao(à) COMPRADOR(A)."
            )
        frases.append(frase)
    return " ".join(frases) or "Não houve pagamento além do descrito neste termo."


def _sem_ponto(texto: str | None) -> str | None:
    """Texto livre que entra no meio da frase do termo ("Motivo: {motivo}."): sem o ponto
    final de quem digitou, para não sair "reserva.." no documento."""
    if not texto:
        return texto
    return texto.strip().rstrip(".").rstrip() or None


def _valores_devolucao(venda: Venda, partes: list[VendaPagamento]) -> dict[str, str | None]:
    """Valores do termo de devolução. Sem os dados da devolução informados, os campos dela
    ficam para preencher à mão; o que vem da venda (troca, pagamentos, motivo) sai sempre."""
    dev = venda.devolucao
    cancelada = venda.cancelada_em.astimezone(_fuso()).date() if venda.cancelada_em else None
    pago = valor_pago(venda)
    financiada = any(p.tipo == TipoPagamento.financiamento for p in partes)
    quitacao = (
        "Cumprido o que está neste termo, as partes dão uma à outra quitação quanto à compra e "
        "venda desfeita, nada mais tendo a reclamar uma da outra por ela"
    )
    if financiada:
        quitacao += (
            ", ressalvado o financiamento bancário descrito neste termo, que segue o que for "
            "acertado com o banco ou a financeira"
        )
    dados: dict[str, str | None] = {
        "data_cancelamento": _data(cancelada),
        "motivo_cancelamento": _sem_ponto(venda.motivo_cancelamento),
        "troca_devolvida": _clausula_troca_devolvida(partes),
        "situacao_pagamentos": _situacao_pagamentos(venda, partes),
        "valor_pago": moeda(pago),
        "valor_pago_extenso": por_extenso(pago),
        "quitacao": quitacao + ".",
        "data_devolucao": None,
        "hora_devolucao": None,
        "km_devolucao": None,
        "valor_devolvido": None,
        "valor_devolvido_extenso": None,
        "forma_devolucao": None,
        "valor_retido": None,
        "valor_retido_extenso": None,
        "motivo_retencao": None,
        "observacoes_devolucao": None,
        "devolucao_valores": None,
    }
    if dev is None:
        return dados
    devolvido = dev.valor_devolvido
    retido = dev.valor_retido
    # Retenção não informada NÃO é "nenhuma": só sai "nenhum" com 0 informado, ou quando o
    # devolvido é tudo o que foi pago. Sem isso, fica para preencher.
    sem_retencao = retido == 0 or (retido is None and devolvido is not None and devolvido == pago)
    dados.update(
        data_devolucao=_data(dev.data_devolucao),
        hora_devolucao=_hora_do_dia(dev.hora_devolucao),
        km_devolucao=_km(dev.km_devolucao),
        valor_devolvido=moeda(devolvido) if devolvido is not None else None,
        valor_devolvido_extenso=por_extenso(devolvido) if devolvido is not None else None,
        # sem valor devolvido, não há forma de devolução
        forma_devolucao=FORMA_DEVOLUCAO[dev.forma_devolucao]
        if dev.forma_devolucao and devolvido != 0
        else None,
        valor_retido="nenhum" if sem_retencao else (moeda(retido) if retido else None),
        valor_retido_extenso=por_extenso(retido) if retido else None,
        motivo_retencao="não se aplica" if sem_retencao else _sem_ponto(dev.motivo_retencao),
        observacoes_devolucao=_sem_ponto(dev.observacoes),
        devolucao_valores=_clausula_valores(pago, dev),
    )
    return dados


def _hora_do_dia(valor: time | None) -> str | None:
    return f"{valor.hour}h{valor.minute:02d}" if valor is not None else None


def _clausula_valores(pago: Decimal, dev: DevolucaoVenda) -> str | None:
    """A conta inteira, numa frase só: o que o comprador pagou, o que a loja devolve (e como)
    e o que retém (e por quê). Sem o valor devolvido informado, fica para preencher."""
    devolvido, retido = dev.valor_devolvido, dev.valor_retido
    if devolvido is None:
        return None
    if pago > 0:
        frases = [f"O(A) COMPRADOR(A) pagou à VENDEDORA {moeda(pago)} ({por_extenso(pago)})."]
    else:
        frases = ["O(A) COMPRADOR(A) não pagou valor em dinheiro à VENDEDORA nesta venda."]
    if devolvido == 0:
        frases.append("A VENDEDORA não devolve valor ao(à) COMPRADOR(A).")
    else:
        forma = (
            FORMA_DEVOLUCAO[dev.forma_devolucao]
            if dev.forma_devolucao
            else "na forma ____________________ (preencher)"
        )
        frases.append(
            f"A VENDEDORA devolve ao(à) COMPRADOR(A) {moeda(devolvido)} "
            f"({por_extenso(devolvido)}), {forma}."
        )
    if retido is not None and retido > 0:
        motivo = _sem_ponto(dev.motivo_retencao) or "____________________"
        frases.append(
            f"A VENDEDORA retém {moeda(retido)} ({por_extenso(retido)}). Motivo da retenção: "
            f"{motivo}."
        )
    elif retido == 0 or devolvido == pago:
        frases.append("A VENDEDORA não retém valor.")
    else:
        frases.append("Valor retido pela VENDEDORA e motivo: ______________________________.")
    return " ".join(frases)


# ---------- exemplo ilustrativo (prévia do modelo sem venda escolhida)


def valores_exemplo(tipo: str, dia: date) -> dict[str, str | None]:
    """Valores ILUSTRATIVOS para a prévia do modelo quando ninguém escolheu uma venda. A tela
    mostra que é exemplo; nada disto é de cliente de verdade."""
    venda = dia - timedelta(days=3)
    dados: dict[str, str | None] = {
        "numero_venda": "000",
        "data_venda": _data(venda),
        "data_hoje": _data(dia),
        "vendedor": "Vendedor Ilustrativo",
        "comprador": "Cliente Ilustrativo da Silva",
        "cpf": "000.000.000-00",
        "endereco_comprador": "Rua Exemplo, 100, Centro, Teresina/PI",
        "telefone_comprador": "(86) 90000-0000",
        "email_comprador": "cliente@exemplo.com",
        "veiculo": "Honda CG 160 Fan 2022/2022",
        "cor": "Vermelha",
        "km": "18.500",
        "placa": "ABC-1D23",
        "chassi": "9C2KC0000NR000000",
        "renavam": "00000000000",
        "valor": moeda(Decimal("14500")),
        "valor_extenso": por_extenso(Decimal("14500")),
        "preco_anunciado": moeda(Decimal("14900")),
        "desconto": f"desconto de {moeda(Decimal('400'))} sobre o preço anunciado de "
        f"{moeda(Decimal('14900'))}",
        "forma_pagamento": f"Entrada (Pix): {moeda(Decimal('4500'))}; Financiamento (Banco "
        f"Exemplo): {moeda(Decimal('10000'))}",
        "troca": "Não houve veículo recebido na troca.",
        "gravame": f"O valor de {moeda(Decimal('10000'))} é pago pelo financiamento de Banco "
        "Exemplo; o veículo fica alienado fiduciariamente a esse credor até a quitação.",
        "prazo_transferencia": _data(venda + timedelta(days=linha.PRAZO_TRANSFERENCIA)),
        "garantia_texto": f"{GARANTIA_DIAS_PADRAO} dias",
        "garantia_ate": _data(venda + timedelta(days=GARANTIA_DIAS_PADRAO)),
        "garantia_km_ate": None,
        "garantia_clausula": f"{GARANTIA_DIAS_PADRAO} dias, contados da entrega (até "
        f"{_data(venda + timedelta(days=GARANTIA_DIAS_PADRAO))}), nos termos do termo de "
        "garantia entregue com o veículo.",
        "garantia_cobertura": "motor e câmbio",
        "taxa_juros_mes": "não se aplica",
        "taxa_juros_ano": "não se aplica",
        "total_parcelado": "não se aplica",
        "total_parcelado_extenso": "não se aplica",
        "multa_atraso": "não se aplica",
        "juros_atraso": "não se aplica",
        "valor_recibo": moeda(Decimal("4500")),
        "valor_recibo_extenso": por_extenso(Decimal("4500")),
        "recebimento_recibo": f"a quantia de {moeda(Decimal('4500'))} "
        f"({por_extenso(Decimal('4500'))})",
        "referente": "ao pagamento da compra do veículo Honda CG 160 Fan (venda nº 000)",
        "forma_recibo": f"Entrada (Pix): {moeda(Decimal('4500'))}",
        "data_recibo": _data(venda),
        "data_entrega": _data(venda),
        "hora_entrega": "14h30",
        "km_entrega": "18.500",
        "troca_responsabilidade": "Não houve veículo recebido na troca.",
    }
    if tipo in SO_DA_CANCELADA:
        pago = Decimal("4500")
        dados.update(
            {
                "data_cancelamento": _data(dia),
                "motivo_cancelamento": "desistência do comprador",
                "data_devolucao": _data(dia),
                "hora_devolucao": "10h00",
                "km_devolucao": "18.620",
                "valor_pago": moeda(pago),
                "valor_pago_extenso": por_extenso(pago),
                "valor_devolvido": moeda(pago),
                "valor_devolvido_extenso": por_extenso(pago),
                "forma_devolucao": "por Pix",
                "valor_retido": "nenhum",
                "valor_retido_extenso": None,
                "motivo_retencao": "não se aplica",
                "devolucao_valores": f"O(A) COMPRADOR(A) pagou à VENDEDORA {moeda(pago)} "
                f"({por_extenso(pago)}). A VENDEDORA devolve ao(à) COMPRADOR(A) {moeda(pago)} "
                f"({por_extenso(pago)}), por Pix. A VENDEDORA não retém valor.",
                "troca_devolvida": "Não houve veículo recebido na troca.",
                "situacao_pagamentos": f"No ato da venda, o(a) COMPRADOR(A) pagou "
                f"{moeda(pago)} à VENDEDORA (Entrada (Pix): {moeda(pago)}).",
                "observacoes_devolucao": "veículo devolvido sem avarias",
                "quitacao": "Cumprido o que está neste termo, as partes dão uma à outra "
                "quitação quanto à compra e venda desfeita, nada mais tendo a reclamar uma da "
                "outra por ela.",
            }
        )
    return dados
