"""Importação das planilhas do BNDV (o sistema que a loja usava antes).

O que entra (decisão da loja, 12/12/2026):
- **Clientes** (aba "Clientes" do BNDV): o mesmo CPF/CNPJ já cadastrado só ganha os dados que
  estão vazios aqui (nada é sobrescrito); os outros viram clientes novos. CPF/CNPJ inválido:
  o cliente entra sem o documento (e, numa nova importação, é achado pelo nome).
- **Histórico** (veículos "Vendido"): vira `CompraAnterior` ligada ao cliente pelo nome do
  comprador. O BNDV não traz valores, então nada disto é venda: fica fora de faturamento,
  lucro, imposto, comissões, metas, painel e relatórios. Aparece na ficha do cliente e na busca.
- **Estoque** ("Em estoque" e "Em compra"): vai para `bndv_estoque` e espera alguém conferir
  (ligar a um veículo do sistema, cadastrar como novo ou ignorar). Nada entra no estoque sozinho.

A importação pode rodar de novo com planilhas mais novas: o que já entrou não se repete
(cliente pelo CPF/CNPJ, compra por placa + data da venda, estoque pela placa).

Abas reconhecidas pelos títulos das colunas, em qualquer arquivo e em qualquer ordem: clientes
(Razão Social, CPF/CNPJ) e veículos (Placa, Veículo, Situação). As outras são ignoradas.

O .xlsx é um zip com XML vindo de fora: antes do openpyxl, o tamanho descompactado é conferido
(nada de "zip bomb") e XML com DOCTYPE/ENTITY é recusado (sem entidades externas). Grava pelo
ORM: tudo vai para o Histórico (audit log) com quem importou.
"""

import re
import unicodedata
import zipfile
from dataclasses import dataclass, field
from datetime import UTC, date, datetime
from io import BytesIO

import openpyxl
from sqlalchemy import select
from sqlalchemy.orm import Session

from app import schemas
from app.models import (
    SITUACOES_EM_ESTOQUE,
    Cliente,
    CompraAnterior,
    DecisaoEstoqueBndv,
    EstoqueBndv,
    TipoVeiculo,
    Usuario,
    Veiculo,
)
from app.permissoes import P, pode
from app.validacao import (
    normalizar_cep,
    normalizar_cpf_cnpj,
    normalizar_placa,
    normalizar_telefone,
    normalizar_uf,
    so_digitos,
)

ORIGEM = "bndv"
LIMITE_ARQUIVO = 10 * 1024 * 1024  # .xlsx enviado
LIMITE_DESCOMPACTADO = 80 * 1024 * 1024  # soma do conteúdo do zip
LIMITE_LINHAS = 20_000
_ENTIDADE = re.compile(rb"<!\s*(DOCTYPE|ENTITY)", re.IGNORECASE)
_EMAIL = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")

CARROS = {
    "fiat", "chevrolet", "volkswagen", "vw", "ford", "toyota", "renault", "hyundai", "jeep",
    "nissan", "peugeot", "citroen", "mitsubishi", "kia", "chery", "caoa", "byd", "gm",
}  # fmt: skip
CARROS_HONDA = {"civic", "fit", "city", "hr-v", "hrv", "wr-v", "wrv", "cr-v", "crv", "accord"}


class ErroPlanilha(ValueError):
    """Arquivo que não dá para ler: a mensagem vai pronta para a tela."""


def _sem_acento(texto: str) -> str:
    return "".join(
        c for c in unicodedata.normalize("NFKD", texto) if not unicodedata.combining(c)
    ).lower()


def chave_nome(nome: str) -> str:
    """Nome para comparar: sem acento, sem diferença de maiúscula e de espaços."""
    return " ".join(_sem_acento(nome).split())


def _texto(valor) -> str:
    if valor is None:
        return ""
    if isinstance(valor, float) and valor.is_integer():
        valor = int(valor)
    return " ".join(str(valor).split())


def _data(valor) -> date | None:
    if isinstance(valor, datetime):
        return valor.date()
    if isinstance(valor, date):
        return valor
    texto = _texto(valor)
    m = re.fullmatch(r"(\d{1,2})/(\d{1,2})/(\d{4})", texto)
    if not m:
        return None
    try:
        return date(int(m.group(3)), int(m.group(2)), int(m.group(1)))
    except ValueError:
        return None


