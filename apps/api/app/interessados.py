"""Interessados (CRM simples): o que cada um procura, quem atende, quando retornar e a combinação
com o estoque.

- Combinação: quando um veículo PASSA a "à venda" (cadastro, edição, quadro, assistente ou venda
  cancelada — qualquer caminho que grave pelo ORM), os interessados ativos que combinam ganham um
  aviso interno (`AvisoInteressado`) para o responsável, com a mensagem pronta e o link wa.me.
  Ponto único: o listener deste módulo (como as etapas da linha do veículo em `app/linha.py`).
  Nada vai sozinho para o cliente: o WhatsApp oficial ainda não existe.
- Compra: venda nova cujo comprador tem o mesmo WhatsApp de um interessado ativo marca o
  interessado como "comprou" e liga ao cadastro do cliente (listener, sem mexer na venda).
- Regra da combinação (`combina`): tudo o que estiver preenchido no interesse precisa bater
  (tipo, marca, modelo, faixa de ano, faixa de preço). Interesse sem nenhum critério além do tipo
  não combina com nada (senão todo veículo novo avisaria todo mundo). Veículo que o interessado
  marcou como "de interesse" combina sempre que volta à venda.
- Retenção (LGPD): interessado sem compra e sem movimento há INTERESSADOS_RETENCAO_MESES é
  apagado pelo agendador (`apagar_antigos`).
"""

from __future__ import annotations

import re
import unicodedata
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from typing import Any

from sqlalchemy import ColumnElement, event, or_, select, true
from sqlalchemy import inspect as sa_inspect
from sqlalchemy.orm import Session

from app.config import obter_config
from app.models import (
    INTERESSADO_ATIVO,
    AnotacaoInteressado,
    AvisoInteressado,
    Cliente,
    Interessado,
    InteresseVeiculo,
    Situacao,
    SituacaoInteressado,
    TipoVeiculo,
    Usuario,
    Veiculo,
    Venda,
)
from app.permissoes import P, pode
from app.tempo import hoje

# Apelidos comuns de marca (o que a pessoa escreve → como o estoque grava).
_APELIDOS = {
    "vw": "volkswagen",
    "gm": "chevrolet",
    "chevy": "chevrolet",
    "mercedes": "mercedes benz",
}


def normalizar(texto: str | None) -> str:
    """Minúsculas, sem acento, letras separadas de números ("CG160" → "cg 160")."""
    if not texto:
        return ""
    base = unicodedata.normalize("NFD", texto)
    base = "".join(c for c in base if unicodedata.category(c) != "Mn").lower()
    base = re.sub(r"(?<=[a-z])(?=\d)|(?<=\d)(?=[a-z])", " ", base)
    return " ".join(re.findall(r"[a-z0-9]+", base))


def _palavras(texto: str | None) -> list[str]:
    return normalizar(texto).split()


def _marca(texto: str) -> str:
    n = normalizar(texto)
    return _APELIDOS.get(n, n)


def ano_do_veiculo(v: Veiculo) -> int | None:
    return v.ano_modelo or v.ano_fabricacao


def tem_criterio(i: Interessado) -> bool:
    """Interesse com algo além do tipo (senão combinaria com tudo)."""
    return bool(
        i.marcas
        or i.modelos
        or i.ano_min is not None
        or i.ano_max is not None
        or i.preco_min is not None
        or i.preco_max is not None
    )


def combina(
    i: Interessado,
    v: Veiculo,
    veiculos_de_interesse: set[int] | None = None,
    *,
    exigir_a_venda: bool = True,
) -> bool:
    """O veículo à venda combina com o interesse? Função pura (não consulta o banco).

     avalia o veículo como se estivesse à venda (na página do veículo, a
    equipe vê quem vai querer antes de anunciar)."""
    if i.situacao not in INTERESSADO_ATIVO:
        return False
    if exigir_a_venda and v.situacao != Situacao.a_venda:
        return False
    if veiculos_de_interesse is None:
        veiculos_de_interesse = {iv.veiculo_id for iv in i.veiculos}
    if v.id is not None and v.id in veiculos_de_interesse:
        return True
    if not tem_criterio(i):
        return False
    if i.tipo is not None and TipoVeiculo(i.tipo) != TipoVeiculo(v.tipo):
        return False
    if i.marcas and _marca(v.marca) not in {_marca(m) for m in i.marcas}:
        return False
    if i.modelos:
        nome = set(_palavras(f"{v.marca} {v.modelo}"))
        if not any((termo := _palavras(m)) and set(termo) <= nome for m in i.modelos):
            return False
    ano = ano_do_veiculo(v)
    if (i.ano_min is not None or i.ano_max is not None) and ano is None:
        return False  # o interessado fixou o ano e o veículo não tem ano: não arrisca
    if i.ano_min is not None and ano < i.ano_min:
        return False
    if i.ano_max is not None and ano > i.ano_max:
        return False
    preco = v.preco_venda
    if (i.preco_min is not None or i.preco_max is not None) and preco is None:
        return False
    if i.preco_min is not None and preco < i.preco_min:
        return False
    if i.preco_max is not None and preco > i.preco_max:
        return False
    return True


