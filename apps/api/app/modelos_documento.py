"""Biblioteca de modelos de documentos: a loja guarda os textos do advogado, troca de modelo
quando quiser, mantém mais de um e volta a um anterior, sem depender do desenvolvedor.

- Vários modelos por tipo (contrato, recibo, garantia, termo de responsabilidade, termo de
  devolução, notificação extrajudicial). No máximo um padrão por tipo, garantido no banco
  (índice único parcial). Sem padrão, vale o provisório do sistema: embutido no código, sempre
  disponível, não editável e sempre marcado "MODELO PROVISÓRIO".
- Na emissão, quem imprime pode escolher outro modelo ativo do tipo (ou o provisório).
- Arquivar tira da escolha sem apagar. Excluir de vez só o que nunca foi padrão (um rascunho
  ou uma importação errada); o que já foi padrão já saiu em documento e fica, arquivado. O
  histórico de cada mudança está no audit log (pelo ORM).
- Ajuda para encaixar os campos no texto do advogado (`analisar`): campo desconhecido,
  campos importantes que faltam e trechos com cara de lacuna ([NOME], <<COMPRADOR>>, XXX,
  ____ no meio da frase, "fulano"), com o campo sugerido quando dá para adivinhar.

Quem gerencia: `documentos.modelos` (dono e gerente). Quem emite: quem vê a venda.
"""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass, field
from datetime import UTC, datetime

from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app import documentos_venda as docs
from app import linha
from app.models import DocumentoEmitido, ModeloDocumento, OrigemModelo, TipoModelo, Usuario
from app.permissoes import P, pode

TIPOS: tuple[str, ...] = tuple(t.value for t in TipoModelo)
TITULOS: dict[str, str] = {**docs.TITULOS, "notificacao": "Notificação extrajudicial"}
DESCRICOES: dict[str, str] = {
    "contrato": "Contrato de compra e venda, emitido em cada venda.",
    "recibo": "Recibo da venda (o que foi pago no ato) e de cada entrada.",
    "garantia": "Termo de garantia entregue com o contrato.",
    "responsabilidade": "Assinado na entrega: o comprador responde pelo veículo a partir da data "
    "e da hora da entrega.",
    "devolucao": "Só da venda cancelada: devolução do veículo e distrato.",
    "notificacao": "Linha do veículo: transferência não feita no prazo de 30 dias.",
}
# Campos sem os quais o documento perde o sentido: a tela avisa se faltarem (não bloqueia).
IMPORTANTES: dict[str, tuple[str, ...]] = {
    "contrato": ("comprador", "cpf", "veiculo", "placa", "chassi", "valor"),
    "recibo": ("comprador", "valor_recibo", "referente"),
    "garantia": ("comprador", "veiculo", "placa", "garantia_texto"),
    "responsabilidade": ("comprador", "cpf", "veiculo", "placa", "data_entrega", "hora_entrega"),
    "devolucao": ("comprador", "cpf", "veiculo", "placa", "data_devolucao", "valor_devolvido"),
    "notificacao": ("comprador", "cpf", "veiculo", "placa", "prazo"),
}
NOME_PROVISORIO = "Provisório do sistema"
NOME_MIGRADO = "Modelo salvo antes da biblioteca"
MARCA_PROVISORIO = "MODELO PROVISÓRIO"
TEXTO_MAXIMO = 100_000


def variaveis(tipo: str) -> dict[str, str]:
    if tipo == "notificacao":
        return linha.VARIAVEIS_NOTIFICACAO
    return docs.variaveis(tipo)


def provisorio(tipo: str) -> str:
    if tipo == "notificacao":
        return linha.MODELO_NOTIFICACAO_PROVISORIO
    return docs.MODELOS_PADRAO[tipo]


MARCA_RASCUNHO = "(Rascunho do sistema"


def e_provisorio(texto: str) -> bool:
    """Texto com a faixa de provisório ou com o aviso de rascunho logo abaixo dela (o do
    sistema, ou uma cópia dele ainda não revisada: apagar só a faixa não basta)."""
    return MARCA_PROVISORIO in texto or MARCA_RASCUNHO in texto


def _erro(codigo: int, mensagem: str) -> HTTPException:
    return HTTPException(codigo, mensagem)


# ---------- leitura


def padrao(db: Session, tipo: str) -> ModeloDocumento | None:
    return db.scalar(
        select(ModeloDocumento).where(
            ModeloDocumento.tipo == tipo, ModeloDocumento.padrao.is_(True)
        )
    )


