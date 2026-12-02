"""Importa o texto de um modelo de documento do Word (.docx) ou de um arquivo de texto (.txt).

O advogado da loja manda o modelo em Word; a loja importa aqui sem depender de ninguém. Sem
dependência nova: o .docx é um zip com XML (WordprocessingML), lido com `zipfile` e
`xml.etree` da biblioteca padrão.

O que entra: parágrafos (um por linha), quebras de linha, tabulação, **negrito** (do trecho ou
do estilo), numeração automática (vira texto: "1.", "a)", "CLÁUSULA 1ª"), tabelas (cada célula
vira linhas, uma depois da outra) e alterações controladas já aceitas. O que não entra (e a
importação avisa): imagens e caixas de texto, cabeçalho e rodapé, comentários.

Segurança (o arquivo vem de fora):
- tamanho máximo do arquivo e de cada XML descompactado (lido em pedaços até o limite: um
  "zip bomb" é recusado sem encher a memória);
- XML com DOCTYPE/ENTITY é recusado antes do parser (nada de entidade externa nem expansão);
  o XML tem de estar em UTF-8 (o filtro lê os bytes como UTF-8: outra codificação, como
  UTF-16 sem BOM, passaria por ele sem ser vista);
- números lidos do XML (início da numeração, nível da lista) só valem numa faixa pequena: um
  "w:start" de 2 bilhões não vira um rótulo de milhões de letras.
- o que não for zip de .docx (.doc antigo, PDF, .odt, arquivo corrompido) é recusado com a
  explicação de como salvar do jeito certo.
"""

from __future__ import annotations

import re
import zipfile
import zlib
from dataclasses import dataclass, field
from io import BytesIO
from xml.etree import ElementTree as ET

TAMANHO_MAXIMO = 10 * 1024 * 1024  # arquivo enviado (.docx com imagens pode ser grande)
XML_MAXIMO = 15 * 1024 * 1024  # word/document.xml descompactado
XML_AUXILIAR_MAXIMO = 5 * 1024 * 1024  # styles.xml e numbering.xml descompactados
TEXTO_MAXIMO = 100_000  # caracteres do modelo (o mesmo limite do editor)
TXT_MAXIMO = 1024 * 1024

_MC = "{http://schemas.openxmlformats.org/markup-compatibility/2006}"
_ENTIDADE = re.compile(rb"<!\s*(DOCTYPE|ENTITY)", re.IGNORECASE)
_CODIFICACAO = re.compile(rb"""^\s*<\?xml[^>]*\bencoding\s*=\s*["']([^"']+)["']""")

# Numeração automática: início aceito (fora disso, começa em 1), maior número formatado em
# letra ou romano (acima, sai em algarismos) e tamanho máximo do rótulo ("CLÁUSULA 12ª –").
INICIO_MAXIMO = 9999
NUMERO_MAXIMO = 9999
ROTULO_MAXIMO = 40
NIVEL_MAXIMO = 8  # o Word usa os níveis 0 a 8


class ErroImportacao(ValueError):
    """Arquivo recusado; a mensagem vai para a tela."""


class GrandeDemais(ErroImportacao):
    """Arquivo, XML descompactado ou texto acima do limite."""


@dataclass
class Importado:
    texto: str
    origem: str  # word | texto
    avisos: list[str] = field(default_factory=list)


def _mb(n: int) -> str:
    return f"{n // (1024 * 1024)} MB"


# ---------- entrada


def importar(dados: bytes, nome_arquivo: str | None) -> Importado:
    """Lê o arquivo enviado (.docx ou .txt) e devolve o texto no formato dos modelos."""
    if not dados:
        raise ErroImportacao("O arquivo está vazio.")
    if len(dados) > TAMANHO_MAXIMO:
        raise GrandeDemais(
            f"Arquivo grande demais (máximo {_mb(TAMANHO_MAXIMO)}). Se o Word tem imagens, "
            "salve uma cópia sem elas e importe de novo."
        )
    nome = (nome_arquivo or "").lower()
    if dados.startswith(b"\xd0\xcf\x11\xe0"):
        raise ErroImportacao(
            "Este é um arquivo .doc antigo do Word. Abra no Word, use “Salvar como” e escolha "
            "“Documento do Word (.docx)”; depois importe o .docx."
        )
    if dados.startswith(b"%PDF"):
        raise ErroImportacao(
            "PDF não dá para importar como modelo: peça ao advogado o arquivo do Word (.docx) "
            "ou copie o texto e cole no editor."
        )
    if dados.startswith(b"PK"):
        return _importar_docx(dados)
    if nome.endswith((".docx", ".doc", ".odt", ".pdf")):
        raise ErroImportacao(
            "O arquivo não é um .docx válido (pode estar corrompido). Abra no Word e salve de "
            "novo como “Documento do Word (.docx)”."
        )
    return _importar_txt(dados)


