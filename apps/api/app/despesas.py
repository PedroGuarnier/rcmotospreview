"""Despesas da loja: categorias, recorrentes (geradas pelo agendador) e comprovantes privados.

Despesa da loja não é custo de veículo (que entra no lucro da venda) nem aporte (dinheiro do
dono). Entra no resultado do mês pela competência (`app/resultado.py`).
"""

import io
import re
import uuid
from calendar import monthrange
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from pathlib import Path

from fastapi import HTTPException, UploadFile, status
from PIL import Image, ImageOps, UnidentifiedImageError
from sqlalchemy import func, select
from sqlalchemy.orm import Session, selectinload

from app.config import obter_config
from app.models import CategoriaDespesa, Despesa, DespesaRecorrente

# Categorias criadas na primeira vez (o dono renomeia, cria outras e desativa as que não usa).
CATEGORIAS_PADRAO = [
    "Aluguel",
    "Salários",
    "Energia",
    "Água",
    "Internet e telefone",
    "Marketing",
    "Impostos e taxas",
    "Manutenção da loja",
    "Outras",
]

# Recorrente criada com início no passado gera no máximo este tanto de meses para trás.
MESES_RETROATIVOS = 12


# ---------- meses


def primeiro_dia(dia: date) -> date:
    return dia.replace(day=1)