def do_tipo(db: Session, tipo: str, *, arquivados: bool = True) -> list[ModeloDocumento]:
    """Padrão primeiro, depois os ativos (mais recentes primeiro), depois os arquivados."""
    consulta = select(ModeloDocumento).where(ModeloDocumento.tipo == tipo)
    if not arquivados:
        consulta = consulta.where(ModeloDocumento.arquivado.is_(False))
    return list(
        db.scalars(
            consulta.order_by(
                ModeloDocumento.padrao.desc(),
                ModeloDocumento.arquivado,
                ModeloDocumento.atualizado_em.desc(),
                ModeloDocumento.id.desc(),
            )
        )
    )


def obter(db: Session, modelo_id: int, *, travar: bool = False) -> ModeloDocumento:
    """O modelo; com `travar`, a linha fica presa até o fim da transação (SELECT … FOR
    UPDATE): duas pessoas mexendo no mesmo modelo ao mesmo tempo esperam uma pela outra."""
    modelo = db.get(ModeloDocumento, modelo_id, with_for_update=travar or None)
    if modelo is None:
        raise _erro(status.HTTP_404_NOT_FOUND, "Modelo não encontrado.")
    return modelo


@dataclass
class Escolhido:
    """O texto que vai para o documento e de onde ele veio."""

    texto: str
    provisorio: bool
    modelo_id: int | None  # None = provisório do sistema
    nome: str
    emitido: bool = False  # o texto da última via emitida (não o do modelo hoje)


@dataclass
class Opcao:
    id: int | None  # None = provisório do sistema
    nome: str
    padrao: bool
    provisorio: bool
    arquivado: bool = False


def escolher(
    db: Session,
    tipo: str,
    modelo_id: int | None = None,
    *,
    usar_provisorio: bool = False,
    aceitar_arquivado: int | None = None,
) -> Escolhido:
    """O modelo da emissão: o escolhido (ativo e do mesmo tipo), ou o provisório se pedido,
    ou o padrão do tipo; sem padrão, o provisório do sistema. `aceitar_arquivado`: o modelo
    arquivado com que o documento já saiu (a 2ª via continua possível)."""
    if usar_provisorio and modelo_id is not None:
        raise _erro(422, "Escolha um modelo ou o provisório, não os dois.")
    if usar_provisorio:
        return Escolhido(provisorio(tipo), True, None, NOME_PROVISORIO)
    if modelo_id is not None:
        modelo = obter(db, modelo_id)
        if modelo.tipo != tipo:
            raise _erro(
                422,
                f"Este modelo é de {TITULOS[modelo.tipo].lower()}, não de {TITULOS[tipo].lower()}.",
            )
        if modelo.arquivado and modelo.id != aceitar_arquivado:
            raise _erro(
                422,
                "Este modelo está arquivado. Restaure em Configurações → Modelos de documentos "
                "para usar de novo.",
            )
        return Escolhido(modelo.texto, e_provisorio(modelo.texto), modelo.id, modelo.nome)
    atual = padrao(db, tipo)
    if atual is not None:
        return Escolhido(atual.texto, e_provisorio(atual.texto), atual.id, atual.nome)
    return Escolhido(provisorio(tipo), True, None, NOME_PROVISORIO)


def opcoes(db: Session, tipo: str, incluir: int | None = None) -> list[Opcao]:
    """Os modelos que dá para escolher na emissão: o padrão, os outros ativos e, por último,
    o provisório do sistema (sempre disponível). `incluir`: o modelo da última via emitida,
    mesmo arquivado."""
    itens = [
        Opcao(m.id, m.nome, m.padrao, e_provisorio(m.texto), m.arquivado)
        for m in do_tipo(db, tipo)
        if not m.arquivado or m.id == incluir
    ]
    itens.append(Opcao(None, NOME_PROVISORIO, not any(o.padrao for o in itens), True))
    return itens


# ---------- documentos emitidos (a 2ª via sai com o mesmo texto)


def emitido(db: Session, venda_id: int, tipo: str) -> DocumentoEmitido | None:
    return db.scalar(
        select(DocumentoEmitido).where(
            DocumentoEmitido.venda_id == venda_id, DocumentoEmitido.tipo == tipo
        )
    )