# ---------- textos


def moeda(valor: Decimal) -> str:
    texto = f"{valor:,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")
    return f"R$ {texto}"


def _moeda_curta(valor: Decimal) -> str:
    """R$ 13.000 (sem centavos quando redondo)."""
    if valor == valor.to_integral_value():
        return "R$ " + f"{int(valor):,}".replace(",", ".")
    return moeda(valor)


def resumo_interesse(i: Interessado) -> str:
    """ "moto Honda Biz, de 2020 em diante, até R$ 13.000" (vazio se não há critério)."""
    partes: list[str] = []
    nome = " ".join(
        p
        for p in (
            TipoVeiculo(i.tipo).value if i.tipo else "",
            " ou ".join(i.marcas or []),
            " ou ".join(i.modelos or []),
        )
        if p
    )
    if nome:
        partes.append(nome)
    if i.ano_min and i.ano_max:
        partes.append(
            f"ano {i.ano_min}" if i.ano_min == i.ano_max else f"de {i.ano_min} a {i.ano_max}"
        )
    elif i.ano_min:
        partes.append(f"de {i.ano_min} em diante")
    elif i.ano_max:
        partes.append(f"até {i.ano_max}")
    if i.preco_min is not None and i.preco_max is not None:
        partes.append(f"de {_moeda_curta(i.preco_min)} a {_moeda_curta(i.preco_max)}")
    elif i.preco_max is not None:
        partes.append(f"até {_moeda_curta(i.preco_max)}")
    elif i.preco_min is not None:
        partes.append(f"a partir de {_moeda_curta(i.preco_min)}")
    return ", ".join(partes)


def primeiro_nome(nome: str | None) -> str:
    """ "Carlos (exemplo)" → "Carlos"."""
    limpo = re.sub(r"\(.*?\)", "", nome or "").strip()
    return limpo.split()[0] if limpo else ""


def slug_veiculo(v: Veiculo) -> str:
    """O mesmo endereço do site (`apps/web/src/components/site/anuncio.ts`): só o ID identifica."""
    nome = f"{v.marca} {v.modelo}" + (f" {v.ano_modelo}" if v.ano_modelo else "")
    sem_acento = "".join(
        c for c in unicodedata.normalize("NFD", nome) if unicodedata.category(c) != "Mn"
    ).lower()
    legivel = re.sub(r"[^a-z0-9]+", "-", sem_acento).strip("-")
    return f"{v.id}-{legivel}" if legivel else str(v.id)


def link_anuncio(v: Veiculo) -> str | None:
    base = obter_config().site_url.strip().rstrip("/")
    return f"{base}/veiculo/{slug_veiculo(v)}" if base else None


def mensagem_pronta(i: Interessado, v: Veiculo) -> str:
    """Mensagem para o vendedor mandar pelo WhatsApp dele (pode editar antes de enviar)."""
    ola = f"Olá, {primeiro_nome(i.nome)}!" if primeiro_nome(i.nome) else "Olá!"
    quem = primeiro_nome(i.responsavel.nome) if i.responsavel is not None else ""
    apresentacao = f"Aqui é {quem}, da RC Motos." if quem else "Aqui é da RC Motos."
    artigo = "a" if TipoVeiculo(v.tipo) == TipoVeiculo.moto else "o"
    nome = f"{v.marca} {v.modelo}" + (f" {v.ano_modelo}" if v.ano_modelo else "")
    detalhes = []
    if v.cor:
        detalhes.append(v.cor.lower())
    if v.km is not None:
        detalhes.append(f"{v.km:,} km".replace(",", "."))
    detalhes_txt = "".join(f", {d}" for d in detalhes)
    preco = ""
    if v.preco_venda is not None:
        preco = ("," if detalhes else "") + f" por {_moeda_curta(v.preco_venda)}"
    linhas = [
        f"{ola} {apresentacao}",
        f"Chegou na loja {artigo} {nome}{detalhes_txt}{preco}.",
    ]
    resumo = resumo_interesse(i)
    if resumo:
        linhas.append(f"Lembrei de você, que estava procurando {resumo}.")
    link = link_anuncio(v)
    if link:
        linhas.append(f"Fotos e detalhes: {link}")
    linhas.append("Quer que eu separe para você ver?")
    return "\n".join(linhas)