def _importar_txt(dados: bytes) -> Importado:
    if len(dados) > TXT_MAXIMO:
        raise GrandeDemais(f"Arquivo de texto grande demais (máximo {_mb(TXT_MAXIMO)}).")
    if b"\x00" in dados:
        raise ErroImportacao(
            "O arquivo não é de texto. Importe o .docx do Word ou um .txt (texto puro)."
        )
    try:
        texto = dados.decode("utf-8-sig")
    except UnicodeDecodeError:
        texto = dados.decode("cp1252", errors="replace")  # Bloco de Notas antigo do Windows
    texto = texto.replace("\r\n", "\n").replace("\r", "\n")
    return Importado(_finalizar(texto), origem="texto")


# ---------- .docx


def _ler(zf: zipfile.ZipFile, nome: str, limite: int) -> bytes | None:
    """Conteúdo descompactado de um membro do zip, sem passar de `limite` (não confia no
    tamanho declarado: lê no máximo limite + 1 bytes)."""
    try:
        info = zf.getinfo(nome)
    except KeyError:
        return None
    if info.file_size > limite:
        raise GrandeDemais(
            f"O conteúdo do .docx é grande demais (o texto passa de {_mb(limite)} "
            "descompactado). Confira se é mesmo o modelo do contrato."
        )
    with zf.open(info) as arquivo:
        conteudo = arquivo.read(limite + 1)
    if len(conteudo) > limite:
        raise GrandeDemais(
            f"O conteúdo do .docx é grande demais (o texto passa de {_mb(limite)} "
            "descompactado). Confira se é mesmo o modelo do contrato."
        )
    return conteudo


def _xml(conteudo: bytes) -> ET.Element:
    # Só UTF-8 (com ou sem BOM): é o que o Word grava, e é como o filtro abaixo lê os bytes.
    inicio = conteudo[:200]
    declarada = _CODIFICACAO.match(inicio.removeprefix(b"\xef\xbb\xbf"))
    codificacao = declarada.group(1).lower().replace(b"_", b"-") if declarada else b"utf-8"
    if (
        b"\x00" in inicio
        or conteudo.startswith((b"\xff\xfe", b"\xfe\xff"))
        or codificacao not in (b"utf-8", b"utf8")
    ):
        raise ErroImportacao("Codificação do .docx não suportada. Salve de novo pelo Word.")
    if _ENTIDADE.search(conteudo):
        raise ErroImportacao(
            "O .docx tem uma estrutura que o sistema não aceita (declaração de entidade no "
            "XML). Abra no Word, salve de novo como .docx e importe outra vez."
        )
    try:
        return ET.fromstring(conteudo)
    except ET.ParseError as exc:
        raise ErroImportacao(
            "O .docx está corrompido (XML inválido). Abra no Word e salve de novo."
        ) from exc


def _importar_docx(dados: bytes) -> Importado:
    try:
        with zipfile.ZipFile(BytesIO(dados)) as zf:
            nomes = set(zf.namelist())
            if "word/document.xml" not in nomes:
                if "mimetype" in nomes or "content.xml" in nomes:
                    raise ErroImportacao(
                        "Este arquivo é do LibreOffice/OpenOffice (.odt). Salve como “Documento "
                        "do Word (.docx)” e importe o .docx."
                    )
                raise ErroImportacao(
                    "O arquivo não é um documento do Word (.docx): falta o texto do documento "
                    "dentro dele."
                )
            documento = _ler(zf, "word/document.xml", XML_MAXIMO)
            estilos = _ler(zf, "word/styles.xml", XML_AUXILIAR_MAXIMO)
            numeracao = _ler(zf, "word/numbering.xml", XML_AUXILIAR_MAXIMO)
    except ErroImportacao:
        raise
    except (zipfile.BadZipFile, zlib.error, EOFError, NotImplementedError, RuntimeError) as exc:
        # RuntimeError: zip com senha; NotImplementedError: compressão desconhecida
        raise ErroImportacao(
            "Não foi possível abrir o .docx (arquivo corrompido ou protegido por senha). Abra "
            "no Word, tire a senha se houver e salve de novo."
        ) from exc
    assert documento is not None
    leitor = _Leitor(
        _xml(documento),
        _xml(estilos) if estilos else None,
        _xml(numeracao) if numeracao else None,
    )
    linhas = _espaco_para_assinar(leitor.ler())
    avisos = leitor.avisos()
    if any(n.startswith(("word/header", "word/footer")) for n in nomes):
        avisos.append(
            "Cabeçalho e rodapé do Word não entram (o papel timbrado sai da impressão da loja)."
        )
    if "word/comments.xml" in nomes:
        avisos.append("Comentários do Word não entram.")
    return Importado(_finalizar("\n".join(linhas)), origem="word", avisos=avisos)


