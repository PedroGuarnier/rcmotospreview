"""Carnês do Asaas que não nasceram no sistema viram vendas importadas (08/12/2026).

Pedido do Pedro: "que tudo vá pra dentro do sistema". Decisões (08/12/2026):
- Cada carnê (parcelamento) do Asaas vira uma venda importada (`Venda.importada`), com o
  cliente, um veículo montado a partir da descrição da cobrança (`Veiculo.importado`), o carnê
  (`Cobranca`, já "criada" no Asaas) e as parcelas ligadas pelo id do Asaas. As cobranças
  avulsas de um cliente (sem parcelamento) viram uma venda só, "cobranças avulsas".
- A venda importada entra na cobrança (inadimplência, régua, acordos, conciliação, webhook, a
  receber, recebimentos), mas não no faturamento, no lucro, nas comissões nem nas metas (não se
  sabe o valor de compra nem o vendedor), nem na linha do veículo (transferência, gravame,
  RENAVE, quadro): é venda de antes do sistema.
- Nada muda no Asaas: só leitura do espelho (`app/historico_asaas.py`).
- Fica de fora o que o próprio sistema criou (externalReference "rc-…": carnês e acordos), o
  que já está ligado a uma parcela e o que foi excluído no Asaas.
- Grava pelo ORM (audit log com quem importou; o agendador grava sem autor).
"""

from __future__ import annotations

import re
import unicodedata
from collections import Counter
from dataclasses import dataclass, field
from datetime import date, timedelta
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.orm import Session

from app import cobranca as C
from app import cruzamento
from app.importacao_bndv import chave_nome
from app.models import (
    AsaasCliente,
    AsaasCobrancaEspelho,
    Cliente,
    Cobranca,
    FormaPagamento,
    Parcela,
    Situacao,
    StatusCobranca,
    TipoVeiculo,
    Usuario,
    Veiculo,
    Venda,
)
from app.tempo import agora, hoje

PREFIXO_AVULSAS = "avulsas:"
ZERO = Decimal("0.00")

# ---------- veículo a partir da descrição da cobrança

MARCAS_MOTO = {
    "honda": "Honda",
    "yamaha": "Yamaha",
    "suzuki": "Suzuki",
    "kawasaki": "Kawasaki",
    "shineray": "Shineray",
    "haojue": "Haojue",
    "dafra": "Dafra",
    "traxx": "Traxx",
    "bmw": "BMW",
    "triumph": "Triumph",
    "harley": "Harley-Davidson",
    "kasinski": "Kasinski",
    "sundown": "Sundown",
    "avelloz": "Avelloz",
    "mottu": "Mottu",
    "royal": "Royal Enfield",
    "ktm": "KTM",
    "jtz": "JTZ",
}
MARCAS_CARRO = {
    "fiat": "Fiat",
    "volkswagen": "Volkswagen",
    "vw": "Volkswagen",
    "chevrolet": "Chevrolet",
    "gm": "Chevrolet",
    "ford": "Ford",
    "renault": "Renault",
    "toyota": "Toyota",
    "hyundai": "Hyundai",
    "nissan": "Nissan",
    "peugeot": "Peugeot",
    "citroen": "Citroën",
    "jeep": "Jeep",
    "kia": "Kia",
    "mitsubishi": "Mitsubishi",
}
# Modelo conhecido sem a marca escrita ("CG 160 FAN 2020"): a marca sai do modelo.
MODELO_MOTO = {
    "cg": "Honda",
    "titan": "Honda",
    "fan": "Honda",
    "biz": "Honda",
    "pop": "Honda",
    "bros": "Honda",
    "nxr": "Honda",
    "xre": "Honda",
    "cb": "Honda",
    "pcx": "Honda",
    "elite": "Honda",
    "start": "Honda",
    "fazer": "Yamaha",
    "factor": "Yamaha",
    "ybr": "Yamaha",
    "nmax": "Yamaha",
    "lander": "Yamaha",
    "crosser": "Yamaha",
    "xtz": "Yamaha",
    "neo": "Yamaha",
    "fluo": "Yamaha",
    "yes": "Suzuki",
    "intruder": "Suzuki",
    "jet": "Shineray",
    "phoenix": "Shineray",
}
MODELO_CARRO = {
    "gol": "Volkswagen",
    "uno": "Fiat",
    "palio": "Fiat",
    "strada": "Fiat",
    "mobi": "Fiat",
    "argo": "Fiat",
    "onix": "Chevrolet",
    "celta": "Chevrolet",
    "prisma": "Chevrolet",
    "corsa": "Chevrolet",
    "ka": "Ford",
    "fiesta": "Ford",
    "sandero": "Renault",
    "logan": "Renault",
    "kwid": "Renault",
    "hb20": "Hyundai",
    "corolla": "Toyota",
    "etios": "Toyota",
}
PALAVRAS_MOTO = {"moto", "motocicleta", "motoneta", "ciclomotor", "scooter"}
PALAVRAS_CARRO = {"carro", "automovel", "automóvel"}

