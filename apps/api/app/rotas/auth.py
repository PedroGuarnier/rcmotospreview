"""Login (com a verificação em duas etapas opcional), sessões e a própria conta.

Entrar:
1. POST /auth/entrar com e-mail e senha. Sem duas etapas: abre a sessão e devolve /auth/eu.
   Com duas etapas: devolve {segunda_etapa: true} e um cookie curto (rc_sessao_2fa) que só
   serve para o passo 2.
2. POST /auth/entrar/codigo com o código do aplicativo ou um código de recuperação.

O limite de tentativas é um só para a senha e para o código (MAX_TENTATIVAS_LOGIN erros
seguidos bloqueiam por BLOQUEIO_LOGIN_MINUTOS). Com as duas etapas ligadas, acertar só a senha
não zera o contador: senão daria para tentar códigos sem fim acertando a senha no meio.
"""

from datetime import UTC, datetime, timedelta

from fastapi import APIRouter, Depends, HTTPException, Request, Response, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app import dois_fatores, schemas, sessoes
from app.audit import registrar_evento
from app.config import obter_config
from app.db import obter_db
from app.ia.provedores import ia_ligada
from app.ia.voz import voz_ligada
from app.models import SessaoLogin, Usuario
from app.permissoes import permissoes_de, usuario_e_sessao
from app.security import (
    conferir_senha,
    criar_token,
    criar_token_pendente,
    gerar_hash,
    ler_token_pendente,
)

router = APIRouter(prefix="/auth", tags=["auth"])

Logado = tuple[Usuario, SessaoLogin]


def _eu(db: Session, usuario: Usuario, sessao: SessaoLogin) -> schemas.EuOut:
    exigido = dois_fatores.exigido_para(db, usuario)
    return schemas.EuOut(
        **schemas.UsuarioOut.model_validate(usuario).model_dump(),
        permissoes=sorted(permissoes_de(usuario)),
        dados_demo=obter_config().dados_demo,
        ia_ligada=ia_ligada(),
        voz_ligada=voz_ligada(),
        dois_fatores_exigido=exigido,
        dois_fatores_pendente=exigido and not sessoes.passou_duas_etapas(usuario, sessao),
        codigos_recuperacao_restantes=(
            dois_fatores.codigos_restantes(db, usuario) if usuario.dois_fatores_ativo else None
        ),
    )


def _cookie(resposta: Response, nome: str, valor: str, segundos: int) -> None:
    resposta.set_cookie(
        nome,
        valor,
        max_age=segundos,
        httponly=True,
        secure=obter_config().producao,
        samesite="lax",
        path="/",
    )


def _cookie_pendente() -> str:
    return f"{obter_config().cookie_sessao}_2fa"


def _abrir_sessao(
    db: Session, resposta: Response, request: Request, usuario: Usuario, *, dois_fatores: bool
) -> SessaoLogin:
    cfg = obter_config()
    chave, sessao = sessoes.abrir(db, usuario, request, dois_fatores=dois_fatores)
    db.commit()
    _cookie(resposta, cfg.cookie_sessao, criar_token(usuario.id, chave), cfg.sessao_horas * 3600)
    resposta.delete_cookie(_cookie_pendente(), path="/")
    return sessao


# ---------- Limite de tentativas (senha e código) ----------


