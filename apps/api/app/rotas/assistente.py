from fastapi import APIRouter, Depends, File, HTTPException, UploadFile, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app import audit, schemas
from app.db import obter_db
from app.ia import atendimento
from app.ia.provedores import Provedor, ia_ligada, provedor_ia
from app.ia.voz import LIMITE_BYTES, ErroVoz, Transcritor, montar_prompt, transcritor
from app.models import Situacao, Usuario, Veiculo
from app.permissoes import P, pode, usuario_atual

router = APIRouter(prefix="/assistente", tags=["assistente"])


@router.post("/mensagem", response_model=schemas.AssistenteResposta)
def mensagem(
    dados: schemas.AssistenteMensagem,
    # Cadastro e alteração exigem estoque.editar; venda, vendas.registrar; perguntas,
    # qualquer perfil com a IA ligada. Quem decide é `atendimento.atender`.
    usuario: Usuario = Depends(usuario_atual),
    db: Session = Depends(obter_db),
    provedor: Provedor | None = Depends(provedor_ia),
):
    """Uma rodada da conversa. O `estado` devolvido volta na mensagem seguinte."""
    # Quem é rastreado (vendedor): cada mensagem vai para o Histórico (CPF/CNPJ mascarado).
    audit.registrar_consulta(
        db, usuario, "enviou", f"Escreveu ao assistente: “{dados.mensagem.strip()}”", repetir=True
    )
    return atendimento.atender(db, usuario, dados.mensagem, dados.estado, provedor)


def _modelos_a_venda(db: Session) -> list[str]:
    """Marca e modelo do que está à venda, para o Whisper escrever os nomes certo."""
    linhas = db.execute(
        select(Veiculo.marca, Veiculo.modelo)
        .where(Veiculo.situacao == Situacao.a_venda, Veiculo.importado.is_(False))
        .distinct()
        .limit(40)
    ).all()
    return [f"{marca} {modelo}" for marca, modelo in linhas]


@router.post("/audio", response_model=schemas.AssistenteAudio)
def audio(
    arquivo: UploadFile = File(...),
    usuario: Usuario = Depends(usuario_atual),
    db: Session = Depends(obter_db),
    voz: Transcritor | None = Depends(transcritor),
):
    """Transcreve o que a pessoa falou. Só devolve o texto: a tela manda como mensagem
    (`/mensagem`), e é lá que entra no Histórico e passa pelas regras. O áudio não fica
    guardado."""
    if not (pode(usuario, P.estoque_editar) or pode(usuario, P.vendas_registrar) or ia_ligada()):
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Seu perfil não usa o assistente.")
    if voz is None:
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, ErroVoz("desligada").mensagem)
    conteudo = arquivo.file.read(LIMITE_BYTES + 1)
    try:
        prompt = montar_prompt(_modelos_a_venda(db))
        texto = voz.transcrever(conteudo, arquivo.content_type or "", prompt)
    except ErroVoz as erro:
        codigo = {
            "vazio": status.HTTP_422_UNPROCESSABLE_CONTENT,
            "formato": status.HTTP_415_UNSUPPORTED_MEDIA_TYPE,
            "grande": status.HTTP_413_CONTENT_TOO_LARGE,
            "limite": status.HTTP_429_TOO_MANY_REQUESTS,
        }.get(erro.tipo, status.HTTP_502_BAD_GATEWAY)
        raise HTTPException(codigo, erro.mensagem) from erro
    return schemas.AssistenteAudio(texto=texto)