_PARCELA = re.compile(
    r"^\s*(?:parcela|parc\.?)\s*\d+\s*(?:de|/)\s*\d+\s*[.:\-–]*\s*", re.IGNORECASE
)
# Placa: "ABC1234", "ABC-1234", "ABC1D23"; com espaço só depois de "placa" ("FAN 2020" não é).
_PLACA = re.compile(r"\b([A-Z]{3})-?(\d[A-Z0-9]\d{2})\b")
_PLACA_ROTULO = re.compile(r"\bPLACA\W*([A-Z]{3})[\s-]?(\d[A-Z0-9]\d{2})\b")
_ANO = re.compile(r"\b(19[89]\d|20[0-4]\d)(?:\s*/\s*(19[89]\d|20[0-4]\d))?\b")
_CORTE = re.compile(r"\b(?:placa|ano|cor|chassi|renavam|cliente|ref|venda)\b", re.IGNORECASE)


def _sem_acento(texto: str) -> str:
    return "".join(
        c for c in unicodedata.normalize("NFD", texto) if unicodedata.category(c) != "Mn"
    )


def limpar_descricao(texto: str | None) -> str:
    """Tira o "Parcela 1 de 24." que o Asaas põe na frente de cada parcela."""
    return _PARCELA.sub("", (texto or "").strip()).strip(" .-–:")


@dataclass
class VeiculoSugerido:
    tipo: TipoVeiculo
    marca: str
    modelo: str
    ano: int | None
    placa: str | None
    identificado: bool  # achou marca ou modelo conhecido na descrição
    texto: str  # a descrição usada (sem "Parcela n de m")