def escolher_da_venda(
    db: Session,
    usuario: Usuario,
    venda_id: int,
    tipo: str,
    modelo_id: int | None,
    usar_provisorio: bool,
) -> tuple[Escolhido, DocumentoEmitido | None]:
    """O modelo do documento desta venda. Sem escolha, o da última via emitida (o mesmo texto
    daquela vez, mesmo que o modelo tenha mudado ou sido arquivado); sem via emitida, o modelo
    em uso. Escolher outro modelo é só de quem gerencia os modelos (dono e gerente): para os
    outros perfis, o documento sai sempre com o modelo aprovado."""
    escolheu = modelo_id is not None or usar_provisorio
    if escolheu and not pode(usuario, P.documentos_modelos):
        raise _erro(
            status.HTTP_403_FORBIDDEN,
            "Só o dono e o gerente escolhem outro modelo. O documento sai com o modelo em uso.",
        )
    registro = emitido(db, venda_id, tipo)
    if registro is not None:
        mesmo = (not escolheu) or (
            modelo_id == registro.modelo_id
            if modelo_id is not None
            else registro.modelo_id is None and registro.provisorio
        )
        if mesmo:
            texto = registro.texto
            return Escolhido(
                texto, e_provisorio(texto), registro.modelo_id, registro.modelo_nome, True
            ), registro
    aceitar = registro.modelo_id if registro is not None else None
    escolhido = escolher(
        db, tipo, modelo_id, usar_provisorio=usar_provisorio, aceitar_arquivado=aceitar
    )
    return escolhido, registro


def registrar_emissao(
    db: Session, usuario: Usuario, venda_id: int, tipo: str, escolhido: Escolhido
) -> DocumentoEmitido:
    """Imprimiu ou baixou em Word: guarda com que modelo (e texto de modelo) saiu."""
    registro = emitido(db, venda_id, tipo)
    if registro is None:
        registro = DocumentoEmitido(venda_id=venda_id, tipo=TipoModelo(tipo))
        db.add(registro)
    if registro.texto != escolhido.texto or registro.modelo_id != escolhido.modelo_id:
        registro.texto = escolhido.texto
        registro.modelo_id = escolhido.modelo_id
        registro.modelo_nome = escolhido.nome[:120]
        registro.provisorio = escolhido.modelo_id is None
    registro.emitido_em = datetime.now(UTC)
    registro.emitido_por_id = usuario.id
    db.flush()
    return registro


def texto_em_uso(db: Session, tipo: str) -> tuple[str, str]:
    """(nome, texto) do que sai hoje sem escolha: o padrão, ou o provisório do sistema."""
    atual = padrao(db, tipo)
    if atual is not None:
        return atual.nome, atual.texto
    return NOME_PROVISORIO, provisorio(tipo)


def usados_em_documentos(db: Session, ids: list[int]) -> set[int]:
    """Os modelos com que algum documento já saiu (não se excluem: a 2ª via depende deles)."""
    if not ids:
        return set()
    return set(
        db.scalars(
            select(DocumentoEmitido.modelo_id).where(DocumentoEmitido.modelo_id.in_(ids)).distinct()
        )
    )


# ---------- análise do texto (ajuda para encaixar os campos)


@dataclass
class Lacuna:
    linha: int  # 1, 2, 3…
    trecho: str
    campo: str | None  # campo sugerido, quando dá para adivinhar
    coluna: int = 0  # onde o trecho começa na linha (0, 1, 2…)
    antes: str = ""  # as palavras antes do trecho, na mesma linha ("…telefone ")
    depois: str = ""  # as palavras depois (", doravante…")


@dataclass
class Analise:
    desconhecidas: list[str] = field(default_factory=list)
    ausentes: list[str] = field(default_factory=list)
    lacunas: list[Lacuna] = field(default_factory=list)
    negrito_sem_fechar: list[int] = field(default_factory=list)  # linhas com ** sobrando
    usadas: list[str] = field(default_factory=list)


LACUNAS_MAXIMO = 200
_CONTEXTO = 48  # caracteres de cada lado do trecho, para a tela mostrar onde ele está
_JANELA = 120  # até onde olhar antes da lacuna para achar a pista

