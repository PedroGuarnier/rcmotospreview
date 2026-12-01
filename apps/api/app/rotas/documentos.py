"""Documentos anexados ao veículo (CRLV, nota/recibo de compra, vistoria) e ao cliente (CNH/RG,
comprovante de residência, contrato assinado).

PRIVADOS: o arquivo só sai por GET /documentos/{id}/arquivo, com login e a permissão do dono do
documento (veículo: documentos.veiculo; cliente: documentos.cliente_ver). Não há caminho público:
nada em /arquivos (fotos) nem em /publico. Enviar e excluir ficam no audit log.
"""

from fastapi import APIRouter, Depends, File, HTTPException, Query, UploadFile, status
from fastapi.responses import FileResponse
from sqlalchemy import func, select
from sqlalchemy.orm import Session, selectinload

from app import documentos, schemas
from app.db import obter_db
from app.models import (
    DOCUMENTOS_DO_CLIENTE,
    DOCUMENTOS_DO_VEICULO,
    Cliente,
    Documento,
    TipoDocumento,
    Usuario,
    Veiculo,
)
from app.permissoes import P, exigir, pode, usuario_atual

router = APIRouter(tags=["documentos"])

MAXIMO_POR_CADASTRO = 50


def _saida(d: Documento) -> schemas.DocumentoOut:
    return schemas.DocumentoOut(
        id=d.id,
        tipo=d.tipo,
        descricao=d.descricao,
        nome_original=d.nome_original,
        formato=d.formato,
        tamanho=d.tamanho,
        criado_em=d.criado_em,
        enviado_por=d.enviado_por.nome if d.enviado_por else None,
        url=f"/documentos/{d.id}/arquivo",
    )


def _lista(db: Session, **dono: int) -> list[schemas.DocumentoOut]:
    campo, valor = next(iter(dono.items()))
    return [
        _saida(d)
        for d in db.scalars(
            select(Documento)
            .where(getattr(Documento, campo) == valor)
            .options(selectinload(Documento.enviado_por))
            .order_by(Documento.id.desc())
        )
    ]


def _anexar(
    db: Session,
    usuario: Usuario,
    arquivo: UploadFile,
    tipo: TipoDocumento,
    descricao: str | None,
    **dono: int,
) -> None:
    campo, valor = next(iter(dono.items()))
    total = db.scalar(select(func.count(Documento.id)).where(getattr(Documento, campo) == valor))
    if total >= MAXIMO_POR_CADASTRO:
        raise HTTPException(
            status.HTTP_409_CONFLICT, f"Limite de {MAXIMO_POR_CADASTRO} documentos por cadastro."
        )
    conteudo, formato = documentos.preparar(documentos.ler_com_limite(arquivo))
    relativo = documentos.gravar(conteudo, formato)
    try:
        db.info["usuario"] = usuario
        db.add(
            Documento(
                **dono,
                tipo=tipo,
                descricao=schemas.sem_controle(descricao or "").strip()[:200] or None,
                nome_original=documentos.nome_seguro(arquivo.filename, formato),
                arquivo=relativo,
                formato=formato,
                tamanho=len(conteudo),
                enviado_por_id=usuario.id,
            )
        )
        db.commit()
    except Exception:
        documentos.apagar(relativo)
        raise


# ---------- veículo


def _veiculo(db: Session, veiculo_id: int) -> Veiculo:
    veiculo = db.get(Veiculo, veiculo_id)
    if veiculo is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Veículo não encontrado.")
    return veiculo


@router.get("/veiculos/{veiculo_id}/documentos", response_model=list[schemas.DocumentoOut])
def do_veiculo(
    veiculo_id: int,
    _: Usuario = Depends(exigir(P.documentos_veiculo)),
    db: Session = Depends(obter_db),
):
    _veiculo(db, veiculo_id)
    return _lista(db, veiculo_id=veiculo_id)