def veiculo_da_descricao(texto: str | None) -> VeiculoSugerido:
    limpo = limpar_descricao(texto)
    maiusculo = limpo.upper()
    placa = None
    if m := _PLACA_ROTULO.search(maiusculo) or _PLACA.search(maiusculo):
        placa = m.group(1) + m.group(2)
    ano = None
    if m := _ANO.search(limpo):
        ano = int(m.group(2) or m.group(1))  # "2020/2021": o ano do modelo

    palavras = re.findall(r"[\wÀ-ÿ]+", _sem_acento(limpo).lower())
    tipo = TipoVeiculo.moto
    if any(p in PALAVRAS_CARRO for p in palavras):
        tipo = TipoVeiculo.carro
    marca = None
    inicio = None
    for i, p in enumerate(palavras):
        if p in MARCAS_MOTO:
            marca, inicio = MARCAS_MOTO[p], i + 1
            break
        if p in MARCAS_CARRO:
            marca, inicio, tipo = MARCAS_CARRO[p], i + 1, TipoVeiculo.carro
            break
    if marca is None:
        for i, p in enumerate(palavras):
            if p in MODELO_MOTO:
                marca, inicio = MODELO_MOTO[p], i
                break
            if p in MODELO_CARRO:
                marca, inicio, tipo = MODELO_CARRO[p], i, TipoVeiculo.carro
                break

    if marca is None or inicio is None:
        return VeiculoSugerido(
            tipo=tipo,
            marca="Não informada",
            modelo=(limpo[:120] or "Veículo do carnê importado"),
            ano=ano,
            placa=placa,
            identificado=False,
            texto=limpo,
        )
    # Modelo: as palavras depois da marca, até a placa, o ano ou "placa/cor/ano…".
    tokens = re.findall(r"[\wÀ-ÿ./-]+", limpo)
    normalizados = [_sem_acento(t).lower().strip("./-") for t in tokens]
    # posição do token da marca/modelo na lista original
    alvo = (
        palavras[inicio - 1]
        if inicio > 0 and palavras[inicio - 1] in (set(MARCAS_MOTO) | set(MARCAS_CARRO))
        else palavras[inicio]
    )
    pos = next((i for i, t in enumerate(normalizados) if t == alvo), 0)
    if alvo in MARCAS_MOTO or alvo in MARCAS_CARRO:
        pos += 1
    modelo_tokens = []
    for t in tokens[pos:]:
        tn = _sem_acento(t).lower().strip("./-")
        if _CORTE.fullmatch(tn) or _ANO.fullmatch(t.strip("./-")):
            break
        if placa and t.upper().replace("-", "") == placa:
            break
        if tn in PALAVRAS_MOTO or tn in PALAVRAS_CARRO:
            continue
        modelo_tokens.append(t.strip(".-/").upper() if len(t) <= 4 else t.strip(".-/").title())
        if len(modelo_tokens) >= 5:
            break
    modelo = " ".join(x for x in modelo_tokens if x)[:120] or "Não informado"
    return VeiculoSugerido(
        tipo=tipo, marca=marca, modelo=modelo, ano=ano, placa=placa, identificado=True, texto=limpo
    )


# ---------- o que falta importar


@dataclass
class Grupo:
    chave: str  # id do parcelamento no Asaas, ou "avulsas:<cliente>"
    cliente_id: str | None
    cobrancas: list[AsaasCobrancaEspelho] = field(default_factory=list)
    cobranca_existente_id: int | None = None  # carnê importado antes: só acrescenta parcelas

    @property
    def parcelamento_id(self) -> str | None:
        return None if self.chave.startswith(PREFIXO_AVULSAS) else self.chave

    def descricao(self) -> str:
        textos = [limpar_descricao(c.descricao) for c in self.cobrancas if c.descricao]
        textos = [t for t in textos if t]
        return Counter(textos).most_common(1)[0][0] if textos else ""


def _do_sistema(c: AsaasCobrancaEspelho) -> bool:
    return bool(c.referencia_externa and c.referencia_externa.startswith("rc-"))


def grupos_pendentes(db: Session) -> list[Grupo]:
    """Cobranças do espelho que ainda não estão no sistema, agrupadas em carnês."""
    ligadas = select(Parcela.asaas_id).where(Parcela.asaas_id.is_not(None))
    soltas = db.scalars(
        select(AsaasCobrancaEspelho)
        .where(
            AsaasCobrancaEspelho.excluida.is_(False),
            AsaasCobrancaEspelho.id.not_in(ligadas),
        )
        .order_by(AsaasCobrancaEspelho.vencimento, AsaasCobrancaEspelho.numero_parcela)
    ).all()
    grupos: dict[str, Grupo] = {}
    for c in soltas:
        if _do_sistema(c):
            continue
        chave = c.parcelamento_id or f"{PREFIXO_AVULSAS}{c.cliente_id or ''}"
        grupo = grupos.setdefault(chave, Grupo(chave=chave, cliente_id=c.cliente_id))
        grupo.cobrancas.append(c)
    if not grupos:
        return []
    # Carnês já importados: as cobranças novas entram neles.
    existentes = db.execute(
        select(Cobranca.id, Cobranca.asaas_parcelamento_id, Cobranca.asaas_cliente_id)
        .join(Cobranca.venda)
        .where(Venda.importada.is_(True))
    ).all()
    por_parcelamento = {p: i for i, p, _ in existentes if p}
    por_cliente_avulsas = {cl: i for i, p, cl in existentes if not p and cl}
    for g in grupos.values():
        if g.parcelamento_id:
            g.cobranca_existente_id = por_parcelamento.get(g.parcelamento_id)
        else:
            g.cobranca_existente_id = por_cliente_avulsas.get(g.cliente_id)
    return sorted(grupos.values(), key=lambda g: (g.cobrancas[0].vencimento or date.min, g.chave))