# Lacunas com marcador. A placa no formato "XXX-0X00" é trocada inteira.
_PLACA = re.compile(r"(?<![A-Za-z0-9])[Xx]{3}-?[0-9Xx][0-9Xx][0-9Xx]{2}(?![A-Za-z0-9])")
_PLACA_COM_DIGITO = re.compile(r"\d|-")
_LACUNAS = (
    _PLACA,
    re.compile(r"\[[^\[\]\n]{1,80}\]"),
    re.compile(r"<<[^<>\n]{1,80}>>"),
    re.compile(r"«[^«»\n]{1,80}»"),
    re.compile(r"(?<![A-Za-z])[Xx]{3,}+(?![A-Za-z])"),
    re.compile(r"\b(?:fulan[oa]|beltran[oa]|sicran[oa])(?: de tal)?\b", re.IGNORECASE),
    # máscara inteira: "XXX.XXX.XXX-XX" (CPF), "XX.XXX.XXX/0001-XX" (CNPJ), "XX/XX/XXXX"
    re.compile(
        r"(?<![A-Za-z0-9])(?=[\d./\-]*[Xx]{2})(?:[Xx]{2,}|\d{1,4})"
        r"(?:[./\-](?:[Xx]{2,}|\d{1,4}))+(?![A-Za-z0-9])"
    ),
)
_RISCO = re.compile(r"(?<!_)_{2,}+")  # cada sequência de "_" (possessivo: sem voltar atrás)
_SUBLINHADO = re.compile(r"_{3,}+")
# "___ de __________ de 20___": a data do documento por extenso
_DATA_EXTENSO = re.compile(r"(?<!_)_{2,}+ de _{2,}+ de (?:20|19)?_{2,}+")
# Entre dois riscos da mesma lacuna: "___.___.___-__" (CPF), "___/___/____" (data), "____/____"
_EMENDA = re.compile(r"\s?[./\-]\s?")
_EMENDA_DDD = re.compile(r"\)\s?")  # "(___) _______": DDD e número são um telefone só
_QUANTIDADE_DEPOIS = re.compile(
    r"\s*\)?\s*(?:\(\s*_*\s*\)\s*)?(?:dias?|meses|m[eê]s|anos?|vezes|parcelas?)\b", re.IGNORECASE
)
_HORAS_DEPOIS = re.compile(r"\s*(?:horas|hora|hs|h)\b", re.IGNORECASE)
_FIM_DE_TRECHO = re.compile(r"[,;]|\.\s")  # a pista não atravessa vírgula nem fim de frase
_TESTEMUNHA = re.compile(r"testemunha", re.IGNORECASE)
# Palavras que não são pista ("inscrito no CNPJ sob o nº ____": a pista é "CNPJ").
_VAZIAS = frozenset(
    "o a os as de do da dos das sob no na nos nas em e ao à nº n.º n° no. numero número "
    "num. :".split()
)

# Pista (expressão, sem acento e em minúsculas) → campo. A ordem importa: o mais específico
# primeiro. Campo None: a pista diz que NÃO é campo do sistema (estado civil, RG, ano de
# fabricação, testemunha…), e a busca para ali, sem chutar.
_PISTAS: tuple[tuple[str, str | None], ...] = (
    (
        r"estado civil|profiss|nacionalidade|naturalidade|identidade|\brg\b|orgao emissor"
        r"|nasciment|filiacao|conjuge|inscricao estadual|fabricacao|\bano\b|testemunha",
        None,
    ),
    (r"extenso", "valor_extenso"),
    (r"(?<![a-z])cpf", "cpf"),
    (r"(?<![a-z])cnpj", "cnpj"),
    (r"(?<![a-z])renavam", "renavam"),
    (r"(?<![a-z])chassi", "chassi"),
    (r"(?<![a-z])placa", "placa"),
    (r"(?<![a-z])hora", "hora_entrega"),
    (r"(?<![a-z])quilometr|\bkm\b", "km"),
    (r"(?<![a-z])(?:telefone|whatsapp|celular|fone)", "telefone_comprador"),
    (r"(?<![a-z])e-?mail", "email_comprador"),
    (r"endereco da (?:loja|vendedora|empresa)|(?<![a-z])sede\b", "endereco_loja"),
    (r"(?<![a-z])(?:cidade|comarca|foro)", "cidade_loja"),
    (r"razao social|(?<![a-z])(?:vendedora|loja|notificante)", "loja"),
    (r"(?<![a-z])(?:endereco|residente|domicil)", "endereco_comprador"),
    (
        r"(?<![a-z])(?:comprador|adquirente|cliente|contratante|notificad|nome|fulan)",
        "comprador",
    ),
    (
        r"forma de pagamento|forma do pagamento|condicoes de pagamento|forma de pgto",
        "forma_pagamento",
    ),
    (r"(?<![a-z])(?:valor|preco|quantia)|r\$", "valor"),
    (r"(?<![a-z])(?:marca|modelo|veiculo|moto|carro)", "veiculo"),
    (r"\bcor\b", "cor"),
    (r"transferencia|transferir", "prazo_transferencia"),
    (r"\bprazo\b", "_prazo"),
    (r"\bdata\b|\bdia\b", "_data"),
)
_PISTAS_RE = tuple((re.compile(p), campo) for p, campo in _PISTAS)
# A data "padrão" de cada documento ([DATA] no texto do advogado).
_DATA_DO_TIPO = {
    "contrato": "data_venda",
    "recibo": "data_recibo",
    "garantia": "data_venda",
    "responsabilidade": "data_entrega",
    "devolucao": "data_devolucao",
    "notificacao": "data_hoje",
}
# Equivalentes por tipo quando o campo sugerido não existe nele.
_EQUIVALENTES = {
    ("recibo", "valor"): "valor_recibo",
    ("recibo", "valor_extenso"): "valor_recibo_extenso",
    ("recibo", "forma_pagamento"): "forma_recibo",
    ("devolucao", "forma_pagamento"): "forma_devolucao",
    ("devolucao", "valor"): "valor_devolvido",
    ("devolucao", "valor_extenso"): "valor_devolvido_extenso",
    ("devolucao", "km"): "km_devolucao",
    ("responsabilidade", "km"): "km_entrega",
    ("notificacao", "prazo_transferencia"): "prazo",
    ("notificacao", "_prazo"): "prazo",
}
# Campos de data: "____ dias" depois da lacuna é um número de dias, não uma data.
_DATAS = {
    "data_venda",
    "data_recibo",
    "data_entrega",
    "data_devolucao",
    "data_hoje",
    "data_cancelamento",
    "prazo_transferencia",
    "prazo",
    "garantia_ate",
}
_DINHEIRO = {"valor", "valor_recibo", "valor_devolvido", "valor_retido", "preco_anunciado"}
_R_ANTES = re.compile(r"R\$\s*$")
_PARAR = object()  # pista de "não é campo do sistema": não procura mais longe