def _ou_none(funcao, valor: str) -> str | None:
    if not valor:
        return None
    try:
        return funcao(valor)
    except ValueError:
        return None


# ---------- Leitura dos arquivos


@dataclass
class LinhaCliente:
    nome: str
    documento: str | None  # válido e normalizado; None se vazio ou inválido
    documento_invalido: bool
    campos: dict  # o que vai para o cadastro (só o que veio preenchido e válido)


@dataclass
class LinhaVeiculo:
    placa: str | None  # só vendido pode vir sem placa ("Sem placa" no BNDV)
    veiculo: str
    situacao: str  # "vendido", "em_estoque", "em_compra"
    data_entrada: date | None
    data_venda: date | None
    comprador: str


@dataclass
class Planilhas:
    abas: list[str] = field(default_factory=list)
    clientes: list[LinhaCliente] = field(default_factory=list)
    veiculos: list[LinhaVeiculo] = field(default_factory=list)
    avisos: list[str] = field(default_factory=list)


def _conferir_zip(conteudo: bytes, nome: str) -> None:
    if len(conteudo) > LIMITE_ARQUIVO:
        raise ErroPlanilha(f"{nome}: arquivo grande demais (máximo de 10 MB).")
    try:
        with zipfile.ZipFile(BytesIO(conteudo)) as zf:
            infos = zf.infolist()
            if sum(i.file_size for i in infos) > LIMITE_DESCOMPACTADO:
                raise ErroPlanilha(f"{nome}: conteúdo grande demais para uma planilha.")
            for info in infos:
                if info.filename.endswith((".xml", ".rels")):
                    with zf.open(info) as membro:
                        if _ENTIDADE.search(membro.read(LIMITE_DESCOMPACTADO)):
                            raise ErroPlanilha(f"{nome}: a planilha tem conteúdo não aceito.")
    except (zipfile.BadZipFile, EOFError, NotImplementedError, RuntimeError) as exc:
        raise ErroPlanilha(f"{nome}: não é uma planilha .xlsx. Exporte do BNDV em Excel.") from exc


def _cabecalho(linha) -> dict[str, int]:
    return {chave_nome(_texto(c)): i for i, c in enumerate(linha) if _texto(c)}


def _cliente(linha, col: dict[str, int], avisos: list[str]) -> LinhaCliente | None:
    def v(nome: str) -> str:
        i = col.get(nome)
        return _texto(linha[i]) if i is not None and i < len(linha) else ""

    nome = v("razao social") or v("nome fantasia")
    if not nome:
        return None
    bruto = v("cpf/cnpj")
    documento = _ou_none(normalizar_cpf_cnpj, bruto)
    fones = []
    for coluna in ("celular", "telefone comercial", "telefone residencial"):
        fone = _ou_none(normalizar_telefone, v(coluna))
        if fone and fone not in fones:
            fones.append(fone)
    email = v("email").lower()
    nascimento = _data(linha[col["data de nascimento"]]) if "data de nascimento" in col else None
    campos = {
        "telefone": fones[0] if fones else None,
        "telefone2": fones[1] if len(fones) > 1 else None,
        "email": email if _EMAIL.match(email) and len(email) <= 255 else None,
        "rg": v("rg/ie")[:20] or None,
        "data_nascimento": nascimento if nascimento and nascimento < date.today() else None,
        "como_conheceu": v("como conheceu a loja?").capitalize()[:60] or None,
        "logradouro": v("endereco")[:160] or None,
        "numero": v("numero")[:20] or None,
        "complemento": v("complemento")[:80] or None,
        "bairro": v("bairro")[:80] or None,
        "cep": _ou_none(normalizar_cep, v("cep")),
        "cidade": v("cidade")[:80] or None,
        "uf": _ou_none(normalizar_uf, v("uf")),
    }
    return LinhaCliente(
        nome=nome[:160],
        documento=documento,
        documento_invalido=bool(bruto) and documento is None,
        campos={k: valor for k, valor in campos.items() if valor},
    )


_SITUACOES = {"vendido": "vendido", "em estoque": "em_estoque", "em compra": "em_compra"}