def cliente_do_sistema(
    db: Session, cad: AsaasCliente | None, asaas_id: str | None
) -> Cliente | None:
    if asaas_id:
        achado = db.scalar(select(Cliente).where(Cliente.asaas_id == asaas_id))
        if achado is not None:
            return achado
    documento = re.sub(r"\D", "", (cad.cpf_cnpj or "") if cad else "")
    if documento:
        achado = db.scalar(
            select(Cliente).where(Cliente.cpf_cnpj == documento).order_by(Cliente.id)
        )
        if achado is not None or cad is None or not cad.nome:
            return achado
        # Entrou sem documento por outro caminho (BNDV, venda): o mesmo nome, se for um só.
        nome = chave_nome(cad.nome)
        mesmos = [
            c
            for c in db.scalars(select(Cliente).where(Cliente.cpf_cnpj.is_(None)))
            if chave_nome(c.nome) == nome
        ]
        return mesmos[0] if len(mesmos) == 1 else None
    return None


# ---------- gravação


def _telefone(cad: AsaasCliente) -> str | None:
    d = re.sub(r"\D", "", cad.celular or cad.telefone or "")
    d = re.sub(r"^55(?=\d{10,11}$)", "", d)
    return d if len(d) in (10, 11) else None


def _cliente(db: Session, grupo: Grupo) -> Cliente:
    cad = db.get(AsaasCliente, grupo.cliente_id) if grupo.cliente_id else None
    cliente = cliente_do_sistema(db, cad, grupo.cliente_id)
    documento = re.sub(r"\D", "", (cad.cpf_cnpj or "") if cad else "")
    if cliente is not None:
        if grupo.cliente_id and not cliente.asaas_id:
            cliente.asaas_id = grupo.cliente_id
        if not cliente.cpf_cnpj and len(documento) in (11, 14):
            cliente.cpf_cnpj = documento  # achado pelo nome: ganha o documento do Asaas
        if cad is not None:
            if not cliente.telefone:
                cliente.telefone = _telefone(cad)
            if not cliente.email and cad.email:
                cliente.email = cad.email[:255]
        return cliente
    cliente = Cliente(
        nome=((cad.nome if cad else None) or "Cliente do Asaas sem nome")[:160],
        cpf_cnpj=documento if len(documento) in (11, 14) else None,
        telefone=_telefone(cad) if cad else None,
        email=(cad.email[:255] if cad and cad.email else None),
        asaas_id=grupo.cliente_id,
    )
    db.add(cliente)
    return cliente


def _veiculo(db: Session, grupo: Grupo) -> Veiculo:
    s = veiculo_da_descricao(grupo.descricao())
    placa = s.placa
    if placa and db.scalar(select(Veiculo.id).where(Veiculo.placa == placa)) is not None:
        placa = None  # a placa já é de outro veículo do sistema: não liga sem conferência
    observacao = "Veículo de venda importada do Asaas (carnê de antes do sistema)."
    if s.texto:
        observacao += f" Descrição no Asaas: “{s.texto[:300]}”."
    return Veiculo(
        tipo=s.tipo,
        marca=s.marca[:60],
        modelo=s.modelo[:120],
        ano_fabricacao=s.ano,
        ano_modelo=s.ano,
        placa=placa,
        situacao=Situacao.vendido,
        importado=True,
        observacoes=observacao,
    )