def link_whatsapp(telefone: str, mensagem: str | None = None) -> str:
    """wa.me com o número do cliente (Brasil) e a mensagem pronta."""
    from urllib.parse import quote

    numero = re.sub(r"\D", "", telefone)
    if not numero.startswith("55"):
        numero = f"55{numero}"
    return f"https://wa.me/{numero}" + (f"?text={quote(mensagem)}" if mensagem else "")


# ---------- visibilidade (vendedor: os próprios e os sem responsável)


def ve_todos(usuario: Usuario) -> bool:
    return pode(usuario, P.interessados_gerir)


def filtro_visiveis(usuario: Usuario) -> ColumnElement[bool]:
    if ve_todos(usuario):
        return true()
    return or_(Interessado.responsavel_id.is_(None), Interessado.responsavel_id == usuario.id)


def pode_ver(usuario: Usuario, i: Interessado) -> bool:
    return ve_todos(usuario) or i.responsavel_id in (None, usuario.id)


# ---------- combinação e avisos


def avisar_combinacoes(db: Session, veiculo: Veiculo) -> list[AvisoInteressado]:
    """O veículo acabou de ir para "à venda": um aviso por interessado ativo que combina (e que
    ainda não foi avisado deste veículo)."""
    if veiculo.situacao != Situacao.a_venda or veiculo.id is None:
        return []
    candidatos = db.scalars(
        select(Interessado).where(
            Interessado.situacao.in_(INTERESSADO_ATIVO),
            or_(Interessado.tipo.is_(None), Interessado.tipo == veiculo.tipo),
        )
    ).all()
    # quem marcou este veículo como de interesse entra mesmo que o tipo seja outro
    marcados = set(
        db.scalars(
            select(InteresseVeiculo.interessado_id).where(InteresseVeiculo.veiculo_id == veiculo.id)
        )
    )
    extras = [
        i
        for i in db.scalars(select(Interessado).where(Interessado.id.in_(marcados)))
        if i not in candidatos
    ]
    ja_avisados = set(
        db.scalars(
            select(AvisoInteressado.interessado_id).where(AvisoInteressado.veiculo_id == veiculo.id)
        )
    )
    novos = []
    for interessado in [*candidatos, *extras]:
        if interessado.id in ja_avisados:
            continue
        lista = {veiculo.id} if interessado.id in marcados else set()
        if not combina(interessado, veiculo, lista):
            continue
        aviso = AvisoInteressado(
            interessado=interessado,
            veiculo_id=veiculo.id,
            mensagem=mensagem_pronta(interessado, veiculo),
            status="pendente",
        )
        db.add(aviso)
        novos.append(aviso)
    return novos


def anotar(
    db: Session, interessado: Interessado, texto: str, autor: Usuario | None = None
) -> AnotacaoInteressado:
    anotacao = AnotacaoInteressado(
        texto=texto,
        autor_id=autor.id if autor else None,
        autor_nome=autor.nome if autor else None,
    )
    interessado.anotacoes.append(anotacao)
    db.add(anotacao)
    return anotacao


def ligar_compra(db: Session, venda: Venda) -> list[Interessado]:
    """Venda nova: interessado ativo com o mesmo WhatsApp do comprador vira "comprou"."""
    cliente = venda.cliente if venda.cliente is not None else db.get(Cliente, venda.cliente_id)
    if cliente is None or not cliente.telefone:
        return []
    ligados = []
    for interessado in db.scalars(
        select(Interessado).where(
            Interessado.telefone == cliente.telefone,
            Interessado.situacao.in_(INTERESSADO_ATIVO),
        )
    ):
        interessado.situacao = SituacaoInteressado.comprou
        interessado.cliente_id = cliente.id
        interessado.proximo_contato = None
        veiculo = venda.veiculo if venda.veiculo is not None else db.get(Veiculo, venda.veiculo_id)
        descricao = veiculo.descricao if veiculo is not None else f"veículo nº {venda.veiculo_id}"
        anotar(db, interessado, f"Comprou {descricao} (venda nº {venda.id}).")
        ligados.append(interessado)
    return ligados


# ---------- listeners (qualquer caminho que grave pelo ORM)


def _ao_flush(session: Session, _contexto: Any) -> None:
    veiculos = session.info.setdefault("interessados_a_venda", set())
    vendas = session.info.setdefault("interessados_vendas", set())
    for obj in list(session.new) + list(session.dirty):
        if isinstance(obj, Venda) and obj in session.new:
            vendas.add(obj.id)
            continue
        if not isinstance(obj, Veiculo) or obj.situacao != Situacao.a_venda:
            continue
        if obj in session.new:
            veiculos.add(obj.id)
            continue
        historico = sa_inspect(obj).attrs.situacao.history
        if historico.added and not (historico.deleted and historico.deleted[0] == Situacao.a_venda):
            veiculos.add(obj.id)


