"""Tabela FIPE pela API gratuita da Parallelum (https://deividfortuna.github.io/fipe/).

    GET {FIPE_URL}/{motos|carros}/marcas
    GET .../marcas/{marca}/modelos                 → {"modelos": [...], "anos": [...]}
    GET .../marcas/{marca}/modelos/{modelo}/anos
    GET .../marcas/{marca}/modelos/{modelo}/anos/{ano}   → valor, código FIPE e mês de referência

A API gratuita tem limite por IP (500 consultas por dia na v1, com cabeçalhos X-RateLimit-*), e
a tabela só muda uma vez por mês. Por isso cada resposta fica no banco (`fipe_cache`) com o mês
em que foi buscada: no mesmo mês, sai do cache sem chamar a API. Quando a API falha ou o limite
estoura, vale o que houver no cache (marcado como "de outro mês"); sem cache, a consulta avisa
que a FIPE está fora do ar — e nada no sistema depende dela para seguir (cadastro e venda
continuam sem o valor FIPE).

Testes nunca chamam a API: injetam um `httpx.MockTransport` com `usar_transporte()`.
"""

from __future__ import annotations

import re
import time
import unicodedata
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation
from typing import Any

import httpx
from sqlalchemy import func
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.orm import Session

from app.config import obter_config
from app.models import FipeCache, TipoVeiculo
from app.tempo import hoje

CAMINHO = {TipoVeiculo.moto: "motos", TipoVeiculo.carro: "carros"}
_CODIGO = re.compile(r"^\d{1,7}$")
_ANO = re.compile(r"^\d{4,5}-\d{1,2}$")
ZERO_KM = "32000"  # a FIPE chama de "32000" o ano do veículo zero km
_BLOQUEIO_MAXIMO = 60 * 60  # depois de estourar o limite, espera no máximo 1 h para tentar

_transporte: httpx.BaseTransport | None = None
_bloqueado_ate = 0.0  # time.monotonic(): limite estourado, não chama a API até lá


class FipeIndisponivel(Exception):
    """A API não respondeu (ou recusou por limite) e não há nada no cache."""


class FipeNaoEncontrado(Exception):
    """A FIPE não tem esta marca/modelo/ano."""


def usar_transporte(transporte: httpx.BaseTransport | None) -> None:
    """Testes: as chamadas passam a ir para este transporte (None volta à rede) e o bloqueio
    por limite é esquecido."""
    global _transporte, _bloqueado_ate
    _transporte = transporte
    _bloqueado_ate = 0.0


@dataclass
class Resposta:
    dados: Any
    mes: str  # AAAA-MM em que a resposta foi buscada
    desatualizado: bool  # veio do cache de outro mês (a API falhou ou o limite estourou)


def _mes_atual() -> str:
    return hoje().strftime("%Y-%m")


def _buscar(caminho: str) -> Any:
    global _bloqueado_ate
    if time.monotonic() < _bloqueado_ate:
        raise FipeIndisponivel("Limite diário da consulta FIPE atingido. Tente mais tarde.")
    cfg = obter_config()
    try:
        with httpx.Client(
            base_url=cfg.fipe_url.rstrip("/"),
            timeout=httpx.Timeout(cfg.fipe_timeout_segundos, connect=5.0),
            transport=_transporte,
            headers={"accept": "application/json", "user-agent": "rcmotos-sistema"},
        ) as http:
            resposta = http.get(f"/{caminho}")
    except httpx.HTTPError as exc:
        raise FipeIndisponivel(
            "A consulta FIPE não respondeu. Tente de novo em instantes."
        ) from exc
    if resposta.status_code == 429:
        try:
            espera = int(resposta.headers.get("x-ratelimit-reset") or 600)
        except ValueError:
            espera = 600
        _bloqueado_ate = time.monotonic() + min(max(espera, 60), _BLOQUEIO_MAXIMO)
        raise FipeIndisponivel("Limite diário da consulta FIPE atingido. Tente mais tarde.")
    texto = resposta.text[:500]
    if resposta.status_code == 404 or "failed to locate" in texto:
        raise FipeNaoEncontrado("Não encontrado na tabela FIPE.")
    if resposta.status_code >= 400:
        raise FipeIndisponivel("A consulta FIPE está fora do ar. Tente de novo mais tarde.")
    try:
        return resposta.json()
    except ValueError as exc:
        raise FipeIndisponivel("A consulta FIPE respondeu algo inesperado.") from exc


