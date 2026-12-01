"""Sessões de login: uma linha por aparelho/navegador em `sessoes`.

O cookie (JWT assinado, httponly) leva o id do usuário e uma chave aleatória; o banco guarda só
o hash da chave. Uma sessão vale enquanto:
- não foi encerrada (sair, "sair dos outros aparelhos", senha trocada...);
- não expirou (SESSAO_HORAS a partir da entrada);
- a `versao` dela é a mesma do usuário (`versao_sessao`): trocar a senha, redefinir a senha,
  desativar, mudar o perfil ou redefinir as duas etapas derrubam todas de uma vez.

Nada de IP completo: só o começo (ex.: 200.150.x.x), para a pessoa reconhecer a rede.
"""

import hashlib
import ipaddress
import re
import secrets
from datetime import UTC, datetime, timedelta

from fastapi import Request
from sqlalchemy import delete, or_, select, update
from sqlalchemy.orm import Session

from app.config import obter_config
from app.models import SessaoLogin, Usuario
from app.security import ler_token

# Último acesso é atualizado no máximo a cada 5 min (evita uma escrita por requisição).
INTERVALO_ULTIMO_ACESSO = timedelta(minutes=5)
# Sessões encerradas/expiradas ficam um tempo na tabela e depois são apagadas.
GUARDAR_ENCERRADAS = timedelta(days=30)


def _hash(chave: str) -> str:
    return hashlib.sha256(chave.encode("utf-8")).hexdigest()


def agora() -> datetime:
    return datetime.now(UTC)


# ---------- Aparelho e rede ----------

_NAVEGADORES = (
    ("Edg/", "Edge"),
    ("EdgA/", "Edge"),
    ("SamsungBrowser/", "Samsung Internet"),
    ("OPR/", "Opera"),
    ("Firefox/", "Firefox"),
    ("FxiOS/", "Firefox"),
    ("CriOS/", "Chrome"),
    ("Chrome/", "Chrome"),
    ("Safari/", "Safari"),
)
_SISTEMAS = (
    ("iPhone", "iPhone"),
    ("iPad", "iPad"),
    ("Android", "Android"),
    ("Windows", "Windows"),
    ("Macintosh", "Mac"),
    ("CrOS", "Chromebook"),
    ("Linux", "Linux"),
)


def dispositivo_de(user_agent: str | None) -> str:
    """ "Chrome no Android", "Safari no iPhone"... (só para a pessoa reconhecer o aparelho)."""
    texto = user_agent or ""
    navegador = next((nome for marca, nome in _NAVEGADORES if marca in texto), None)
    sistema = next((nome for marca, nome in _SISTEMAS if marca in texto), None)
    if navegador and sistema:
        return f"{navegador} no {sistema}"
    if navegador or sistema:
        return navegador or f"Navegador no {sistema}"
    return re.sub(r"\s+", " ", texto)[:60] or "Aparelho desconhecido"


def ip_parcial(request: Request) -> str | None:
    """Só o começo do IP de quem acessou: 200.150.x.x / 2804:14c:x:x.

    Atrás do proxy reverso (Caddy → web → API), o IP do navegador chega em X-Forwarded-For
    (primeiro da lista). É só informativo: nada de segurança depende dele.
    """
    encaminhado = request.headers.get("x-forwarded-for", "")
    texto = encaminhado.split(",")[0].strip() or (request.client.host if request.client else "")
    try:
        ip = ipaddress.ip_address(texto)
    except ValueError:
        return None
    if ip.version == 6 and ip.ipv4_mapped:  # ::ffff:200.150.12.34 (soquete de duas pilhas)
        ip = ip.ipv4_mapped
    if ip.version == 4:
        a, b, *_ = str(ip).split(".")
        return f"{a}.{b}.x.x"
    grupos = ip.exploded.split(":")
    return f"{int(grupos[0], 16):x}:{int(grupos[1], 16):x}:x:x"


# ---------- Ciclo de vida ----------