def _encargos(cobranca: Cobranca, pagamento: dict) -> None:
    multa = pagamento.get("fine") or {}
    juros = pagamento.get("interest") or {}
    try:
        if multa.get("value") and multa.get("type", "PERCENTAGE") == "PERCENTAGE":
            cobranca.multa_percentual = Decimal(str(multa["value"])).quantize(Decimal("0.01"))
        if juros.get("value"):
            cobranca.juros_mes_percentual = Decimal(str(juros["value"])).quantize(Decimal("0.01"))
    except (ArithmeticError, ValueError):
        pass


def _acrescentar(cobranca: Cobranca, cobrancas: list[AsaasCobrancaEspelho]) -> int:
    """Cria as parcelas do carnê a partir das cobranças do Asaas (com a situação de lá)."""
    usados = {p.numero for p in cobranca.parcelas}
    proximo = max(usados, default=0) + 1
    for c in sorted(
        cobrancas, key=lambda c: (c.numero_parcela or 0, c.vencimento or date.min, c.id)
    ):
        numero = c.numero_parcela if c.numero_parcela and c.numero_parcela not in usados else None
        if numero is None:
            numero = proximo
        usados.add(numero)
        proximo = max(usados) + 1
        parcela = Parcela(
            venda=cobranca.venda,
            numero=numero,
            vencimento=c.vencimento or hoje(),
            valor=c.valor or ZERO,
        )
        cobranca.parcelas.append(parcela)
        C.aplicar_pagamento(parcela, c.dados)
    return len(cobrancas)


def importar_grupo(
    db: Session, grupo: Grupo, usuario: Usuario | None, vendedor_id: int | None = None
) -> Venda:
    """Grava a venda importada (ou acrescenta as parcelas novas ao carnê já importado).
    `vendedor_id`: quem fica como responsável da venda (quem importou; no agendador, quem fez
    a primeira importação). Não faz commit."""
    if grupo.cobranca_existente_id is not None:
        cobranca = db.get(Cobranca, grupo.cobranca_existente_id)
        assert cobranca is not None
        n = _acrescentar(cobranca, grupo.cobrancas)
        db.flush()
        cobranca.venda.valor = sum((p.valor for p in cobranca.parcelas), ZERO)
        cobranca.venda.numero_parcelas = len(cobranca.parcelas)
        C.registrar(
            db,
            "importada",
            f"{n} {'cobrança nova' if n == 1 else 'cobranças novas'} do Asaas "
            "acrescentada(s) ao carnê importado.",
            venda_id=cobranca.venda_id,
            cliente_id=cobranca.venda.cliente_id,
            usuario=usuario,
        )
        return cobranca.venda

    responsavel = vendedor_id or (usuario.id if usuario else None)
    if responsavel is None:
        raise ValueError("Venda importada precisa de um responsável.")
    cliente = _cliente(db, grupo)
    veiculo = _veiculo(db, grupo)
    valores = [c.valor or ZERO for c in grupo.cobrancas]
    vencimentos = sorted(c.vencimento for c in grupo.cobrancas if c.vencimento)
    criadas = sorted(c.criada_em for c in grupo.cobrancas if c.criada_em)
    primeiro = vencimentos[0] if vencimentos else agora().date()
    data_venda = criadas[0] if criadas else primeiro - timedelta(days=30)
    venda = Venda(
        veiculo=veiculo,
        cliente=cliente,
        vendedor_id=responsavel,
        registrada_por_id=usuario.id if usuario else None,
        data_venda=min(data_venda, primeiro),
        valor=sum(valores, ZERO),
        forma=FormaPagamento.parcelado_loja,
        numero_parcelas=len(grupo.cobrancas),
        valor_parcela=Counter(valores).most_common(1)[0][0] if valores else ZERO,
        primeiro_vencimento=primeiro,
        valor_compra=ZERO,
        total_custos=ZERO,
        lucro=ZERO,
        importada=True,
    )
    cobranca = Cobranca(
        venda=venda,
        referencia=C.nova_referencia(),
        status=StatusCobranca.criada,
        asaas_cliente_id=grupo.cliente_id,
        asaas_parcelamento_id=grupo.parcelamento_id,
    )
    _encargos(cobranca, grupo.cobrancas[0].dados)
    db.add_all([veiculo, venda, cobranca])
    _acrescentar(cobranca, grupo.cobrancas)
    db.flush()
    tipo = "carnê" if grupo.parcelamento_id else "cobranças avulsas"
    C.registrar(
        db,
        "importada",
        f"Venda importada do Asaas ({tipo} de antes do sistema): "
        f"{len(grupo.cobrancas)} {'parcela' if len(grupo.cobrancas) == 1 else 'parcelas'}, "
        f"total {C._moeda(venda.valor)}.",
        venda_id=venda.id,
        cliente_id=cliente.id,
        usuario=usuario,
    )
    return venda