def _veiculo(linha, col: dict[str, int]) -> LinhaVeiculo | None:
    def v(nome: str):
        i = col.get(nome)
        return linha[i] if i is not None and i < len(linha) else None

    placa = _ou_none(normalizar_placa, _texto(v("placa")))
    situacao = _SITUACOES.get(chave_nome(_texto(v("situacao"))))
    if situacao is None or (placa is None and situacao != "vendido"):
        return None
    return LinhaVeiculo(
        placa=placa,
        veiculo=_texto(v("veiculo"))[:160] or "Veículo",
        situacao=situacao,
        data_entrada=_data(v("data de cadastro")),
        data_venda=_data(v("data da venda")),
        comprador=_texto(v("comprador"))[:160],
    )


def ler(arquivos: list[tuple[str, bytes]]) -> Planilhas:
    """Lê os arquivos enviados e junta as abas reconhecidas."""
    lidas = Planilhas()
    for nome, conteudo in arquivos:
        _conferir_zip(conteudo, nome)
        try:
            livro = openpyxl.load_workbook(BytesIO(conteudo), read_only=True, data_only=True)
        except Exception as exc:  # openpyxl levanta vários tipos para arquivo estragado
            raise ErroPlanilha(f"{nome}: não deu para abrir a planilha.") from exc
        try:
            for aba in livro.worksheets:
                linhas = aba.iter_rows(values_only=True)
                primeira = next(linhas, None)
                if primeira is None:
                    continue
                col = _cabecalho(primeira)
                if {"razao social", "cpf/cnpj"} <= col.keys():
                    tipo = "clientes"
                elif {"placa", "veiculo", "situacao"} <= col.keys():
                    tipo = "veiculos"
                else:
                    continue
                total = ignoradas = 0
                for linha in linhas:
                    if total >= LIMITE_LINHAS:
                        raise ErroPlanilha(f"{nome}: linhas demais na aba {aba.title}.")
                    if not any(_texto(c) for c in linha):
                        continue
                    total += 1
                    if tipo == "clientes":
                        item = _cliente(linha, col, lidas.avisos)
                        if item:
                            lidas.clientes.append(item)
                    else:
                        item = _veiculo(linha, col)
                        if item:
                            lidas.veiculos.append(item)
                    ignoradas += item is None
                rotulo = "Clientes" if tipo == "clientes" else "Veículos"
                lidas.abas.append(f"{rotulo} ({total}) — {nome}")
                if ignoradas:
                    lidas.avisos.append(
                        f"{ignoradas} linha(s) de {rotulo.lower()} em {nome} ficaram de fora "
                        "(sem nome, placa inválida ou situação desconhecida)."
                    )
        finally:
            livro.close()
    if not lidas.abas:
        raise ErroPlanilha(
            "Nenhuma aba do BNDV encontrada. Envie a planilha de clientes (com Razão Social e "
            "CPF/CNPJ) e/ou a de veículos (com Placa, Veículo e Situação)."
        )
    return lidas


# ---------- Descrição do BNDV → marca, modelo e tipo (para cadastrar como novo)