# ---------- leitura do WordprocessingML

_ROMANOS = (
    (1000, "m"),
    (900, "cm"),
    (500, "d"),
    (400, "cd"),
    (100, "c"),
    (90, "xc"),
    (50, "l"),
    (40, "xl"),
    (10, "x"),
    (9, "ix"),
    (5, "v"),
    (4, "iv"),
    (1, "i"),
)


def _inteiro(valor: str | None, padrao: int, minimo: int, maximo: int) -> int:
    """Número lido do XML; inválido ou fora da faixa vale `padrao` (arquivo malformado não
    derruba a importação nem monta rótulo gigante)."""
    try:
        n = int(valor) if valor is not None else padrao
    except ValueError:
        return padrao
    return n if minimo <= n <= maximo else padrao


def _romano(n: int) -> str:
    if not 0 < n <= NUMERO_MAXIMO:
        return str(n)
    saida = ""
    for valor, letra in _ROMANOS:
        while n >= valor:
            saida += letra
            n -= valor
    return saida


def _letra(n: int) -> str:
    # Word: a…z, depois aa…zz (acima de "zzz", algarismos: um número enorme não vira uma
    # string enorme)
    n = max(n, 1)
    if n > 26 * 3:
        return str(n)
    return chr(ord("a") + (n - 1) % 26) * ((n - 1) // 26 + 1)


def _formatar_numero(n: int, formato: str) -> str:
    if formato == "lowerLetter":
        return _letra(n)
    if formato == "upperLetter":
        return _letra(n).upper()
    if formato == "lowerRoman":
        return _romano(n)
    if formato == "upperRoman":
        return _romano(n).upper()
    if formato == "decimalZero":
        return f"{n:02d}"
    if formato == "ordinal":
        return f"{n}º"
    if formato == "none":
        return ""
    return str(n)


@dataclass
class _Nivel:
    inicio: int = 1
    formato: str = "decimal"
    texto: str = "%1."
    sufixo: str = "tab"


class _Leitor:
    def __init__(
        self, documento: ET.Element, estilos: ET.Element | None, numeracao: ET.Element | None
    ):
        # O namespace vem da raiz (Word "transitional" ou "strict").
        ns = documento.tag[1:].split("}")[0] if documento.tag.startswith("{") else ""
        self.w = f"{{{ns}}}" if ns else ""
        self.documento = documento
        self._estilos_negrito: dict[str, bool] = {}
        self._estilos_numeracao: dict[str, tuple[str, int]] = {}
        self._carregar_estilos(estilos)
        self._niveis: dict[str, dict[int, _Nivel]] = {}  # abstractNumId → níveis
        self._num_abstrato: dict[str, str] = {}  # numId → abstractNumId
        self._reinicio: dict[str, dict[int, int]] = {}  # numId → nível → início
        self._carregar_numeracao(numeracao)
        self._contadores: dict[str, dict[int, int]] = {}
        self._num_vistos: set[str] = set()
        self.usou_numeracao = False
        self._ultimo_numerado = False
        self.usou_tabela = False
        self.ignorou_desenho = False
        self.tinha_revisao = False

    # --- atributos

    def _val(self, elemento: ET.Element | None) -> str | None:
        if elemento is None:
            return None
        return elemento.get(f"{self.w}val")

    def _ligado(self, elemento: ET.Element | None) -> bool | None:
        """<w:b/> ligado; <w:b w:val="0"/> desligado; ausente: None."""
        if elemento is None:
            return None
        return (self._val(elemento) or "true").lower() not in ("0", "false", "off", "none")

    # --- estilos e numeração

    def _carregar_estilos(self, raiz: ET.Element | None) -> None:
        if raiz is None:
            return
        w = self.w
        base: dict[str, str] = {}
        negrito: dict[str, bool | None] = {}
        numeracao: dict[str, tuple[str, int]] = {}
        for estilo in raiz.iter(f"{w}style"):
            sid = estilo.get(f"{w}styleId")
            if not sid:
                continue
            pai = self._val(estilo.find(f"{w}basedOn"))
            if pai:
                base[sid] = pai
            rpr = estilo.find(f"{w}rPr")
            negrito[sid] = self._ligado(rpr.find(f"{w}b")) if rpr is not None else None
            ppr = estilo.find(f"{w}pPr")
            num = ppr.find(f"{w}numPr") if ppr is not None else None
            if num is not None:
                num_id = self._val(num.find(f"{w}numId"))
                nivel = _inteiro(self._val(num.find(f"{w}ilvl")), 0, 0, NIVEL_MAXIMO)
                if num_id:
                    numeracao[sid] = (num_id, nivel)

        def resolver(sid: str, vistos: set[str]) -> bool:
            if sid in vistos:
                return False
            vistos.add(sid)
            if negrito.get(sid) is not None:
                return bool(negrito[sid])
            return resolver(base[sid], vistos) if sid in base else False

        self._estilos_negrito = {sid: resolver(sid, set()) for sid in negrito}
        self._estilos_numeracao = numeracao

    def _carregar_numeracao(self, raiz: ET.Element | None) -> None:
        if raiz is None:
            return
        w = self.w
        for abstrato in raiz.iter(f"{w}abstractNum"):
            aid = abstrato.get(f"{w}abstractNumId")
            if aid is None:
                continue
            niveis: dict[int, _Nivel] = {}
            for lvl in abstrato.iter(f"{w}lvl"):
                i = _inteiro(lvl.get(f"{w}ilvl"), -1, 0, NIVEL_MAXIMO)
                if i < 0:
                    continue
                niveis[i] = _Nivel(
                    inicio=_inteiro(self._val(lvl.find(f"{w}start")), 1, 0, INICIO_MAXIMO),
                    formato=self._val(lvl.find(f"{w}numFmt")) or "decimal",
                    texto=self._val(lvl.find(f"{w}lvlText")) or "",
                    sufixo=self._val(lvl.find(f"{w}suff")) or "tab",
                )
            self._niveis[aid] = niveis
        for num in raiz.iter(f"{w}num"):
            nid = num.get(f"{w}numId")
            aid = self._val(num.find(f"{w}abstractNumId"))
            if nid is None or aid is None:
                continue
            self._num_abstrato[nid] = aid
            for override in num.iter(f"{w}lvlOverride"):
                inicio = self._val(override.find(f"{w}startOverride"))
                nivel = _inteiro(override.get(f"{w}ilvl"), -1, 0, NIVEL_MAXIMO)
                if inicio is not None and nivel >= 0:
                    self._reinicio.setdefault(nid, {})[nivel] = _inteiro(
                        inicio, 1, 0, INICIO_MAXIMO
                    )

    def _rotulo(self, num_id: str, nivel: int) -> str:
        """O texto da numeração automática deste parágrafo ("3.", "b)", "CLÁUSULA 2ª –")."""
        aid = self._num_abstrato.get(num_id)
        if aid is None or num_id == "0":
            return ""
        niveis = self._niveis.get(aid, {})
        definicao = niveis.get(nivel)
        if definicao is None:
            return ""
        contadores = self._contadores.setdefault(aid, {})
        if num_id not in self._num_vistos:
            self._num_vistos.add(num_id)
            for i, inicio in self._reinicio.get(num_id, {}).items():
                contadores[i] = inicio - 1
        contadores[nivel] = contadores.get(nivel, definicao.inicio - 1) + 1
        for i in list(contadores):
            if i > nivel:
                del contadores[i]
        if definicao.formato == "bullet":
            rotulo = "•"
        else:

            def trocar(m: re.Match[str]) -> str:
                i = int(m.group(1)) - 1
                d = niveis.get(i, _Nivel())
                n = contadores.get(i, d.inicio)
                return _formatar_numero(n, d.formato)

            rotulo = re.sub(r"%(\d)", trocar, definicao.texto[:ROTULO_MAXIMO])
        rotulo = rotulo[:ROTULO_MAXIMO]
        if not rotulo.strip():
            return ""
        self.usou_numeracao = True
        return rotulo + ("" if definicao.sufixo == "nothing" else " ")

    # --- corpo

    def ler(self) -> list[str]:
        corpo = self.documento.find(f"{self.w}body")
        if corpo is None:
            raise ErroImportacao("O .docx não tem corpo de texto.")
        itens: list[_Item] = []
        self._bloco(corpo, itens)
        return _juntar(itens, espacar=_espacar(itens))

    def _bloco(self, elemento: ET.Element, itens: list[_Item]) -> None:
        """Parágrafos e tabelas de um bloco (o corpo ou uma célula), na ordem."""
        w = self.w
        for filho in elemento:
            tag = filho.tag
            if tag == f"{w}p":
                linhas_p = self._paragrafo(filho)
                itens.append(_Item(linhas_p, numerado=self._ultimo_numerado))
            elif tag == f"{w}tbl":
                self.usou_tabela = True
                itens.append(_Item(self._tabela(filho), tabela=True))
            elif tag in (f"{w}sdt", f"{w}sdtContent", f"{w}customXml", f"{w}ins", f"{w}moveTo"):
                self._bloco(filho, itens)
            elif tag in (f"{w}del", f"{w}moveFrom"):
                self.tinha_revisao = True

    def _filhos(self, elemento: ET.Element, tag: str):
        """Os filhos diretos `tag`, inclusive os que estão dentro de um controle de conteúdo
        (w:sdt/w:sdtContent) ou de w:customXml, comuns em formulário. Não desce em outra
        tabela: a tabela dentro de uma célula é lida pela célula."""
        w = self.w
        for filho in elemento:
            if filho.tag == tag:
                yield filho
            elif filho.tag in (f"{w}sdt", f"{w}sdtContent", f"{w}customXml"):
                yield from self._filhos(filho, tag)

    def _tabela(self, tabela: ET.Element) -> list[str]:
        """Cada linha da tabela: células de uma linha só ficam lado a lado, separadas por
        tabulação ("Placa\tABC-1D23"); com célula de várias linhas (assinatura com nome e
        CPF), uma célula depois da outra, com uma linha vazia entre elas."""
        w = self.w
        linhas: list[str] = []
        bloco_anterior = False  # a linha anterior da tabela tinha célula de várias linhas
        for linha_tabela in self._filhos(tabela, f"{w}tr"):
            celulas: list[list[str]] = []
            for celula in self._filhos(linha_tabela, f"{w}tc"):
                itens: list[_Item] = []
                self._bloco(celula, itens)
                conteudo = _juntar(itens, espacar=False)
                while conteudo and not conteudo[-1].strip():
                    conteudo.pop()
                while conteudo and not conteudo[0].strip():
                    conteudo.pop(0)
                celulas.append(conteudo)
            com_texto = [c for c in celulas if c]
            if not com_texto:
                continue
            if all(len(c) == 1 for c in com_texto):
                if linhas and bloco_anterior:
                    linhas.append("")
                linhas.append("\t".join(c[0] for c in com_texto))
                bloco_anterior = False
                continue
            for c in com_texto:
                if linhas:
                    linhas.append("")
                linhas.extend(c)
            bloco_anterior = True
        return linhas

    def _runs(self, elemento: ET.Element):
        w = self.w
        for filho in elemento:
            tag = filho.tag
            if tag == f"{w}r":
                yield filho
            elif tag in (f"{w}del", f"{w}moveFrom"):
                self.tinha_revisao = True  # texto apagado em alteração controlada: não entra
            elif tag in (f"{w}pPr", f"{w}rPr", f"{_MC}AlternateContent"):
                continue
            else:  # hyperlink, ins, sdt, smartTag, fldSimple, customXml, moveTo…
                if tag in (f"{w}ins", f"{w}moveTo"):
                    self.tinha_revisao = True
                yield from self._runs(filho)

    def _negrito_run(self, run: ET.Element, padrao: bool) -> bool:
        w = self.w
        rpr = run.find(f"{w}rPr")
        if rpr is not None:
            direto = self._ligado(rpr.find(f"{w}b"))
            if direto is not None:
                return direto
            estilo = self._val(rpr.find(f"{w}rStyle"))
            if estilo and self._estilos_negrito.get(estilo):
                return True
        return padrao

    def _texto_run(self, run: ET.Element) -> str:
        w = self.w
        partes: list[str] = []
        for filho in run:
            tag = filho.tag
            if tag == f"{w}t":
                partes.append(filho.text or "")
            elif tag == f"{w}tab":
                partes.append("\t")
            elif tag in (f"{w}br", f"{w}cr"):
                partes.append("\n")
            elif tag == f"{w}noBreakHyphen":
                partes.append("-")
            elif tag in (f"{w}drawing", f"{w}pict", f"{w}object", f"{_MC}AlternateContent"):
                self.ignorou_desenho = True
        return "".join(partes)

    def _paragrafo(self, p: ET.Element) -> list[str]:
        w = self.w
        ppr = p.find(f"{w}pPr")
        estilo = self._val(ppr.find(f"{w}pStyle")) if ppr is not None else None
        negrito_estilo = bool(estilo and self._estilos_negrito.get(estilo))
        pedacos: list[tuple[str, bool]] = []
        for run in self._runs(p):
            texto = self._texto_run(run)
            if texto:
                pedacos.append((texto, self._negrito_run(run, negrito_estilo)))
        # numeração automática (do parágrafo ou do estilo)
        num = ppr.find(f"{w}numPr") if ppr is not None else None
        numeracao: tuple[str, int] | None = None
        if num is not None:
            num_id = self._val(num.find(f"{w}numId"))
            if num_id:
                nivel = _inteiro(self._val(num.find(f"{w}ilvl")), 0, 0, NIVEL_MAXIMO)
                numeracao = (num_id, nivel)
        elif estilo and estilo in self._estilos_numeracao:
            numeracao = self._estilos_numeracao[estilo]
        self._ultimo_numerado = numeracao is not None
        if numeracao is not None and pedacos:
            rotulo = self._rotulo(*numeracao)
            if rotulo:
                pedacos.insert(0, (rotulo, pedacos[0][1]))
        return _linhas(pedacos)

    def avisos(self) -> list[str]:
        avisos = []
        if self.usou_numeracao:
            avisos.append(
                "A numeração automática do Word virou texto: confira os números das cláusulas."
            )
        if self.usou_tabela:
            avisos.append(
                "Tabelas viraram linhas de texto: células curtas lado a lado (separadas por "
                "tabulação), as de várias linhas uma depois da outra. Confira o bloco das "
                "assinaturas."
            )
        if self.ignorou_desenho:
            avisos.append("Imagens e caixas de texto do Word não entram (só o texto corrido).")
        if self.tinha_revisao:
            avisos.append(
                "O arquivo tinha alterações controladas: entrou o texto com as alterações "
                "aceitas. Confira com o advogado se era a versão final."
            )
        return avisos


@dataclass
class _Item:
    """Um parágrafo (as linhas dele) ou uma tabela inteira, de um bloco do documento."""

    linhas: list[str]
    numerado: bool = False
    tabela: bool = False


_SO_TRACO = re.compile(r"^[\s_]*_{5,}[\s_]*$")  # linha de assinatura ("______", "____\t____")


def _espacar(itens: list[_Item]) -> bool:
    """Documento sem nenhum parágrafo vazio (contando só os parágrafos fora das tabelas): o
    espaço entre os parágrafos vinha do estilo do Word ("espaçamento depois")."""
    paragrafos = [i.linhas for i in itens if not i.tabela]
    com_texto = [p for p in paragrafos if any(x.strip() for x in p)]
    return len(com_texto) >= 4 and len(com_texto) == len(paragrafos)


def _juntar(itens: list[_Item], *, espacar: bool) -> list[str]:
    """As linhas do bloco. Tabela tem sempre uma linha vazia antes e depois. Com `espacar`,
    cada parágrafo ganha uma linha vazia antes (o espaço do estilo do Word vira linha), menos
    entre itens seguidos de uma lista numerada e logo depois de uma linha de assinatura (o
    "VENDEDORA" embaixo do traço continua junto dele)."""
    saida: list[str] = []
    anterior: _Item | None = None
    for item in itens:
        if anterior is not None and saida:
            if item.tabela or anterior.tabela:
                separar = True
            elif espacar:
                ultima = next((x for x in reversed(anterior.linhas) if x.strip()), "")
                seguidos = item.numerado and anterior.numerado
                separar = not seguidos and not _SO_TRACO.match(ultima)
            else:
                separar = False
            if separar and saida[-1].strip():
                saida.append("")
        saida.extend(item.linhas)
        anterior = item
    return saida


def _espaco_para_assinar(linhas: list[str]) -> list[str]:
    """Pelo menos duas linhas vazias antes de cada linha de assinatura que vem depois de
    texto ("Teresina, ___ de ____ de 20___." colado no traço não deixa espaço para assinar)."""
    saida: list[str] = []
    for linha in linhas:
        if _SO_TRACO.match(linha):
            vazias = 0
            while vazias < len(saida) and not saida[-1 - vazias].strip():
                vazias += 1
            antes = saida[-1 - vazias] if vazias < len(saida) else None
            if antes is not None and not _SO_TRACO.match(antes):
                saida.extend([""] * max(0, 2 - vazias))
        saida.append(linha)
    return saida


# Título: a MESMA regra da impressão e do Word (apps/web/src/lib/modeloTexto.ts, TITULO): a
# linha inteira só de maiúsculas, espaço e ( ) / – — -, de 4 a 80 caracteres, sem número nem
# ponto. Mudou lá, mude aqui.
_TITULO = re.compile(r"^[A-ZÀ-Ý()/–—\- ]{4,80}$")
_DUAS_MAIUSCULAS = re.compile(r"[A-ZÀ-Ý]{2}")


def e_titulo(linha: str) -> bool:
    """A linha (sem os **) sai como título centralizado na impressão e no Word."""
    limpa = linha.strip()
    return bool(_TITULO.match(limpa) and _DUAS_MAIUSCULAS.search(limpa))


def _linhas(pedacos: list[tuple[str, bool]]) -> list[str]:
    """Pedaços (texto, negrito) de um parágrafo → linhas no formato do modelo. Quebra de
    linha dentro do parágrafo vira linha nova. Parágrafo todo em negrito que a impressão já
    mostra como título (`e_titulo`) fica sem os asteriscos; o resto do negrito fica `**…**`
    ("CLÁUSULA 1ª – DO OBJETO", "1. DO PREÇO": saem em negrito, como no Word)."""
    linhas: list[list[tuple[str, bool]]] = [[]]
    for texto, negrito in pedacos:
        for i, trecho in enumerate(texto.split("\n")):
            if i:
                linhas.append([])
            if not trecho:
                continue
            atual = linhas[-1]
            if atual and atual[-1][1] == negrito:
                atual[-1] = (atual[-1][0] + trecho, negrito)
            else:
                atual.append((trecho, negrito))
    saida = []
    for linha in linhas:
        visiveis = [(t, n) for t, n in linha if t.strip()]
        texto_puro = "".join(t for t, _ in linha)
        if visiveis and all(n for _, n in visiveis) and e_titulo(texto_puro):
            saida.append(texto_puro.rstrip())
            continue
        partes = []
        for texto, negrito in linha:
            miolo = texto.strip()
            if not negrito or not miolo:
                partes.append(texto)
                continue
            inicio = texto[: len(texto) - len(texto.lstrip())]
            fim = texto[len(texto.rstrip()) :]
            partes.append(f"{inicio}**{miolo}**{fim}")
        saida.append("".join(partes).rstrip())
    return saida


def _finalizar(texto: str) -> str:
    """Limpeza comum (.docx e .txt): espaços especiais, linhas vazias em excesso, tamanho."""
    texto = (
        texto.replace("­", "")  # hífen opcional
        .replace("‑", "-")
        .replace(" ", " ")
        .replace("​", "")
        .replace("﻿", "")
    )
    texto = re.sub(r"\t{2,}", "\t", texto)
    linhas = [linha.rstrip() for linha in texto.split("\n")]
    saida: list[str] = []
    vazias = 0
    for linha in linhas:
        if not linha.strip():
            vazias += 1
            if vazias > 2 or not saida:
                continue
            saida.append("")
            continue
        vazias = 0
        saida.append(linha)
    while saida and not saida[-1]:
        saida.pop()
    final = "\n".join(saida)
    if not final.strip():
        raise ErroImportacao("O arquivo não tem texto.")
    if len(final) > TEXTO_MAXIMO:
        raise GrandeDemais(
            f"O texto tem {len(final):,} caracteres; o máximo de um modelo é "
            f"{TEXTO_MAXIMO:,}.".replace(",", ".")
        )
    return final