def _sem_acento(texto: str) -> str:
    return "".join(
        c for c in unicodedata.normalize("NFD", texto.lower()) if unicodedata.category(c) != "Mn"
    )


def _pista(tipo: str, trecho: str) -> str | object | None:
    """O campo pela pista no texto; `_PARAR` se a pista diz que não é campo do sistema."""
    texto = _sem_acento(trecho)
    conhecidas = variaveis(tipo)
    for padrao, campo in _PISTAS_RE:
        if not padrao.search(texto):
            continue
        if campo is None:
            return _PARAR
        if campo == "_data":
            campo = _DATA_DO_TIPO[tipo]
        campo = _EQUIVALENTES.get((tipo, campo), campo)
        if campo in conhecidas:
            return campo
    return None


def sugerir_campo(tipo: str, trecho: str) -> str | None:
    """O campo que provavelmente vai no lugar desta lacuna (None: não dá para adivinhar)."""
    campo = _pista(tipo, trecho)
    return campo if isinstance(campo, str) else None


def _pelo_contexto(tipo: str, linha_texto: str, inicio: int, desde: int) -> str | None:
    """Pelas palavras logo antes da lacuna ("valor R$ ____" → valor), a mais perto primeiro:
    em "CPF <<CPF>>, placa XXXXXXX" o XXXXXXX é a placa. A pista tem de estar colada: não
    atravessa outra lacuna (`desde`), vírgula nem fim de frase ("brasileiro(a), [ESTADO
    CIVIL]" fica sem sugestão)."""
    janela = linha_texto[max(desde, inicio - _JANELA) : inicio]
    cortes = list(_FIM_DE_TRECHO.finditer(janela))
    if cortes:
        janela = janela[cortes[-1].end() :]
    palavras = [p for p in janela.split() if p.lower() not in _VAZIAS][-3:]
    for quantas in range(1, len(palavras) + 1):
        campo = _pista(tipo, " ".join(palavras[-quantas:]))
        if campo is _PARAR:
            return None
        if isinstance(campo, str):
            return campo
    return None


def _pela_frente(tipo: str, linha_texto: str, fim: int) -> str | None:
    """A palavra logo depois da lacuna ("com ____ km rodados" → km)."""
    depois = linha_texto[fim : fim + _JANELA].split()
    return sugerir_campo(tipo, depois[0]) if depois else None


def _data_em_branco(tipo: str, linha_texto: str, inicio: int) -> str | None:
    """ "___/___/____": a data do documento; a da entrega ou da devolução, se a frase diz."""
    antes = _sem_acento(" ".join(linha_texto[max(0, inicio - _JANELA) : inicio].split()[-4:]))
    conhecidas = variaveis(tipo)
    for pista, campo in (("entrega", "data_entrega"), ("devolu", "data_devolucao")):
        if pista in antes and campo in conhecidas:
            return campo
    return _DATA_DO_TIPO[tipo]