def abrir(
    db: Session, usuario: Usuario, request: Request, *, dois_fatores: bool
) -> tuple[str, SessaoLogin]:
    """Cria a sessão e devolve a chave (vai no cookie) e a sessão. Quem chama faz o commit."""
    momento = agora()
    # Limpeza: encerradas ou expiradas há mais de 30 dias deste usuário.
    limite = momento - GUARDAR_ENCERRADAS
    db.execute(
        delete(SessaoLogin).where(
            SessaoLogin.usuario_id == usuario.id,
            or_(SessaoLogin.encerrada_em < limite, SessaoLogin.expira_em < limite),
        )
    )
    chave = secrets.token_urlsafe(32)
    sessao = SessaoLogin(
        usuario_id=usuario.id,
        chave_hash=_hash(chave),
        versao=usuario.versao_sessao,
        dispositivo=dispositivo_de(request.headers.get("user-agent")),
        ip_parcial=ip_parcial(request),
        dois_fatores=dois_fatores,
        criada_em=momento,
        ultimo_acesso=momento,
        expira_em=momento + timedelta(hours=obter_config().sessao_horas),
    )
    db.add(sessao)
    return chave, sessao


def autenticar(request: Request, db: Session) -> tuple[Usuario, SessaoLogin] | None:
    """Usuário e sessão do cookie, se a sessão vale. Atualiza o último acesso de vez em quando."""
    token = request.cookies.get(obter_config().cookie_sessao)
    lido = ler_token(token) if token else None
    if lido is None:
        return None
    usuario_id, chave = lido
    sessao = db.scalar(select(SessaoLogin).where(SessaoLogin.chave_hash == _hash(chave)))
    momento = agora()
    if (
        sessao is None
        or sessao.usuario_id != usuario_id
        or sessao.encerrada_em is not None
        or sessao.expira_em <= momento
    ):
        return None
    usuario = db.get(Usuario, usuario_id)
    if usuario is None or not usuario.ativo or sessao.versao != usuario.versao_sessao:
        return None
    if momento - sessao.ultimo_acesso >= INTERVALO_ULTIMO_ACESSO:
        db.execute(
            update(SessaoLogin).where(SessaoLogin.id == sessao.id).values(ultimo_acesso=momento)
        )
        db.commit()
        sessao.ultimo_acesso = momento
    return usuario, sessao


def ativas(db: Session, usuario: Usuario) -> list[SessaoLogin]:
    return list(
        db.scalars(
            select(SessaoLogin)
            .where(
                SessaoLogin.usuario_id == usuario.id,
                SessaoLogin.encerrada_em.is_(None),
                SessaoLogin.expira_em > agora(),
                SessaoLogin.versao == usuario.versao_sessao,
            )
            .order_by(SessaoLogin.ultimo_acesso.desc())
        )
    )


def encerrar(sessao: SessaoLogin, motivo: str) -> None:
    if sessao.encerrada_em is None:
        sessao.encerrada_em = agora()
        sessao.encerrada_motivo = motivo


def encerrar_outras(db: Session, usuario: Usuario, atual: SessaoLogin | None, motivo: str) -> int:
    """Encerra as sessões abertas do usuário, menos a `atual`. Devolve quantas."""
    outras = [s for s in ativas(db, usuario) if atual is None or s.id != atual.id]
    for sessao in outras:
        encerrar(sessao, motivo)
    return len(outras)


def derrubar_todas(db: Session, usuario: Usuario, motivo: str) -> None:
    """Para mudanças feitas por outra pessoa (o dono): encerra tudo e muda a versão, então
    nenhum cookie antigo do usuário vale mais."""
    encerrar_outras(db, usuario, None, motivo)
    usuario.versao_sessao += 1


def passou_duas_etapas(usuario: Usuario, sessao: SessaoLogin) -> bool:
    """A sessão entrou com o código (ou ativou nela) E o usuário ainda usa as duas etapas.

    Conferir só a marca da sessão não basta: quem desliga as duas etapas continua com sessões
    marcadas, e a exigência por perfil ligada depois não pode deixá-las passar.
    """
    return sessao.dois_fatores and usuario.dois_fatores_ativo


def manter_apos_nova_versao(sessao: SessaoLogin, usuario: Usuario) -> None:
    """A versão do usuário subiu (ex.: trocou a própria senha), mas esta sessão continua."""
    sessao.versao = usuario.versao_sessao