def separar_descricao(descricao: str) -> tuple[TipoVeiculo, str, str]:
    """ "Honda POP POP 110I" → (moto, "Honda", "POP 110I"). O BNDV escreve marca + modelo +
    versão, e a versão costuma repetir o modelo: fica a versão, até a primeira barra."""
    partes = descricao.split()
    if not partes:
        return TipoVeiculo.moto, "Não informada", "Não informado"
    marca, resto = partes[0], " ".join(partes[1:]).split("/")[0].split()
    # o maior começo que se repete logo em seguida ("CG 150 FAN CG 150 FAN ESDI")
    for tamanho in range(len(resto) // 2, 0, -1):
        if [p.lower() for p in resto[:tamanho]] == [
            p.lower() for p in resto[tamanho : 2 * tamanho]
        ]:
            resto = resto[tamanho:]
            break
    modelo = " ".join(resto) or "Não informado"
    chave = _sem_acento(marca)
    palavras = {_sem_acento(p) for p in resto}
    carro = chave in CARROS or (chave == "honda" and palavras & CARROS_HONDA)
    return (TipoVeiculo.carro if carro else TipoVeiculo.moto), marca.capitalize(), modelo[:80]


def _palavras(texto: str) -> set[str]:
    return {p for p in re.split(r"[^a-z0-9]+", _sem_acento(texto)) if len(p) >= 2}


def sugerir(item: EstoqueBndv, candidatos: list[Veiculo]) -> int | None:
    """Veículo do sistema (sem placa) que mais parece o do BNDV: mesma marca e o máximo de
    palavras do modelo em comum. Só sugere; quem decide é a pessoa."""
    _, marca, modelo = separar_descricao(item.veiculo)
    alvo = _palavras(modelo)
    melhor, pontos = None, 0
    for v in candidatos:
        if _sem_acento(v.marca) != _sem_acento(marca):
            continue
        comuns = len(alvo & _palavras(v.modelo))
        if comuns > pontos:
            melhor, pontos = v.id, comuns
    return melhor


# ---------- Importação


def _clientes_por_nome(db: Session) -> dict[str, list[Cliente]]:
    por_nome: dict[str, list[Cliente]] = {}
    for c in db.scalars(select(Cliente)):
        por_nome.setdefault(chave_nome(c.nome), []).append(c)
    return por_nome


def _completar(cliente: Cliente, linha: LinhaCliente, gravar: bool) -> bool:
    """Preenche só o que está vazio no cliente. Devolve se havia algo a preencher."""
    faltando = {k: v for k, v in linha.campos.items() if getattr(cliente, k) in (None, "")}
    if gravar:
        for campo, valor in faltando.items():
            setattr(cliente, campo, valor)
    return bool(faltando)


def importar(
    db: Session, planilhas: Planilhas, usuario: Usuario, *, gravar: bool
) -> schemas.BndvResumo:
    """Prévia (`gravar=False`, nada muda) ou importação. A mesma conta nos dois casos."""
    db.info["usuario"] = usuario  # autor no Histórico
    avisos = list(planilhas.avisos)
    resumo = dict.fromkeys(
        (
            "clientes_novos", "clientes_completados", "clientes_iguais",
            "clientes_sem_documento", "compras_novas", "compras_ja_importadas",
            "compras_sem_cliente", "estoque_para_conferir", "estoque_ja_no_sistema",
            "estoque_ja_importado",
        ),
        0,
    )  # fmt: skip

    # --- Clientes
    por_documento = {
        c.cpf_cnpj: c for c in db.scalars(select(Cliente).where(Cliente.cpf_cnpj.is_not(None)))
    }
    por_nome = _clientes_por_nome(db)
    vistos: set[str] = set()
    for linha in planilhas.clientes:
        if linha.documento:
            if linha.documento in vistos:
                continue  # repetido na planilha
            vistos.add(linha.documento)
            existente = por_documento.get(linha.documento)
            if existente is None:
                # entrou sem documento por outro caminho (Asaas, venda): o mesmo nome, um só
                mesmos = [c for c in por_nome.get(chave_nome(linha.nome), []) if not c.cpf_cnpj]
                if len(mesmos) == 1:
                    existente = mesmos[0]
                    resumo["clientes_completados"] += 1
                    if gravar:
                        existente.cpf_cnpj = linha.documento
                    por_documento[linha.documento] = existente
                    _completar(existente, linha, gravar)
                    continue
        else:
            resumo["clientes_sem_documento"] += 1
            # sem documento: só o mesmo nome, entre os que também não têm documento
            mesmos = [c for c in por_nome.get(chave_nome(linha.nome), []) if not c.cpf_cnpj]
            existente = mesmos[0] if len(mesmos) == 1 else None
        if existente is None:
            resumo["clientes_novos"] += 1
            # na prévia o cliente novo não vai para o banco, mas conta para achar o comprador
            novo = Cliente(nome=linha.nome, cpf_cnpj=linha.documento, **linha.campos)
            if gravar:
                db.add(novo)
            por_nome.setdefault(chave_nome(novo.nome), []).append(novo)
            if linha.documento:
                por_documento[linha.documento] = novo
            continue
        if _completar(existente, linha, gravar):
            resumo["clientes_completados"] += 1
        else:
            resumo["clientes_iguais"] += 1
    if gravar:
        db.flush()

    # --- Histórico de compras (vendidos). A mesma compra: placa + data da venda; sem placa,
    # veículo + comprador + data.
    def chave(placa, dia, veiculo, comprador):
        return (placa, dia) if placa else (None, dia, chave_nome(veiculo), chave_nome(comprador))

    ja = {
        chave(*linha)
        for linha in db.execute(
            select(
                CompraAnterior.placa,
                CompraAnterior.data_venda,
                CompraAnterior.veiculo,
                CompraAnterior.comprador,
            ).where(CompraAnterior.origem == ORIGEM)
        )
    }
    sem_data = 0
    for v in planilhas.veiculos:
        if v.situacao != "vendido":
            continue
        if v.data_venda is None:
            sem_data += 1
            continue
        comprador = v.comprador or "Não informado"
        if chave(v.placa, v.data_venda, v.veiculo, comprador) in ja:
            resumo["compras_ja_importadas"] += 1
            continue
        ja.add(chave(v.placa, v.data_venda, v.veiculo, comprador))
        resumo["compras_novas"] += 1
        candidatos = por_nome.get(chave_nome(v.comprador), []) if v.comprador else []
        cliente = candidatos[0] if len(candidatos) == 1 else None
        if cliente is None:
            resumo["compras_sem_cliente"] += 1
        if gravar:
            db.add(
                CompraAnterior(
                    origem=ORIGEM,
                    cliente_id=cliente.id if cliente else None,
                    comprador=comprador,
                    placa=v.placa,
                    veiculo=v.veiculo,
                    data_entrada=v.data_entrada,
                    data_venda=v.data_venda,
                    importado_por_id=usuario.id,
                )
            )
    if sem_data:
        avisos.append(f"{sem_data} veículo(s) vendido(s) sem data da venda ficaram de fora.")

    # --- Estoque para conferir
    no_sistema = {
        placa: vid
        for placa, vid in db.execute(
            select(Veiculo.placa, Veiculo.id).where(Veiculo.placa.is_not(None))
        )
    }
    importados = set(db.scalars(select(EstoqueBndv.placa)))
    for v in planilhas.veiculos:
        if v.situacao == "vendido":
            continue
        if v.placa in importados:
            resumo["estoque_ja_importado"] += 1
            continue
        importados.add(v.placa)
        veiculo_id = no_sistema.get(v.placa)
        if veiculo_id is not None:
            resumo["estoque_ja_no_sistema"] += 1
        else:
            resumo["estoque_para_conferir"] += 1
        if gravar:
            db.add(
                EstoqueBndv(
                    placa=v.placa,
                    veiculo=v.veiculo,
                    em_compra=v.situacao == "em_compra",
                    data_entrada=v.data_entrada,
                    decisao=(
                        DecisaoEstoqueBndv.ligado if veiculo_id else DecisaoEstoqueBndv.pendente
                    ),
                    veiculo_id=veiculo_id,
                    decidido_por_id=usuario.id if veiculo_id else None,
                    decidido_em=datetime.now(UTC) if veiculo_id else None,
                )
            )

    ligadas = 0
    if gravar:
        db.flush()
        from app import cruzamento  # aqui: o cruzamento usa este módulo

        ligadas = cruzamento.cruzar(db)
        db.commit()
    # quantas compras ganharam o carnê do Asaas: só para quem vê as vendas importadas
    if not pode(usuario, P.asaas_importadas):
        ligadas = 0
    return schemas.BndvResumo(
        abas=planilhas.abas, avisos=avisos, gravado=gravar, compras_ligadas_asaas=ligadas, **resumo
    )


def candidatos(db: Session) -> list[Veiculo]:
    """Veículos do estoque do sistema que ainda não têm placa (podem ser os do BNDV)."""
    return list(
        db.scalars(
            select(Veiculo)
            .where(
                Veiculo.placa.is_(None),
                Veiculo.importado.is_(False),
                Veiculo.situacao.in_(SITUACOES_EM_ESTOQUE),
            )
            .order_by(Veiculo.marca, Veiculo.modelo, Veiculo.id)
        )
    )


def busca_por_placa(termo: str) -> str | None:
    """Placa completa digitada na busca de clientes (para achar quem comprou pelo BNDV)."""
    texto = re.sub(r"[^A-Za-z0-9]", "", termo).upper()
    return texto if len(texto) == 7 and so_digitos(texto[3]) else None