def _riscos(linha_texto: str, ocupado: list[tuple[int, int]]) -> list[tuple[int, int, str]]:
    """As lacunas de "____" da linha, já juntando as partes de uma mesma lacuna: "(___) ____"
    (telefone), "___.___.___-__" (CPF), "___/___/____" (data), "____/____". Espécie: "data",
    "riscos" (várias partes) ou "risco". Tudo em uma passada (linha longa não trava)."""
    runs: list[tuple[int, int]] = []
    i = 0  # `ocupado` vem em ordem: um ponteiro só, sem voltar
    for m in _RISCO.finditer(linha_texto):
        while i < len(ocupado) and ocupado[i][1] <= m.start():
            i += 1
        if i < len(ocupado) and ocupado[i][0] <= m.start():
            continue
        runs.append((m.start(), m.end()))
    grupos: list[list[tuple[int, int]]] = []
    for a, b in runs:
        if grupos:
            ultimo = grupos[-1][-1]
            meio = linha_texto[ultimo[1] : a]
            primeiro = grupos[-1][0][0]
            ddd = (
                len(grupos[-1]) == 1
                and _EMENDA_DDD.fullmatch(meio) is not None
                and primeiro > 0
                and linha_texto[primeiro - 1] == "("
            )
            if _EMENDA.fullmatch(meio) or ddd:
                grupos[-1].append((a, b))
                continue
        grupos.append([(a, b)])
    saida: list[tuple[int, int, str]] = []
    for g in grupos:
        inicio, fim = g[0][0], g[-1][1]
        if sum(b - a for a, b in g) < 3:  # "__" sozinho não é lacuna
            continue
        separadores = [linha_texto[g[i][1] : g[i + 1][0]].strip() for i in range(len(g) - 1)]
        if separadores and separadores[0] == ")":
            inicio -= 1  # "(___) ____": o parêntese do DDD vai junto
        if len(g) == 3 and all(x == "/" for x in separadores):
            saida.append((inicio, fim, "data"))
        else:
            saida.append((inicio, fim, "riscos" if len(g) > 1 else "risco"))
    return saida


def _ajustar(
    tipo: str, linha_texto: str, inicio: int, fim: int, campo: str | None, anterior: str | None
) -> tuple[int, int, str | None]:
    """Acabamento da sugestão: "R$ ____" troca o "R$" junto (o campo já sai com "R$ 1.000,00"),
    "(____)" logo depois de um valor é o valor por extenso e "____ horas" troca o "horas"
    junto (a hora já sai "14h30")."""
    antes = linha_texto[max(0, inicio - 8) : inicio]
    if antes.rstrip().endswith("(") and (
        campo in _DINHEIRO or (not campo and anterior in _DINHEIRO)
    ):
        base = campo or anterior
        extenso = f"{base}_extenso"
        return inicio, fim, extenso if extenso in variaveis(tipo) else campo
    if campo in _DINHEIRO:
        r = _R_ANTES.search(antes)
        if r:
            return inicio - len(antes) + r.start(), fim, campo
    if campo == "hora_entrega":
        h = _HORAS_DEPOIS.match(linha_texto, fim)
        if h:
            return inicio, h.end(), campo
    return inicio, fim, campo


def _recorte(texto: str, de_tras: bool) -> str:
    """Até _CONTEXTO caracteres, cortado em palavra inteira, com "…" onde cortou (sem as
    marcas de negrito: é só para a pessoa achar o trecho)."""
    texto = texto.replace("**", "")
    if len(texto) <= _CONTEXTO:
        return texto
    if de_tras:
        pedaco = texto[-_CONTEXTO:]
        espaco = pedaco.find(" ")
        return "…" + (pedaco[espaco + 1 :] if 0 <= espaco < 20 else pedaco)
    pedaco = texto[:_CONTEXTO]
    espaco = pedaco.rfind(" ")
    return (pedaco[:espaco] if espaco > _CONTEXTO - 20 else pedaco) + "…"


def _campo_da_lacuna(
    tipo: str, linha_texto: str, inicio: int, fim: int, especie: str, desde: int
) -> str | None:
    if especie == "data":
        return _data_em_branco(tipo, linha_texto, inicio)
    if especie == "placa":
        return "placa" if "placa" in variaveis(tipo) else None
    if especie == "marcador":
        pista = _pista(tipo, linha_texto[inicio:fim])
        if pista is _PARAR:
            return None
        return pista if isinstance(pista, str) else _pelo_contexto(tipo, linha_texto, inicio, desde)
    # ____: "às ____ horas" e "____ dias" valem mais que a palavra de antes
    if _HORAS_DEPOIS.match(linha_texto, fim) and "hora_entrega" in variaveis(tipo):
        return "hora_entrega"
    if _QUANTIDADE_DEPOIS.match(linha_texto, fim):
        return None  # "prazo de ____ (_____) dias": é um número, não uma data
    return _pelo_contexto(tipo, linha_texto, inicio, desde) or _pela_frente(tipo, linha_texto, fim)