def somar_meses(mes: date, quantidade: int) -> date:
    """Dia 1 do mês `quantidade` meses depois (ou antes) de `mes`."""
    total = mes.year * 12 + mes.month - 1 + quantidade
    return date(total // 12, total % 12 + 1, 1)


ANO_MIN, ANO_MAX = 2000, 2099  # fora disso as contas de mês (± meses) estouram o calendário


def mes_de(texto: str) -> date:
    """'AAAA-MM' → dia 1 do mês (422 se inválido ou fora de 2000–2099)."""
    try:
        ano, numero = (int(p) for p in texto.split("-"))
        mes = date(ano, numero, 1)
    except ValueError as exc:
        raise HTTPException(422, "Mês inválido. Use AAAA-MM.") from exc
    if not ANO_MIN <= mes.year <= ANO_MAX:
        raise HTTPException(422, f"Mês inválido: use um ano entre {ANO_MIN} e {ANO_MAX}.")
    return mes


def texto_mes(mes: date) -> str:
    return mes.strftime("%Y-%m")


def dia_no_mes(mes: date, dia: int) -> date:
    """Dia `dia` do mês; 31 (ou 29/30) em mês curto vira o último dia."""
    return date(mes.year, mes.month, min(dia, monthrange(mes.year, mes.month)[1]))


# ---------- categorias


def garantir_categorias(db: Session) -> None:
    """Cria as categorias padrão quando ainda não há nenhuma."""
    if db.scalar(select(CategoriaDespesa.id).limit(1)) is not None:
        return
    for ordem, nome in enumerate(CATEGORIAS_PADRAO):
        db.add(CategoriaDespesa(nome=nome, ordem=ordem))
    db.flush()


def obter_categoria(
    db: Session, categoria_id: int, *, para_lancar: bool = True
) -> CategoriaDespesa:
    categoria = db.get(CategoriaDespesa, categoria_id)
    if categoria is None:
        raise HTTPException(422, "Categoria não encontrada.")
    if para_lancar and not categoria.ativa:
        raise HTTPException(422, f'A categoria "{categoria.nome}" está desativada.')
    return categoria


# ---------- recorrentes


@dataclass
class Gerada:
    recorrente_id: int
    descricao: str
    competencia: date
    vencimento: date
    valor: Decimal


def proxima_competencia(recorrente: DespesaRecorrente) -> date | None:
    """Próxima competência que o agendador vai gerar (None = pausada ou encerrada)."""
    if not recorrente.ativa:
        return None
    proxima = somar_meses(recorrente.gerada_ate, 1) if recorrente.gerada_ate else recorrente.inicio
    proxima = max(proxima, recorrente.inicio)
    if recorrente.fim is not None and proxima > recorrente.fim:
        return None
    return proxima


def gerar_recorrentes(
    db: Session, hoje: date, *, recorrente_id: int | None = None, gravar: bool = True
) -> list[Gerada]:
    """Gera a despesa de cada competência que já começou (até o mês de `hoje`), uma vez só.

    Idempotente: `gerada_ate` marca até onde foi gerado (apagar a despesa gerada não a faz
    voltar) e a chave única (recorrente, competência) garante no banco. A linha da recorrente é
    travada (FOR UPDATE) enquanto gera: duas execuções ao mesmo tempo não duplicam.
    `hoje` é parâmetro: dá para simular datas. Com `gravar=False`, nada fica no banco.
    """
    limite = primeiro_dia(hoje)
    consulta = (
        select(DespesaRecorrente)
        .where(DespesaRecorrente.ativa.is_(True))
        .order_by(DespesaRecorrente.id)
        .with_for_update()
    )
    if recorrente_id is not None:
        consulta = consulta.where(DespesaRecorrente.id == recorrente_id)
    geradas: list[Gerada] = []
    for rec in db.scalars(consulta).all():
        competencia = proxima_competencia(rec)
        while competencia is not None and competencia <= limite:
            ja_existe = db.scalar(
                select(Despesa.id).where(
                    Despesa.recorrente_id == rec.id, Despesa.competencia == competencia
                )
            )
            vencimento = dia_no_mes(competencia, rec.dia)
            if ja_existe is None:
                db.add(
                    Despesa(
                        categoria_id=rec.categoria_id,
                        descricao=rec.descricao,
                        valor=rec.valor,
                        competencia=competencia,
                        vencimento=vencimento,
                        forma=rec.forma,
                        observacao=rec.observacao,
                        recorrente_id=rec.id,
                        registrado_por_id=rec.registrado_por_id,
                    )
                )
                geradas.append(Gerada(rec.id, rec.descricao, competencia, vencimento, rec.valor))
            rec.gerada_ate = competencia
            competencia = proxima_competencia(rec)
    if gravar:
        db.commit()
    else:
        db.rollback()
    return geradas


def simular(db: Session, ate: date, *, gravar: bool = False) -> list[Gerada]:
    """O que o agendador geraria até `ate` (datas simuladas)."""
    return gerar_recorrentes(db, ate, gravar=gravar)


# ---------- comprovante (arquivo privado)

TIPOS_COMPROVANTE = {"application/pdf": "pdf", "image/jpeg": "jpg"}
LADO_MAX_IMAGEM = 2400
# Foto de celular tem até ~50 MP; acima disso, abrir a imagem estoura a memória do servidor
# (um PNG de 10 MB pode ter 150 MP e ocupar ~450 MB ao abrir).
PIXELS_MAX_IMAGEM = 60_000_000


def _pasta() -> Path:
    return obter_config().comprovantes_dir


def conferir_pasta_privada() -> None:
    """A pasta dos comprovantes não pode ficar dentro da pasta pública de fotos (/arquivos)."""
    cfg = obter_config()
    privada = cfg.comprovantes_dir.resolve()
    publica = cfg.uploads_dir.resolve()
    if privada == publica or privada.is_relative_to(publica):
        raise RuntimeError(
            "COMPROVANTES_DIR não pode ficar dentro de UPLOADS_DIR: os arquivos de UPLOADS_DIR "
            "são servidos sem login em /arquivos."
        )


def ler_comprovante(arquivo: UploadFile) -> bytes:
    limite_mb = obter_config().comprovante_tamanho_max_mb
    dados = arquivo.file.read(limite_mb * 1024 * 1024 + 1)
    if len(dados) > limite_mb * 1024 * 1024:
        raise HTTPException(
            status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
            f"Arquivo muito grande (máx. {limite_mb} MB).",
        )
    if not dados:
        raise HTTPException(422, "Arquivo vazio.")
    return dados


def _como_jpeg(dados: bytes) -> bytes | None:
    """Foto do comprovante → JPEG sem metadados (tira GPS do celular). None se não é imagem."""
    try:
        img = Image.open(io.BytesIO(dados))
        if img.format not in {"JPEG", "PNG", "WEBP", "MPO"}:
            return None
        if img.width * img.height > PIXELS_MAX_IMAGEM:
            raise HTTPException(422, "Imagem grande demais: envie uma foto menor ou um PDF.")
        img = ImageOps.exif_transpose(img).convert("RGB")
    except (UnidentifiedImageError, OSError, Image.DecompressionBombError, ValueError):
        return None
    img.thumbnail((LADO_MAX_IMAGEM, LADO_MAX_IMAGEM), Image.Resampling.LANCZOS)
    saida = io.BytesIO()
    img.save(saida, "JPEG", quality=85, optimize=True)
    return saida.getvalue()


def nome_original(nome: str | None) -> str:
    """Nome do arquivo como veio, sem pasta nem caracteres de controle (só para mostrar)."""
    base = re.split(r"[\\/]", nome or "")[-1]
    base = re.sub(r"[\x00-\x1f\x7f]", "", base).strip()
    return base[:120] or "comprovante"


def salvar_comprovante(
    despesa_id: int, dados: bytes, *, pasta: str = "despesas"
) -> tuple[str, str]:
    """Grava o comprovante (PDF, ou foto convertida em JPEG) em COMPROVANTES_DIR/<pasta>/<id>/.
    Devolve (caminho relativo a COMPROVANTES_DIR, tipo). A área pessoal usa
    `pasta="pessoal/<usuário>"`."""
    if dados.startswith(b"%PDF-"):
        conteudo, tipo = dados, "application/pdf"
    else:
        jpeg = _como_jpeg(dados)
        if jpeg is None:
            raise HTTPException(422, "Envie o comprovante em PDF, JPG, PNG ou WebP.")
        conteudo, tipo = jpeg, "image/jpeg"
    destino = _pasta() / pasta / str(despesa_id)
    destino.mkdir(parents=True, exist_ok=True)
    nome = f"{uuid.uuid4().hex}.{TIPOS_COMPROVANTE[tipo]}"
    (destino / nome).write_bytes(conteudo)
    return f"{pasta}/{despesa_id}/{nome}", tipo


def caminho_comprovante(relativo: str) -> Path:
    raiz = _pasta().resolve()
    caminho = (raiz / relativo).resolve()
    if not caminho.is_relative_to(raiz) or not caminho.is_file():
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Comprovante não encontrado.")
    return caminho


def apagar_comprovante(relativo: str | None) -> None:
    if not relativo:
        return
    raiz = _pasta().resolve()
    caminho = (raiz / relativo).resolve()
    if caminho.is_relative_to(raiz):
        caminho.unlink(missing_ok=True)


# ---------- consultas


def despesas_do_mes(db: Session, mes: date, categoria_id: int | None = None) -> list[Despesa]:
    consulta = (
        select(Despesa)
        .where(Despesa.competencia == mes)
        .options(selectinload(Despesa.categoria), selectinload(Despesa.registrado_por))
        .order_by(
            Despesa.data_pagamento.is_not(None),  # a pagar primeiro
            func.coalesce(Despesa.vencimento, Despesa.data_pagamento),
            Despesa.id,
        )
    )
    if categoria_id is not None:
        consulta = consulta.where(Despesa.categoria_id == categoria_id)
    return list(db.scalars(consulta))