@dataclass
class Resultado:
    vendas: int = 0
    acrescentadas: int = 0
    parcelas: int = 0
    ligadas_bndv: int = 0  # compras do BNDV ligadas aos carnês (app/cruzamento.py)
    erros: list[str] = field(default_factory=list)


def responsavel_automatico(db: Session) -> int | None:
    """Quem fez a primeira importação (fica como responsável das que o agendador traz)."""
    return db.scalar(
        select(Venda.registrada_por_id)
        .where(Venda.importada.is_(True), Venda.registrada_por_id.is_not(None))
        .order_by(Venda.id)
        .limit(1)
    )


def importar(
    db: Session,
    usuario: Usuario | None,
    chaves: set[str] | None = None,
    *,
    vendedor_id: int | None = None,
) -> Resultado:
    """Importa os grupos pendentes (todos, ou só `chaves`). Um commit por carnê: um erro num
    carnê não desfaz os outros. Sem `usuario` (agendador), o audit log fica sem autor."""
    resultado = Resultado()
    db.info["usuario"] = usuario  # autor no audit log (None = sistema)
    for grupo in grupos_pendentes(db):
        if chaves is not None and grupo.chave not in chaves:
            continue
        try:
            with db.begin_nested():
                importar_grupo(db, grupo, usuario, vendedor_id)
            db.commit()
        except Exception as exc:  # noqa: BLE001 - registra e segue para o próximo carnê
            db.rollback()
            resultado.erros.append(f"{grupo.chave}: {type(exc).__name__}: {str(exc)[:200]}")
            continue
        if grupo.cobranca_existente_id is None:
            resultado.vendas += 1
        else:
            resultado.acrescentadas += 1
        resultado.parcelas += len(grupo.cobrancas)
    try:
        resultado.ligadas_bndv = cruzamento.cruzar(db)
        db.commit()
    except Exception as exc:  # noqa: BLE001 - o cruzamento não desfaz a importação
        db.rollback()
        resultado.erros.append(f"cruzamento com o BNDV: {type(exc).__name__}: {str(exc)[:200]}")
    return resultado


def automatica(db: Session) -> Resultado | None:
    """No agendador, depois de atualizar o espelho: o que apareceu no Asaas depois da primeira
    importação entra sozinho (carnês novos feitos direto no Asaas e parcelas novas)."""
    responsavel = responsavel_automatico(db)
    if responsavel is None:
        return None  # ninguém importou ainda: a primeira vez é pela tela, com conferência
    return importar(db, None, vendedor_id=responsavel)