def consultar(db: Session, caminho: str) -> Resposta:
    """Uma resposta da API, pelo cache do mês quando houver."""
    mes = _mes_atual()
    guardado = db.get(FipeCache, caminho)
    if guardado is not None and guardado.mes == mes:
        return Resposta(guardado.dados, guardado.mes, False)
    try:
        dados = _buscar(caminho)
    except FipeIndisponivel:
        if guardado is not None:
            return Resposta(guardado.dados, guardado.mes, True)
        raise
    # Cache técnico, não dado de negócio: grava direto (INSERT ... ON CONFLICT), sem audit log,
    # numa conexão à parte (não confirma nada que a requisição tenha em andamento).
    tabela = FipeCache.__table__
    with db.get_bind().begin() as conexao:
        conexao.execute(
            pg_insert(tabela)
            .values(chave=caminho, mes=mes, dados=dados)
            .on_conflict_do_update(
                index_elements=[tabela.c.chave],
                set_={"mes": mes, "dados": dados, "atualizado_em": func.now()},
            )
        )
    if guardado is not None:
        db.expire(guardado)
    return Resposta(dados, mes, False)


# ---------- consultas


def _conferir(*codigos: str) -> None:
    for codigo in codigos:
        if not _CODIGO.match(codigo):
            raise FipeNaoEncontrado("Código FIPE inválido.")


def _itens(lista: Any) -> list[dict[str, str]]:
    if not isinstance(lista, list):
        return []
    itens = []
    for item in lista:
        if isinstance(item, dict) and "codigo" in item and "nome" in item:
            itens.append({"codigo": str(item["codigo"]), "nome": str(item["nome"]).strip()})
    return itens


def marcas(db: Session, tipo: TipoVeiculo) -> tuple[list[dict[str, str]], Resposta]:
    r = consultar(db, f"{CAMINHO[tipo]}/marcas")
    return _itens(r.dados), r


def modelos(db: Session, tipo: TipoVeiculo, marca: str) -> tuple[list[dict[str, str]], Resposta]:
    _conferir(marca)
    r = consultar(db, f"{CAMINHO[tipo]}/marcas/{marca}/modelos")
    return _itens(r.dados.get("modelos") if isinstance(r.dados, dict) else None), r


def rotulo_ano(nome: str) -> str:
    """ "32000 Gasolina" → "Zero km Gasolina"."""
    return nome.replace(ZERO_KM, "Zero km", 1) if nome.startswith(ZERO_KM) else nome


def anos(
    db: Session, tipo: TipoVeiculo, marca: str, modelo: str
) -> tuple[list[dict[str, str]], Resposta]:
    _conferir(marca, modelo)
    r = consultar(db, f"{CAMINHO[tipo]}/marcas/{marca}/modelos/{modelo}/anos")
    return [{**i, "nome": rotulo_ano(i["nome"])} for i in _itens(r.dados)], r


def ler_valor(texto: Any) -> Decimal | None:
    """ "R$ 14.729,00" → Decimal("14729.00")."""
    if not isinstance(texto, str):
        return None
    limpo = re.sub(r"[^\d,]", "", texto).replace(",", ".")
    try:
        return Decimal(limpo).quantize(Decimal("0.01")) if limpo else None
    except InvalidOperation:
        return None


def montar_chave(tipo: TipoVeiculo, marca: str, modelo: str, ano: str) -> str:
    return f"{tipo.value}:{marca}:{modelo}:{ano}"


