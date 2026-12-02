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

from datetime import date, datetime, timedelta
from decimal import Decimal
from typing import Literal
from zoneinfo import ZoneInfo

from sqlalchemy.orm import Session

from app import linha
from app.config import obter_config
from app.models import (
    ConfiguracaoVenda,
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

FORMA_DEVOLUCAO: dict[FormaDevolucao, str] = {
    FormaDevolucao.pix: "Pix",
    FormaDevolucao.dinheiro: "dinheiro",
    FormaDevolucao.transferencia: "transferência bancária",
    FormaDevolucao.estorno_cartao: "estorno no cartão",
    FormaDevolucao.outro: "outra forma (ver observações)",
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
    "data_entrega": "data da entrega do veículo ao comprador (DD/MM/AAAA)",
    "hora_entrega": "hora da entrega do veículo ao comprador (ex.: 14h30)",
    "km_entrega": "quilometragem na entrega",
}

# Só no termo de devolução (venda cancelada).
VARIAVEIS_DEVOLUCAO: dict[str, str] = {
    "data_cancelamento": "data do cancelamento da venda (DD/MM/AAAA)",
    "motivo_cancelamento": "motivo do cancelamento",
    "data_devolucao": "data da devolução do veículo (DD/MM/AAAA)",
    "km_devolucao": "quilometragem na devolução",
    "valor_devolvido": "valor devolvido ao comprador (R$)",
    "valor_devolvido_extenso": "valor devolvido por extenso",
    "forma_devolucao": "como a loja devolveu o valor (Pix, dinheiro…)",
    "valor_retido": "valor retido pela loja (R$; “nenhum” se não reteve)",
    "motivo_retencao": "motivo da retenção",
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

**4. ENTREGA.** O veículo é entregue nesta data. A partir da entrega, o(a) COMPRADOR(A) \
responde por multas, tributos e fatos ligados ao uso do veículo, como detalha o termo de \
responsabilidade assinado na entrega.

**5. TRANSFERÊNCIA.** O(A) COMPRADOR(A) fará a transferência do veículo para o seu nome no \
órgão de trânsito em até 30 (trinta) dias, até {prazo_transferencia}.

**6. ALIENAÇÃO.** {gravame}

**7. GARANTIA.** {garantia_texto}, nos termos do termo de garantia entregue com este contrato.

**8. FORO.** Fica eleito o foro da comarca de {cidade_loja}.

{cidade_loja}, {data_venda}. Venda nº {numero_venda}.
"""
    + _ASSINATURAS,
    "recibo": _CABECALHO
    + """
RECIBO

**Valor: {valor_recibo}**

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

**PRAZO:** {garantia_texto}, contados da entrega (até {garantia_ate}).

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

**1. ENTREGA.** O(A) COMPRADOR(A) recebe o veículo em {data_entrega}, às {hora_entrega}.

**2. RESPONSABILIDADE.** A partir da data e da hora da entrega, o(a) COMPRADOR(A) assume a \
responsabilidade pelo veículo e pelo seu uso: multas e pontuação na habilitação por infrações \
de trânsito, tributos e encargos que recaírem sobre o veículo a partir da entrega, e a \
responsabilidade civil e criminal por fatos ligados ao veículo, inclusive acidentes e danos a \
terceiros.

**3. TRANSFERÊNCIA.** O(A) COMPRADOR(A) se compromete a transferir o veículo para o seu nome \
no órgão de trânsito em até 30 (trinta) dias da compra, até {prazo_transferencia} (Código de \
Trânsito Brasileiro, art. 123, § 1º).

**4. COMUNICAÇÃO DE VENDA.** O(A) COMPRADOR(A) está ciente de que a VENDEDORA pode fazer a \
comunicação de venda do veículo ao órgão de trânsito (Código de Trânsito Brasileiro, art. 134).

**5. VISTORIA E ITENS RECEBIDOS.** O(A) COMPRADOR(A) declara que recebeu o veículo \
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
{valor}. Motivo: {motivo_cancelamento}.

**2. DEVOLUÇÃO DO VEÍCULO.** O(A) COMPRADOR(A) devolve o veículo à VENDEDORA em \
{data_devolucao}, com {km_devolucao} km. Estado do veículo e observações: \
{observacoes_devolucao}.

**3. VALORES.** A VENDEDORA devolve ao(à) COMPRADOR(A) {valor_devolvido} \
({valor_devolvido_extenso}), por {forma_devolucao}. Valor retido pela VENDEDORA: \
{valor_retido}. Motivo da retenção: {motivo_retencao}.

**4. VEÍCULO DA TROCA.** {troca_devolvida}

**5. PAGAMENTOS DA VENDA.** {situacao_pagamentos}

**6. PERÍODO DE USO.** O(A) COMPRADOR(A) continua responsável pelas multas, pela pontuação, \
pelos tributos e pelos demais encargos ligados ao uso do veículo entre a entrega \
({data_entrega}) e a devolução ({data_devolucao}), ainda que cobrados depois desta data.

**7. QUITAÇÃO.** Cumprido o que está neste termo, as partes dão uma à outra quitação quanto à \
compra e venda desfeita, nada mais tendo a reclamar uma da outra por ela.

{cidade_loja}, {data_hoje}.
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
        f"que recebeu como parte do pagamento: {itens}."
    )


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
        frases.append(
            f"O valor de {moeda(p.valor)} foi pago por financiamento de {banco}{contrato}. A "
            "situação desse contrato e a baixa do gravame são tratadas com o banco ou a "
            "financeira e não são alteradas por este termo."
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
    dados: dict[str, str | None] = {
        "data_cancelamento": _data(cancelada),
        "motivo_cancelamento": _sem_ponto(venda.motivo_cancelamento),
        "troca_devolvida": _clausula_troca_devolvida(partes),
        "situacao_pagamentos": _situacao_pagamentos(venda, partes),
        "data_devolucao": None,
        "km_devolucao": None,
        "valor_devolvido": None,
        "valor_devolvido_extenso": None,
        "forma_devolucao": None,
        "valor_retido": None,
        "motivo_retencao": None,
        "observacoes_devolucao": None,
    }
    if dev is None:
        return dados
    retido = dev.valor_retido or Decimal("0")
    dados.update(
        data_devolucao=_data(dev.data_devolucao),
        km_devolucao=_km(dev.km_devolucao),
        valor_devolvido=moeda(dev.valor_devolvido) if dev.valor_devolvido is not None else None,
        valor_devolvido_extenso=por_extenso(dev.valor_devolvido)
        if dev.valor_devolvido is not None
        else None,
        forma_devolucao=FORMA_DEVOLUCAO[dev.forma_devolucao] if dev.forma_devolucao else None,
        # Retenção: com valor, o motivo; sem valor (ou zero), "nenhum" e "não se aplica".
        valor_retido=moeda(retido) if retido > 0 else "nenhum",
        motivo_retencao=_sem_ponto(dev.motivo_retencao) if retido > 0 else "não se aplica",
        observacoes_devolucao=_sem_ponto(dev.observacoes),
    )
    if dev.valor_devolvido is not None and dev.valor_devolvido == 0:
        dados["forma_devolucao"] = dados["forma_devolucao"] or "não se aplica"
    return dados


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
        "garantia_cobertura": "motor e câmbio",
        "valor_recibo": moeda(Decimal("4500")),
        "valor_recibo_extenso": por_extenso(Decimal("4500")),
        "referente": "pagamento da compra do veículo Honda CG 160 Fan (venda nº 000)",
        "forma_recibo": f"Entrada (Pix): {moeda(Decimal('4500'))}",
        "data_recibo": _data(venda),
        "data_entrega": _data(venda),
        "hora_entrega": "14h30",
        "km_entrega": "18.500",
    }
    if tipo in SO_DA_CANCELADA:
        dados.update(
            {
                "data_cancelamento": _data(dia),
                "motivo_cancelamento": "desistência do comprador",
                "data_devolucao": _data(dia),
                "km_devolucao": "18.620",
                "valor_devolvido": moeda(Decimal("4500")),
                "valor_devolvido_extenso": por_extenso(Decimal("4500")),
                "forma_devolucao": "Pix",
                "valor_retido": "nenhum",
                "motivo_retencao": "não se aplica",
                "troca_devolvida": "Não houve veículo recebido na troca.",
                "situacao_pagamentos": f"No ato da venda, o(a) COMPRADOR(A) pagou "
                f"{moeda(Decimal('4500'))} à VENDEDORA (Entrada (Pix): "
                f"{moeda(Decimal('4500'))}).",
                "observacoes_devolucao": "veículo devolvido sem avarias",
            }
        )
    return dados