def _lacunas(tipo: str, texto: str) -> list[Lacuna]:
    achadas: list[Lacuna] = []
    testemunha = False  # bloco das testemunhas: o nome e o CPF ali NÃO são do comprador
    for numero, linha_texto in enumerate(texto.split("\n"), start=1):
        if len(achadas) >= LACUNAS_MAXIMO:
            break
        if not linha_texto.strip():
            testemunha = False
            continue
        if _TESTEMUNHA.search(linha_texto):
            testemunha = True
        # (início, fim, espécie): "marcador" ([NOME], <<CPF>>, XXX, fulano), "placa",
        # "data", "riscos" (____/____) ou "risco" (____)
        candidatos: list[tuple[int, int, str]] = []
        for padrao_lacuna in _LACUNAS:
            for m in padrao_lacuna.finditer(linha_texto):
                placa = padrao_lacuna is _PLACA and _PLACA_COM_DIGITO.search(m.group(0))
                candidatos.append((m.start(), m.end(), "placa" if placa else "marcador"))
        # ____ só conta no meio da frase (linha só de traço é a linha da assinatura)
        letras = sum(c.isalpha() for c in _SUBLINHADO.sub("", linha_texto))
        if "__" in linha_texto and letras >= 3:
            extenso = [(m.start(), m.end()) for m in _DATA_EXTENSO.finditer(linha_texto)]
            candidatos.extend((a, b, "data") for a, b in extenso)
            candidatos.extend(_riscos(linha_texto, extenso))
        # sem sobreposição: o que começa antes (e o mais longo) fica
        aceitos: list[tuple[int, int, str]] = []
        for inicio, fim, especie in sorted(candidatos, key=lambda c: (c[0], c[0] - c[1])):
            if aceitos and inicio < aceitos[-1][1]:
                continue
            aceitos.append((inicio, fim, especie))
        anterior: str | None = None
        desde = 0
        for inicio, fim, especie in aceitos:
            if len(achadas) >= LACUNAS_MAXIMO:
                break
            campo = (
                None
                if testemunha
                else _campo_da_lacuna(tipo, linha_texto, inicio, fim, especie, desde)
            )
            if campo in _DATAS and _QUANTIDADE_DEPOIS.match(linha_texto, fim):
                campo = None
            inicio, fim, campo = _ajustar(tipo, linha_texto, inicio, fim, campo, anterior)
            # o mesmo campo em duas lacunas seguidas ("____ ____") é chute: fica só na primeira
            if (
                campo
                and campo == anterior
                and not any(c.isalpha() for c in linha_texto[desde:inicio])
            ):
                campo = None
            achadas.append(
                Lacuna(
                    numero,
                    linha_texto[inicio:fim],
                    campo,
                    coluna=inicio,
                    antes=_recorte(linha_texto[max(0, inicio - 4 * _CONTEXTO) : inicio], True),
                    depois=_recorte(linha_texto[fim : fim + 4 * _CONTEXTO], False),
                )
            )
            anterior = campo
            desde = fim
    return achadas


def analisar(tipo: str, texto: str) -> Analise:
    conhecidas = variaveis(tipo)
    usadas = sorted(set(linha._VARIAVEL.findall(texto)))
    sem_fechar = [
        numero
        for numero, linha_texto in enumerate(texto.split("\n"), start=1)
        if linha_texto.count("**") % 2
    ]
    return Analise(
        desconhecidas=[v for v in usadas if v not in conhecidas],
        ausentes=[v for v in IMPORTANTES[tipo] if v not in usadas],
        lacunas=_lacunas(tipo, texto),
        negrito_sem_fechar=sem_fechar,
        usadas=[v for v in usadas if v in conhecidas],
    )


def converter_chaves_desconhecidas(tipo: str, texto: str) -> tuple[str, list[str]]:
    """Na importação: {ALGO} que não é campo do sistema vira [ALGO] (lacuna), para o modelo
    poder ser salvo e a pessoa escolher o campo certo."""
    conhecidas = variaveis(tipo)
    trocadas: list[str] = []

    def trocar(m: re.Match[str]) -> str:
        if m.group(1) in conhecidas:
            return m.group(0)
        trocadas.append(m.group(1))
        return f"[{m.group(1)}]"

    return linha._VARIAVEL.sub(trocar, texto), sorted(set(trocadas))


def _texto_valido(tipo: str, texto: str) -> str:
    texto = texto.replace("\r\n", "\n").replace("\r", "\n").strip("\n")
    if not texto.strip():
        raise _erro(422, "O modelo está vazio.")
    if len(texto) > TEXTO_MAXIMO:
        raise _erro(422, f"O modelo passa de {TEXTO_MAXIMO:,} caracteres.".replace(",", "."))
    desconhecidas = linha.variaveis_desconhecidas(texto, variaveis(tipo))
    if desconhecidas:
        so_devolucao = [v for v in desconhecidas if v in docs.VARIAVEIS_DEVOLUCAO]
        mensagem = (
            "Variável desconhecida no modelo: "
            + ", ".join(f"{{{v}}}" for v in desconhecidas)
            + ". Use um dos campos da lista"
        )
        if so_devolucao:
            mensagem += (
                " (" + ", ".join(f"{{{v}}}" for v in so_devolucao) + " só existe no termo de "
                "devolução)"
            )
        raise _erro(422, mensagem + ".")
    return texto


