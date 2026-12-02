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
from app.models import ModeloDocumento, OrigemModelo, TipoModelo, Usuario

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


def e_provisorio(texto: str) -> bool:
    """Texto com a faixa de provisório (o do sistema, ou uma cópia dele ainda não revisada)."""
    return MARCA_PROVISORIO in texto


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


def obter(db: Session, modelo_id: int) -> ModeloDocumento:
    modelo = db.get(ModeloDocumento, modelo_id)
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


@dataclass
class Opcao:
    id: int | None  # None = provisório do sistema
    nome: str
    padrao: bool
    provisorio: bool


def escolher(
    db: Session, tipo: str, modelo_id: int | None = None, *, usar_provisorio: bool = False
) -> Escolhido:
    """O modelo da emissão: o escolhido (ativo e do mesmo tipo), ou o provisório se pedido,
    ou o padrão do tipo; sem padrão, o provisório do sistema."""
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
        if modelo.arquivado:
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


def opcoes(db: Session, tipo: str) -> list[Opcao]:
    """Os modelos que dá para escolher na emissão: o padrão, os outros ativos e, por último,
    o provisório do sistema (sempre disponível)."""
    itens = [
        Opcao(m.id, m.nome, m.padrao, e_provisorio(m.texto))
        for m in do_tipo(db, tipo, arquivados=False)
    ]
    itens.append(Opcao(None, NOME_PROVISORIO, not any(o.padrao for o in itens), True))
    return itens


# ---------- análise do texto (ajuda para encaixar os campos)


@dataclass
class Lacuna:
    linha: int  # 1, 2, 3…
    trecho: str
    campo: str | None  # campo sugerido, quando dá para adivinhar


@dataclass
class Analise:
    desconhecidas: list[str] = field(default_factory=list)
    ausentes: list[str] = field(default_factory=list)
    lacunas: list[Lacuna] = field(default_factory=list)
    negrito_sem_fechar: list[int] = field(default_factory=list)  # linhas com ** sobrando
    usadas: list[str] = field(default_factory=list)


_LACUNAS = (
    re.compile(r"\[[^\[\]\n]{1,80}\]"),
    re.compile(r"<<[^<>\n]{1,80}>>"),
    re.compile(r"«[^«»\n]{1,80}»"),
    re.compile(r"(?<![A-Za-z])[Xx]{3,}(?![A-Za-z])"),
    re.compile(r"\b(?:fulan[oa]|beltran[oa]|sicran[oa])(?: de tal)?\b", re.IGNORECASE),
)
_SUBLINHADO = re.compile(r"_{3,}")

# Palavra dentro da lacuna → campo. A ordem importa: o mais específico primeiro.
_PISTAS: tuple[tuple[tuple[str, ...], str], ...] = (
    (("extenso",), "valor_extenso"),
    (("cpf",), "cpf"),
    (("cnpj",), "cnpj"),
    (("renavam",), "renavam"),
    (("chassi",), "chassi"),
    (("placa",), "placa"),
    (("hora",), "hora_entrega"),
    (("quilometr", "km"), "km"),
    (("telefone", "whatsapp", "celular", "fone"), "telefone_comprador"),
    (("e-mail", "email"), "email_comprador"),
    (("cidade", "comarca", "foro"), "cidade_loja"),
    (("razao social", "vendedora", "loja", "notificante"), "loja"),
    (("endereco", "residente", "domicil"), "endereco_comprador"),
    (
        ("comprador", "adquirente", "cliente", "contratante", "notificad", "nome", "fulan"),
        "comprador",
    ),
    (("valor", "preco", "quantia", "r$"), "valor"),
    (("marca", "modelo", "veiculo", "moto", "carro"), "veiculo"),
    (("cor",), "cor"),
    (("prazo",), "prazo_transferencia"),
    (("data", "dia"), "_data"),
)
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
    ("devolucao", "valor"): "valor_devolvido",
    ("devolucao", "valor_extenso"): "valor_devolvido_extenso",
    ("devolucao", "km"): "km_devolucao",
    ("responsabilidade", "km"): "km_entrega",
    ("notificacao", "prazo_transferencia"): "prazo",
}


def _sem_acento(texto: str) -> str:
    return "".join(
        c for c in unicodedata.normalize("NFD", texto.lower()) if unicodedata.category(c) != "Mn"
    )


def sugerir_campo(tipo: str, trecho: str) -> str | None:
    """O campo que provavelmente vai no lugar desta lacuna (None: não dá para adivinhar)."""
    texto = _sem_acento(trecho)
    conhecidas = variaveis(tipo)
    for pistas, campo in _PISTAS:
        if not any(re.search(rf"(?<![a-z]){re.escape(p)}", texto) for p in pistas):
            continue
        if campo == "_data":
            campo = _DATA_DO_TIPO[tipo]
        campo = _EQUIVALENTES.get((tipo, campo), campo)
        if campo in conhecidas:
            return campo
    return None


def _contexto(linha_texto: str, inicio: int) -> str:
    """As três palavras antes da lacuna ("valor R$ ____" → "valor R$")."""
    return " ".join(linha_texto[:inicio].split()[-3:])


def _sugestao(tipo: str, trecho: str, linha_texto: str, inicio: int) -> str | None:
    return sugerir_campo(tipo, trecho) or sugerir_campo(tipo, _contexto(linha_texto, inicio))


def _lacunas(tipo: str, texto: str) -> list[Lacuna]:
    achadas: list[Lacuna] = []
    for numero, linha_texto in enumerate(texto.split("\n"), start=1):
        if not linha_texto.strip():
            continue
        for padrao_lacuna in _LACUNAS:
            for m in padrao_lacuna.finditer(linha_texto):
                campo = _sugestao(tipo, m.group(0), linha_texto, m.start())
                achadas.append(Lacuna(numero, m.group(0), campo))
        # ____ só conta no meio da frase (linha só de traço é a linha da assinatura)
        sem_traco = _SUBLINHADO.sub("", linha_texto)
        if _SUBLINHADO.search(linha_texto) and sum(c.isalpha() for c in sem_traco) >= 3:
            for m in _SUBLINHADO.finditer(linha_texto):
                campo = sugerir_campo(tipo, _contexto(linha_texto, m.start()))
                achadas.append(Lacuna(numero, m.group(0), campo))
        if len(achadas) >= 200:
            break
    return achadas[:200]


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
    if nome is not None:
        modelo.nome = nome.strip()
    if texto is not None:
        modelo.texto = _texto_valido(modelo.tipo, texto)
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


def pode_excluir(modelo: ModeloDocumento) -> bool:
    return modelo.foi_padrao_em is None and not modelo.padrao


def excluir(db: Session, modelo: ModeloDocumento) -> None:
    if not pode_excluir(modelo):
        raise _erro(
            status.HTTP_409_CONFLICT,
            "Este modelo já foi padrão (já saiu em documento): arquive em vez de excluir.",
        )
    db.delete(modelo)
    db.flush()