def ler_chave(chave: str) -> tuple[TipoVeiculo, str, str, str]:
    partes = chave.split(":")
    if len(partes) != 4 or partes[0] not in ("moto", "carro"):
        raise FipeNaoEncontrado("Referência FIPE inválida.")
    tipo, marca, modelo, ano = partes
    return TipoVeiculo(tipo), marca, modelo, ano


def valor(db: Session, tipo: TipoVeiculo, marca: str, modelo: str, ano: str) -> dict[str, Any]:
    """Valor FIPE do mês, com o código FIPE e o mês de referência."""
    _conferir(marca, modelo)
    if not _ANO.match(ano):
        raise FipeNaoEncontrado("Ano inválido.")
    r = consultar(db, f"{CAMINHO[tipo]}/marcas/{marca}/modelos/{modelo}/anos/{ano}")
    dados = r.dados if isinstance(r.dados, dict) else {}
    preco = ler_valor(dados.get("Valor"))
    if preco is None:
        raise FipeNaoEncontrado("A FIPE não informou o valor deste veículo.")
    ano_modelo = dados.get("AnoModelo")
    ano_txt = "Zero km" if str(ano_modelo) == ZERO_KM else str(ano_modelo or "")
    combustivel = str(dados.get("Combustivel") or "").strip()
    marca_nome = str(dados.get("Marca") or "").strip()
    modelo_nome = str(dados.get("Modelo") or "").strip()
    return {
        "tipo": tipo,
        "chave": montar_chave(tipo, marca, modelo, ano),
        "codigo_fipe": str(dados.get("CodigoFipe") or "").strip(),
        "valor": preco,
        "mes_referencia": str(dados.get("MesReferencia") or "").strip(),
        "marca": marca_nome,
        "modelo": modelo_nome,
        "ano_modelo": int(ano_modelo) if isinstance(ano_modelo, int) else None,
        "zero_km": str(ano_modelo) == ZERO_KM,
        "combustivel": combustivel,
        "descricao": " ".join(p for p in (marca_nome, modelo_nome, ano_txt, combustivel) if p),
        "desatualizado": r.desatualizado,
    }


# ---------- busca por texto ("Biz 125 2021"), para o assistente


def _norm(texto: str) -> list[str]:
    base = unicodedata.normalize("NFD", texto)
    base = "".join(c for c in base if unicodedata.category(c) != "Mn").lower()
    base = re.sub(r"(?<=[a-z])(?=\d)|(?<=\d)(?=[a-z])", " ", base)
    return re.findall(r"[a-z0-9]+", base)


def procurar(
    db: Session, tipo: TipoVeiculo, marca: str, modelo: str, ano: int | None
) -> dict[str, Any] | None:
    """Acha marca, modelo (o nome da FIPE com mais palavras em comum) e ano; devolve o valor ou
    None se não achou. Pode levantar FipeIndisponivel."""
    lista, _ = marcas(db, tipo)
    alvo = " ".join(_norm(marca))
    achada = next((m for m in lista if " ".join(_norm(m["nome"])) == alvo), None)
    if achada is None:
        return None
    termos = _norm(modelo)
    if not termos:
        return None
    candidatos = []
    for m in modelos(db, tipo, achada["codigo"])[0]:
        palavras = _norm(m["nome"])
        if all(t in palavras for t in termos):
            # mais curto primeiro: "BIZ 125" antes de "BIZ 125 EX KUROMI"
            candidatos.append((len(palavras), m["nome"], m))
    if not candidatos:
        return None
    candidatos.sort()
    for _, _, escolhido in candidatos[:4]:
        lista_anos = anos(db, tipo, achada["codigo"], escolhido["codigo"])[0]
        if ano is None:
            alvo_ano = next((a for a in lista_anos if not a["codigo"].startswith(ZERO_KM)), None)
        else:
            alvo_ano = next((a for a in lista_anos if a["codigo"].startswith(f"{ano}-")), None)
        if alvo_ano is not None:
            return valor(db, tipo, achada["codigo"], escolhido["codigo"], alvo_ano["codigo"])
    return None