# ---------- ações


def criar(
    db: Session,
    usuario: Usuario,
    *,
    tipo: str,
    nome: str,
    texto: str,
    origem: OrigemModelo = OrigemModelo.escrito,
    arquivo_nome: str | None = None,
    baseado_em_id: int | None = None,
    tornar_padrao: bool = False,
) -> ModeloDocumento:
    modelo = ModeloDocumento(
        tipo=TipoModelo(tipo),
        nome=nome.strip(),
        texto=_texto_valido(tipo, texto),
        origem=origem,
        arquivo_nome=arquivo_nome,
        baseado_em_id=baseado_em_id,
        criado_por_id=usuario.id,
    )
    db.add(modelo)
    db.flush()
    if tornar_padrao:
        definir_padrao(db, modelo)
    return modelo


def editar(
    db: Session, modelo: ModeloDocumento, *, nome: str | None, texto: str | None
) -> ModeloDocumento:
    if modelo.arquivado:
        raise _erro(status.HTTP_409_CONFLICT, "Modelo arquivado: restaure antes de editar.")
    antes = (modelo.nome, modelo.texto)
    if nome is not None:
        modelo.nome = nome.strip()
    if texto is not None:
        modelo.texto = _texto_valido(modelo.tipo, texto)
    if (modelo.nome, modelo.texto) != antes:
        modelo.texto_alterado_em = datetime.now(UTC)
    db.flush()
    return modelo


def duplicar(
    db: Session, usuario: Usuario, modelo: ModeloDocumento, nome: str | None
) -> ModeloDocumento:
    """Nova versão a partir de uma existente (inclusive arquivada): começa fora do padrão."""
    return criar(
        db,
        usuario,
        tipo=modelo.tipo,
        nome=(nome or f"{modelo.nome} (cópia)")[:120],
        texto=modelo.texto,
        origem=modelo.origem,
        arquivo_nome=modelo.arquivo_nome,
        baseado_em_id=modelo.id,
    )


def definir_padrao(db: Session, modelo: ModeloDocumento) -> ModeloDocumento:
    if modelo.arquivado:
        raise _erro(status.HTTP_409_CONFLICT, "Modelo arquivado: restaure antes de usar.")
    atual = padrao(db, modelo.tipo)
    if atual is modelo:
        return modelo
    if atual is not None:
        atual.padrao = False
        db.flush()  # o índice único parcial não deixa dois padrões nem por um instante
    modelo.padrao = True
    modelo.foi_padrao_em = modelo.foi_padrao_em or datetime.now(UTC)
    try:
        with db.begin_nested():
            db.flush()
    except IntegrityError as exc:
        raise _erro(
            status.HTTP_409_CONFLICT,
            "Outra pessoa mudou o padrão deste documento agora. Atualize a tela e tente de novo.",
        ) from exc
    return modelo


def voltar_ao_provisorio(db: Session, tipo: str) -> None:
    """Nenhum padrão: os documentos voltam a sair com o provisório do sistema."""
    atual = padrao(db, tipo)
    if atual is not None:
        atual.padrao = False
        db.flush()


def arquivar(db: Session, modelo: ModeloDocumento) -> ModeloDocumento:
    if modelo.padrao:
        raise _erro(
            status.HTTP_409_CONFLICT,
            "Este é o modelo padrão. Escolha outro padrão (ou volte ao provisório) antes de "
            "arquivar.",
        )
    modelo.arquivado = True
    db.flush()
    return modelo


def restaurar(db: Session, modelo: ModeloDocumento) -> ModeloDocumento:
    modelo.arquivado = False
    db.flush()
    return modelo


def pode_excluir(modelo: ModeloDocumento, usado: bool = False) -> bool:
    """Só o que nunca foi padrão nem saiu em documento (rascunho, importação errada)."""
    return modelo.foi_padrao_em is None and not modelo.padrao and not usado


def excluir(db: Session, modelo: ModeloDocumento) -> None:
    """Chame com o modelo travado (`obter(..., travar=True)`): quem define o padrão ao mesmo
    tempo espera, e a regra "só exclui o que nunca foi padrão" vale também na corrida."""
    if not pode_excluir(modelo, bool(usados_em_documentos(db, [modelo.id]))):
        raise _erro(
            status.HTTP_409_CONFLICT,
            "Este modelo já foi usado (foi padrão ou saiu em documento): arquive em vez de "
            "excluir.",
        )
    db.delete(modelo)
    db.flush()