def _depois_do_flush(session: Session, _contexto: Any) -> None:
    veiculos = session.info.pop("interessados_a_venda", None)
    vendas = session.info.pop("interessados_vendas", None)
    if not veiculos and not vendas:
        return
    with session.no_autoflush:
        for venda_id in sorted(v for v in (vendas or ()) if v is not None):
            venda = session.get(Venda, venda_id)
            if venda is not None:
                ligar_compra(session, venda)
        for veiculo_id in sorted(v for v in (veiculos or ()) if v is not None):
            veiculo = session.get(Veiculo, veiculo_id)
            if veiculo is not None:
                avisar_combinacoes(session, veiculo)


def instalar(fabrica_sessao: Any) -> None:
    for nome, funcao in (("after_flush", _ao_flush), ("after_flush_postexec", _depois_do_flush)):
        if not event.contains(fabrica_sessao, nome, funcao):
            event.listen(fabrica_sessao, nome, funcao)


# ---------- "o que procura" escrito no site → critérios

_ANO_NO_TEXTO = re.compile(r"(?<![\d.,])((?:19|20)\d{2})(?![\d.,])")
_ENTRADA = re.compile(
    r"\b(?:entrada|sinal|parcelas?|presta\w*)\s+(?:de\s+)?(?:r\$\s*)?[\d.,]+(?:\s*(?:mil|k|reais))?",
    re.IGNORECASE,
)


def interpretar_procura(texto: str, dia: date | None = None) -> dict[str, Any]:
    """Tenta tirar tipo, marca, modelo, ano e preço máximo do texto livre ("Biz 125 2021 até 13
    mil"). Usa a leitura do assistente (função pura). O que não der para entender fica só no
    texto (observação) para a equipe ler."""
    from app.assistente import _MARCAS, interpretar  # import tardio: o assistente é grande

    campos: dict[str, Any] = {}
    # "entrada de 5 mil" é o que a pessoa tem para dar, não o teto do preço
    limpo = _ENTRADA.sub(" ", texto[:300])
    try:
        lido = interpretar(limpo, contexto="cadastro", dia=dia)
    except Exception:  # leitura é ajuda, nunca impede o pedido
        return campos
    achado = lido.campos
    if achado.get("tipo"):
        campos["tipo"] = TipoVeiculo(achado["tipo"])
    # Só marca do catálogo: palavra solta ("qualquer coisa") viraria marca que nunca combina.
    if achado.get("marca") and str(achado["marca"]) in set(_MARCAS.values()):
        campos["marcas"] = [str(achado["marca"])]
        if achado.get("modelo"):
            campos["modelos"] = [str(achado["modelo"])]
    ano = achado.get("ano_modelo") or achado.get("ano_fabricacao")
    anos: set[int] = set()
    if isinstance(ano, int):
        # "de 2018 a 2021", "2019 ou 2020": a faixa toda (a leitura do assistente fica com o
        # último ano, e o interessado deixaria de combinar com os anteriores)
        limite = (dia or hoje()).year + 1
        anos = {ano} | {int(a) for a in _ANO_NO_TEXTO.findall(limpo) if 1950 <= int(a) <= limite}
        campos["ano_min"] = min(anos)
        if len(anos) > 1:
            campos["ano_max"] = max(anos)
    teto = [
        v
        for v, _ in lido.soltos
        if Decimal(1000) <= v <= Decimal(5_000_000) and v not in {Decimal(a) for a in anos}
    ]
    if teto:
        campos["preco_max"] = max(teto)
    norm = normalizar(texto)
    if "tipo" not in campos:
        if re.search(r"\b(moto|motos|motoca)\b", norm):
            campos["tipo"] = TipoVeiculo.moto
        elif re.search(r"\b(carro|carros)\b", norm):
            campos["tipo"] = TipoVeiculo.carro
    return campos


# ---------- retenção (LGPD)


def apagar_antigos(db: Session, dia: date, meses: int | None = None) -> int:
    """Apaga interessados sem compra e sem movimento (cadastro, edição, anotação, contato) há
    mais de N meses. Pelo ORM: o histórico registra a exclusão."""
    meses = obter_config().interessados_retencao_meses if meses is None else meses
    if meses <= 0:
        return 0
    limite = datetime.combine(dia, datetime.min.time(), tzinfo=UTC) - timedelta(days=30 * meses)
    antigos = db.scalars(
        select(Interessado).where(
            Interessado.situacao != SituacaoInteressado.comprou,
            Interessado.atualizado_em < limite,
            or_(Interessado.ultimo_contato_em.is_(None), Interessado.ultimo_contato_em < limite),
            or_(Interessado.proximo_contato.is_(None), Interessado.proximo_contato < dia),
        )
    ).all()
    for interessado in antigos:
        db.delete(interessado)
    if antigos:
        db.commit()
    return len(antigos)