@router.post(
    "/veiculos/{veiculo_id}/documentos",
    response_model=list[schemas.DocumentoOut],
    status_code=status.HTTP_201_CREATED,
)
def anexar_ao_veiculo(
    veiculo_id: int,
    tipo: TipoDocumento = Query(...),
    descricao: str | None = Query(None, max_length=200),
    arquivo: UploadFile = File(...),
    usuario: Usuario = Depends(exigir(P.documentos_veiculo)),
    db: Session = Depends(obter_db),
):
    _veiculo(db, veiculo_id)
    if tipo not in DOCUMENTOS_DO_VEICULO:
        raise HTTPException(422, "Este tipo de documento não é do veículo.")
    _anexar(db, usuario, arquivo, tipo, descricao, veiculo_id=veiculo_id)
    return _lista(db, veiculo_id=veiculo_id)


# ---------- cliente


def _cliente(db: Session, cliente_id: int) -> Cliente:
    cliente = db.get(Cliente, cliente_id)
    if cliente is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Cliente não encontrado.")
    return cliente


@router.get("/clientes/{cliente_id}/documentos", response_model=list[schemas.DocumentoOut])
def do_cliente(
    cliente_id: int,
    _: Usuario = Depends(exigir(P.documentos_cliente_ver)),
    db: Session = Depends(obter_db),
):
    _cliente(db, cliente_id)
    return _lista(db, cliente_id=cliente_id)


@router.post(
    "/clientes/{cliente_id}/documentos",
    response_model=list[schemas.DocumentoOut],
    status_code=status.HTTP_201_CREATED,
)
def anexar_ao_cliente(
    cliente_id: int,
    tipo: TipoDocumento = Query(...),
    descricao: str | None = Query(None, max_length=200),
    arquivo: UploadFile = File(...),
    usuario: Usuario = Depends(exigir(P.documentos_cliente_ver, P.documentos_cliente_editar)),
    db: Session = Depends(obter_db),
):
    _cliente(db, cliente_id)
    if tipo not in DOCUMENTOS_DO_CLIENTE:
        raise HTTPException(422, "Este tipo de documento não é do cliente.")
    _anexar(db, usuario, arquivo, tipo, descricao, cliente_id=cliente_id)
    return _lista(db, cliente_id=cliente_id)


# ---------- arquivo e exclusão (a permissão depende de quem é o documento)


def _documento(db: Session, documento_id: int, usuario: Usuario, *, editar: bool) -> Documento:
    documento = db.get(Documento, documento_id)
    if documento is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Documento não encontrado.")
    if documento.veiculo_id is not None:
        permitido = pode(usuario, P.documentos_veiculo)
    else:
        permitido = pode(usuario, P.documentos_cliente_ver) and (
            not editar or pode(usuario, P.documentos_cliente_editar)
        )
    if not permitido:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Seu perfil não tem acesso a esta função.")
    return documento


@router.get("/documentos/{documento_id}/arquivo")
def arquivo(
    documento_id: int,
    baixar: bool = False,
    usuario: Usuario = Depends(usuario_atual),
    db: Session = Depends(obter_db),
):
    """O arquivo, para quem pode ver o documento. `baixar=1`: como anexo; senão abre no
    navegador (PDF e imagem). Nunca fica em cache compartilhado."""
    documento = _documento(db, documento_id, usuario, editar=False)
    caminho = documentos.caminho(documento.arquivo)
    if not caminho.is_file():
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Arquivo não encontrado.")
    return FileResponse(
        caminho,
        media_type=documentos.MIME[documento.formato],
        filename=documento.nome_original,
        content_disposition_type="attachment" if baixar else "inline",
        headers={
            "Cache-Control": "private, no-store",
            "X-Content-Type-Options": "nosniff",
        },
    )


@router.delete("/documentos/{documento_id}", status_code=status.HTTP_204_NO_CONTENT)
def excluir(
    documento_id: int,
    usuario: Usuario = Depends(usuario_atual),
    db: Session = Depends(obter_db),
):
    documento = _documento(db, documento_id, usuario, editar=True)
    relativo = documento.arquivo
    db.info["usuario"] = usuario
    db.delete(documento)
    db.commit()
    documentos.apagar(relativo)
