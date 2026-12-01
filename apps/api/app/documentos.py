"""Documentos anexados (veículo e cliente): validação, gravação e leitura dos arquivos.

PRIVADOS, ao contrário das fotos:
- ficam em DOCUMENTOS_DIR, fora de UPLOADS_DIR (que a API serve sem login em /arquivos);
- o nome no disco é aleatório (`secrets.token_hex`), sem nada do veículo ou do cliente;
- só saem pela rota com login e permissão (`app/rotas/documentos.py`), nunca pelo site.

O tipo é conferido pelo conteúdo (os primeiros bytes), não pela extensão nem pelo que o navegador
diz. Imagens são regravadas sem os metadados (EXIF com GPS de quem fotografou a CNH em casa).
"""

import io
import re
import secrets
import unicodedata
from pathlib import Path

from fastapi import HTTPException, UploadFile, status
from PIL import Image, ImageOps, UnidentifiedImageError
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import obter_config
from app.models import Documento

# formato → (assinatura no início do arquivo, tipo MIME)
FORMATOS = {
    "pdf": (b"%PDF-", "application/pdf"),
    "jpg": (b"\xff\xd8\xff", "image/jpeg"),
    "png": (b"\x89PNG\r\n\x1a\n", "image/png"),
}
MIME = {formato: mime for formato, (_, mime) in FORMATOS.items()}
LADO_MAX = 3000  # documento fotografado: legível, sem ocupar 20 MB


def pasta() -> Path:
    return obter_config().documentos_dir


def ler_com_limite(arquivo: UploadFile) -> bytes:
    limite_mb = obter_config().documento_tamanho_max_mb
    dados = arquivo.file.read(limite_mb * 1024 * 1024 + 1)
    if len(dados) > limite_mb * 1024 * 1024:
        raise HTTPException(
            status.HTTP_413_CONTENT_TOO_LARGE,
            f"Arquivo muito grande (máx. {limite_mb} MB).",
        )
    if not dados:
        raise HTTPException(422, "O arquivo está vazio.")
    return dados


def detectar_formato(dados: bytes) -> str | None:
    """pdf | jpg | png pelo conteúdo; None se não for nenhum deles."""
    for formato, (assinatura, _) in FORMATOS.items():
        if dados.startswith(assinatura):
            return formato
    return None


def _limpar_imagem(dados: bytes, formato: str) -> bytes:
    """Abre de verdade (arquivo corrompido ou disfarçado é recusado), endireita pela orientação
    do EXIF e regrava sem metadados."""
    try:
        img = Image.open(io.BytesIO(dados))
        if (formato == "jpg" and img.format not in ("JPEG", "MPO")) or (
            formato == "png" and img.format != "PNG"
        ):
            raise ValueError
        img = ImageOps.exif_transpose(img)
        if img.width > LADO_MAX or img.height > LADO_MAX:
            img.thumbnail((LADO_MAX, LADO_MAX), Image.Resampling.LANCZOS)
        saida = io.BytesIO()
        if formato == "jpg":
            img.convert("RGB").save(saida, "JPEG", quality=90, optimize=True)
        else:
            img.save(saida, "PNG", optimize=True)
        return saida.getvalue()
    except (UnidentifiedImageError, OSError, Image.DecompressionBombError, ValueError) as exc:
        raise HTTPException(422, "Imagem inválida ou corrompida.") from exc


def preparar(dados: bytes) -> tuple[bytes, str]:
    """Confere o tipo real e devolve (conteúdo a gravar, formato)."""
    formato = detectar_formato(dados)
    if formato is None:
        raise HTTPException(422, "Tipo de arquivo não aceito: envie PDF, JPG ou PNG.")
    if formato == "pdf":
        if b"%%EOF" not in dados[-65536:]:  # PDF cortado no meio do envio
            raise HTTPException(422, "PDF incompleto ou corrompido.")
        return dados, formato
    return _limpar_imagem(dados, formato), formato


def gravar(conteudo: bytes, formato: str) -> str:
    """Grava com nome aleatório. Devolve o caminho relativo a DOCUMENTOS_DIR."""
    raiz = pasta()
    raiz.mkdir(parents=True, exist_ok=True)
    nome = f"{secrets.token_hex(16)}.{formato}"
    (raiz / nome).write_bytes(conteudo)
    return nome


def caminho(relativo: str) -> Path:
    """Caminho no disco, sem sair da pasta dos documentos."""
    raiz = pasta().resolve()
    alvo = (raiz / relativo).resolve()
    if raiz not in alvo.parents:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Arquivo não encontrado.")
    return alvo


def apagar(relativo: str) -> None:
    try:
        caminho(relativo).unlink(missing_ok=True)
    except HTTPException:
        pass


def excluir_do_veiculo(db: Session, veiculo_id: int) -> list[str]:
    """O veículo vai ser excluído: apaga os documentos dele pelo ORM (cada exclusão entra no
    histórico; só o ON DELETE CASCADE do banco deixaria o arquivo privado esquecido no disco).
    Devolve os arquivos para apagar DEPOIS do commit (`apagar`)."""
    docs = db.scalars(select(Documento).where(Documento.veiculo_id == veiculo_id)).all()
    for doc in docs:
        db.delete(doc)
    return [doc.arquivo for doc in docs]


def nome_seguro(nome: str | None, formato: str) -> str:
    """Nome original limpo para o download ("CNH João.jpeg" → "CNH Joao.jpg")."""
    base = Path(nome or "").stem
    base = unicodedata.normalize("NFKD", base).encode("ascii", "ignore").decode()
    base = re.sub(r"[^A-Za-z0-9 ._-]+", "", base).strip(" .")[:120] or "documento"
    return f"{base}.{formato}"