def _barrar_se_bloqueado(usuario: Usuario | None) -> None:
    agora = datetime.now(UTC)
    if usuario is not None and usuario.bloqueado_ate and usuario.bloqueado_ate > agora:
        minutos = max(1, int((usuario.bloqueado_ate - agora).total_seconds() // 60) + 1)
        raise HTTPException(
            status.HTTP_429_TOO_MANY_REQUESTS,
            f"Muitas tentativas. Tente de novo em {minutos} min.",
        )


def _contar_erro(db: Session, usuario: Usuario, motivo: str) -> None:
    """Mais um erro seguido; no limite, bloqueia. Faz o commit."""
    cfg = obter_config()
    usuario.tentativas_login += 1
    if usuario.tentativas_login >= cfg.max_tentativas_login:
        usuario.bloqueado_ate = datetime.now(UTC) + timedelta(minutes=cfg.bloqueio_login_minutos)
        usuario.tentativas_login = 0
        registrar_evento(db, "bloqueou", "sessao", usuario=usuario, resumo=motivo)
    db.commit()


def _zerar_tentativas(usuario: Usuario) -> None:
    usuario.tentativas_login = 0
    usuario.bloqueado_ate = None


# ---------- Entrar ----------


@router.post("/entrar", response_model=schemas.EuOut | schemas.SegundaEtapaOut)
def entrar(
    dados: schemas.Credenciais,
    request: Request,
    resposta: Response,
    db: Session = Depends(obter_db),
):
    cfg = obter_config()
    email = dados.email.strip().lower()
    usuario = db.scalar(select(Usuario).where(Usuario.email == email).with_for_update())
    _barrar_se_bloqueado(usuario)

    senha_ok = conferir_senha(dados.senha, usuario.senha_hash if usuario else None)
    if usuario is None or not senha_ok or not usuario.ativo:
        if usuario is not None and not senha_ok:
            _contar_erro(db, usuario, "Login bloqueado por tentativas")
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "E-mail ou senha incorretos.")

    if usuario.dois_fatores_ativo:
        db.commit()  # libera a trava; o contador de erros continua como está
        _cookie(
            resposta,
            _cookie_pendente(),
            criar_token_pendente(usuario.id, usuario.versao_sessao),
            cfg.dois_fatores_minutos * 60,
        )
        return schemas.SegundaEtapaOut(minutos=cfg.dois_fatores_minutos)

    _zerar_tentativas(usuario)
    registrar_evento(db, "entrou", "sessao", usuario=usuario, resumo="Entrou no sistema")
    sessao = _abrir_sessao(db, resposta, request, usuario, dois_fatores=False)
    return _eu(db, usuario, sessao)


@router.post("/entrar/codigo", response_model=schemas.EuOut)
def entrar_codigo(
    dados: schemas.CodigoEntrada,
    request: Request,
    resposta: Response,
    db: Session = Depends(obter_db),
):
    expirou = HTTPException(
        status.HTTP_401_UNAUTHORIZED,
        "O tempo para digitar o código acabou. Entre de novo com e-mail e senha.",
    )
    token = request.cookies.get(_cookie_pendente())
    lido = ler_token_pendente(token) if token else None
    if lido is None:
        raise expirou
    usuario_id, versao = lido
    usuario = db.scalar(select(Usuario).where(Usuario.id == usuario_id).with_for_update())
    if usuario is None or not usuario.ativo or usuario.versao_sessao != versao:
        raise expirou
    _barrar_se_bloqueado(usuario)
    if not usuario.dois_fatores_ativo:
        raise expirou  # redefinida enquanto digitava: entra de novo só com a senha

    try:
        tipo = dois_fatores.conferir(db, usuario, dados.codigo)
    except dois_fatores.ErroDoisFatores as exc:
        raise HTTPException(422, str(exc)) from exc
    if tipo is None:
        _contar_erro(db, usuario, "Login bloqueado por tentativas (código das duas etapas)")
        raise HTTPException(
            status.HTTP_401_UNAUTHORIZED,
            "Código incorreto ou já usado. Digite o código que aparece agora no aplicativo.",
        )

    _zerar_tentativas(usuario)
    if tipo == "recuperacao":
        restantes = dois_fatores.codigos_restantes(db, usuario)
        resumo = f"Entrou com um código de recuperação (restam {restantes})"
    else:
        resumo = "Entrou no sistema (duas etapas)"
    registrar_evento(db, "entrou", "sessao", usuario=usuario, resumo=resumo)
    sessao = _abrir_sessao(db, resposta, request, usuario, dois_fatores=True)
    return _eu(db, usuario, sessao)


@router.post("/sair", status_code=status.HTTP_204_NO_CONTENT)
def sair(request: Request, resposta: Response, db: Session = Depends(obter_db)):
    lido = sessoes.autenticar(request, db)
    if lido is not None:
        sessoes.encerrar(lido[1], "saiu")
        db.commit()
    resposta.delete_cookie(obter_config().cookie_sessao, path="/")
    resposta.delete_cookie(_cookie_pendente(), path="/")


@router.get("/eu", response_model=schemas.EuOut)
def eu(logado: Logado = Depends(usuario_e_sessao), db: Session = Depends(obter_db)):
    return _eu(db, *logado)


# ---------- Senha ----------


def _conferir_senha_logado(db: Session, usuario: Usuario, senha: str) -> None:
    """Confirmação de senha dentro do sistema (ativar/desativar duas etapas...). Conta no mesmo
    limite do login: uma sessão roubada não serve para descobrir a senha."""
    _barrar_se_bloqueado(usuario)
    if not conferir_senha(senha, usuario.senha_hash):
        _contar_erro(db, usuario, "Bloqueado por tentativas (senha errada dentro do sistema)")
        raise HTTPException(422, "A senha atual não confere.")


@router.post("/trocar-senha", response_model=schemas.EuOut)
def trocar_senha(
    dados: schemas.TrocaSenha,
    logado: Logado = Depends(usuario_e_sessao),
    db: Session = Depends(obter_db),
):
    usuario, sessao = logado
    _conferir_senha_logado(db, usuario, dados.senha_atual)
    usuario.senha_hash = gerar_hash(dados.nova_senha)
    _zerar_tentativas(usuario)
    # Derruba as outras sessões abertas; esta continua.
    sessoes.encerrar_outras(db, usuario, sessao, "senha trocada")
    usuario.versao_sessao += 1
    sessoes.manter_apos_nova_versao(sessao, usuario)
    db.commit()
    return _eu(db, usuario, sessao)


# ---------- Sessões (aparelhos conectados) ----------


@router.get("/sessoes", response_model=list[schemas.SessaoOut])
def listar_sessoes(logado: Logado = Depends(usuario_e_sessao), db: Session = Depends(obter_db)):
    usuario, atual = logado
    saida = []
    for s in sessoes.ativas(db, usuario):
        item = schemas.SessaoOut.model_validate(s)
        item.atual = s.id == atual.id
        saida.append(item)
    saida.sort(key=lambda s: not s.atual)  # a deste aparelho primeiro
    return saida


@router.post("/sessoes/encerrar-outras", response_model=schemas.EncerradasOut)
def encerrar_outras(logado: Logado = Depends(usuario_e_sessao), db: Session = Depends(obter_db)):
    usuario, atual = logado
    quantas = sessoes.encerrar_outras(db, usuario, atual, "encerrada pelo usuário")
    if quantas:
        registrar_evento(
            db,
            "encerrou",
            "sessao",
            usuario=usuario,
            resumo=f"Saiu dos outros aparelhos ({quantas})",
        )
    db.commit()
    return schemas.EncerradasOut(encerradas=quantas)


@router.delete("/sessoes/{sessao_id}", status_code=status.HTTP_204_NO_CONTENT)
def encerrar_sessao(
    sessao_id: int, logado: Logado = Depends(usuario_e_sessao), db: Session = Depends(obter_db)
):
    usuario, atual = logado
    if sessao_id == atual.id:
        raise HTTPException(status.HTTP_409_CONFLICT, "Para sair deste aparelho, use “Sair”.")
    alvo = next((s for s in sessoes.ativas(db, usuario) if s.id == sessao_id), None)
    if alvo is None:  # de outra pessoa, já encerrada ou inexistente: mesma resposta
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Sessão não encontrada.")
    sessoes.encerrar(alvo, "encerrada pelo usuário")
    registrar_evento(
        db,
        "encerrou",
        "sessao",
        usuario=usuario,
        resumo=f"Saiu de um aparelho ({alvo.dispositivo})",
    )
    db.commit()


# ---------- Verificação em duas etapas ----------


def _status_dois_fatores(db: Session, usuario: Usuario) -> schemas.DoisFatoresOut:
    return schemas.DoisFatoresOut(
        ativo=usuario.dois_fatores_ativo,
        ativo_desde=usuario.dois_fatores.ativo_desde if usuario.dois_fatores else None,
        exigido=dois_fatores.exigido_para(db, usuario),
        codigos_restantes=(
            dois_fatores.codigos_restantes(db, usuario) if usuario.dois_fatores_ativo else 0
        ),
    )


def _conferir_codigo_logado(db: Session, usuario: Usuario, codigo: str) -> str:
    try:
        tipo = dois_fatores.conferir(db, usuario, codigo)
    except dois_fatores.ErroDoisFatores as exc:
        raise HTTPException(422, str(exc)) from exc
    if tipo is None:
        _contar_erro(db, usuario, "Bloqueado por tentativas (código das duas etapas)")
        raise HTTPException(422, "Código incorreto ou já usado.")
    return tipo


@router.get("/dois-fatores", response_model=schemas.DoisFatoresOut)
def ver_dois_fatores(logado: Logado = Depends(usuario_e_sessao), db: Session = Depends(obter_db)):
    return _status_dois_fatores(db, logado[0])


@router.post("/dois-fatores/iniciar", response_model=schemas.AtivacaoDoisFatoresOut)
def iniciar_dois_fatores(
    dados: schemas.SenhaConfirmacao,
    logado: Logado = Depends(usuario_e_sessao),
    db: Session = Depends(obter_db),
):
    usuario, _ = logado
    _conferir_senha_logado(db, usuario, dados.senha)
    try:
        ativacao = dois_fatores.iniciar(db, usuario)
    except dois_fatores.ErroDoisFatores as exc:
        raise HTTPException(status.HTTP_409_CONFLICT, str(exc)) from exc
    db.commit()
    return schemas.AtivacaoDoisFatoresOut(
        segredo_legivel=ativacao.segredo_legivel, uri=ativacao.uri, qr_svg=ativacao.qr_svg
    )


@router.post("/dois-fatores/confirmar", response_model=schemas.CodigosRecuperacaoOut)
def confirmar_dois_fatores(
    dados: schemas.CodigoEntrada,
    logado: Logado = Depends(usuario_e_sessao),
    db: Session = Depends(obter_db),
):
    usuario, sessao = logado
    _barrar_se_bloqueado(usuario)
    if usuario.dois_fatores is None or usuario.dois_fatores_ativo:
        raise HTTPException(
            status.HTTP_409_CONFLICT, "Comece a ativação de novo: leia o QR code no aplicativo."
        )
    try:
        codigos = dois_fatores.confirmar(db, usuario, dados.codigo)
    except dois_fatores.ErroDoisFatores as exc:
        _contar_erro(db, usuario, "Bloqueado por tentativas (ativação das duas etapas)")
        raise HTTPException(422, str(exc)) from exc
    _zerar_tentativas(usuario)
    # Esta sessão passou pelas duas etapas; as outras foram abertas só com a senha e caem.
    sessao.dois_fatores = True
    outras = sessoes.encerrar_outras(db, usuario, sessao, "duas etapas ativadas")
    registrar_evento(
        db,
        "ativou",
        "seguranca",
        usuario=usuario,
        entidade_id=usuario.id,
        resumo="Ativou a verificação em duas etapas"
        + (
            f" (desconectou {outras} outro{'s' if outras > 1 else ''} "
            f"aparelho{'s' if outras > 1 else ''})"
            if outras
            else ""
        ),
    )
    db.commit()
    return schemas.CodigosRecuperacaoOut(codigos=codigos)


@router.post("/dois-fatores/desativar", status_code=status.HTTP_204_NO_CONTENT)
def desativar_dois_fatores(
    dados: schemas.SenhaECodigo,
    logado: Logado = Depends(usuario_e_sessao),
    db: Session = Depends(obter_db),
):
    usuario, _ = logado
    if not usuario.dois_fatores_ativo:
        raise HTTPException(
            status.HTTP_409_CONFLICT, "A verificação em duas etapas já está desligada."
        )
    if dois_fatores.exigido_para(db, usuario):
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            "O dono exige a verificação em duas etapas para o seu perfil: não dá para desligar.",
        )
    _conferir_senha_logado(db, usuario, dados.senha)
    _conferir_codigo_logado(db, usuario, dados.codigo)
    dois_fatores.desligar(db, usuario)
    _zerar_tentativas(usuario)
    registrar_evento(
        db,
        "desativou",
        "seguranca",
        usuario=usuario,
        entidade_id=usuario.id,
        resumo="Desligou a verificação em duas etapas",
    )
    db.commit()


@router.post("/dois-fatores/novos-codigos", response_model=schemas.CodigosRecuperacaoOut)
def novos_codigos(
    dados: schemas.SenhaECodigo,
    logado: Logado = Depends(usuario_e_sessao),
    db: Session = Depends(obter_db),
):
    usuario, _ = logado
    if not usuario.dois_fatores_ativo:
        raise HTTPException(status.HTTP_409_CONFLICT, "Ative a verificação em duas etapas antes.")
    _conferir_senha_logado(db, usuario, dados.senha)
    _conferir_codigo_logado(db, usuario, dados.codigo)
    codigos = dois_fatores.novos_codigos(db, usuario)
    _zerar_tentativas(usuario)
    registrar_evento(
        db,
        "gerou",
        "seguranca",
        usuario=usuario,
        entidade_id=usuario.id,
        resumo="Gerou novos códigos de recuperação (os anteriores deixaram de valer)",
    )
    db.commit()
    return schemas.CodigosRecuperacaoOut(codigos=codigos)
