"""Verificação em duas etapas: senha + código do aplicativo autenticador (TOTP).

- Ativar: `iniciar` gera o segredo (QR code e chave para digitar), `confirmar` confere o
  primeiro código e só então liga; aí saem os códigos de recuperação (mostrados uma vez).
- Entrar: senha certa → falta o código (rotas em app/rotas/auth.py); `conferir` aceita o código
  do aplicativo ou um código de recuperação (cada um vale uma vez).
- O dono pode exigir as duas etapas por perfil (`perfis_exigidos`) e redefinir as de alguém
  que perdeu o celular (rota em app/rotas/usuarios.py).

O segredo fica cifrado no banco (app/cifra.py); os códigos de recuperação, só em hash.

Redefinir pela linha de comando (ex.: o único dono perdeu o celular e os códigos):

    python -m app.dois_fatores redefinir dono@loja.com.br
"""

import secrets
import sys
from dataclasses import dataclass
from datetime import UTC, datetime

from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError
from sqlalchemy import delete, func, select, update
from sqlalchemy.orm import Session

from app import cifra, totp
from app.config import obter_config
from app.models import (
    CodigoRecuperacao,
    ConfiguracaoSeguranca,
    DoisFatores,
    SessaoLogin,
    Usuario,
)

QUANTOS_CODIGOS = 10
# Sem 0/O, 1/I/L: fácil de ler no papel. 10 caracteres de 31 símbolos ≈ 49 bits por código.
_ALFABETO = "23456789ABCDEFGHJKMNPQRSTUVWXYZ"
# Parâmetros mínimos recomendados pela OWASP para Argon2id: o código já é aleatório e longo,
# e conferir até 10 hashes por tentativa precisa ser rápido.
_hasher = PasswordHasher(time_cost=2, memory_cost=19 * 1024, parallelism=1)


def relogio() -> datetime:
    """O "agora" da verificação (os testes trocam esta função para controlar o tempo)."""
    return datetime.now(UTC)


class ErroDoisFatores(Exception):
    """Mensagem pronta para a tela."""


@dataclass
class Ativacao:
    segredo: str
    segredo_legivel: str
    uri: str
    qr_svg: str


# ---------- Consulta ----------


def perfis_exigidos(db: Session) -> list[str]:
    config = db.get(ConfiguracaoSeguranca, 1)
    return list(config.dois_fatores_perfis) if config else []


def exigido_para(db: Session, usuario: Usuario) -> bool:
    return usuario.perfil.value in perfis_exigidos(db)


def codigos_restantes(db: Session, usuario: Usuario) -> int:
    return db.scalar(
        select(func.count(CodigoRecuperacao.id)).where(
            CodigoRecuperacao.usuario_id == usuario.id, CodigoRecuperacao.usado_em.is_(None)
        )
    )


# ---------- Ativar ----------


def iniciar(db: Session, usuario: Usuario) -> Ativacao:
    """Gera um segredo novo (ainda não ligado). Chamar de novo troca o segredo pendente."""
    if usuario.dois_fatores_ativo:
        raise ErroDoisFatores("A verificação em duas etapas já está ativa.")
    segredo = totp.gerar_segredo()
    if usuario.dois_fatores is None:
        usuario.dois_fatores = DoisFatores(segredo_cifrado=cifra.cifrar(segredo))
    else:
        usuario.dois_fatores.segredo_cifrado = cifra.cifrar(segredo)
        usuario.dois_fatores.ultimo_passo = None
    endereco = totp.uri(segredo, usuario.email, obter_config().dois_fatores_emissor)
    return Ativacao(
        segredo=segredo,
        segredo_legivel=totp.segredo_legivel(segredo),
        uri=endereco,
        qr_svg=totp.qr_svg(endereco),
    )


def confirmar(db: Session, usuario: Usuario, codigo: str) -> list[str]:
    """Confere o primeiro código e liga. Devolve os códigos de recuperação (só desta vez)."""
    registro = usuario.dois_fatores
    if registro is None or registro.ativo_desde is not None:
        raise ErroDoisFatores("Comece a ativação de novo: leia o QR code no aplicativo.")
    passo = totp.conferir(_segredo(registro), codigo, relogio())
    if passo is None:
        raise ErroDoisFatores(
            "Código incorreto. Confira se o horário do celular está automático e digite o "
            "código que aparece agora no aplicativo."
        )
    registro.ativo_desde = relogio()
    registro.ultimo_passo = passo
    return novos_codigos(db, usuario)


def novos_codigos(db: Session, usuario: Usuario) -> list[str]:
    """Gera os códigos de recuperação; os anteriores deixam de valer."""
    db.execute(delete(CodigoRecuperacao).where(CodigoRecuperacao.usuario_id == usuario.id))
    codigos = []
    for _ in range(QUANTOS_CODIGOS):
        bruto = "".join(secrets.choice(_ALFABETO) for _ in range(10))
        codigos.append(f"{bruto[:5]}-{bruto[5:]}")
        db.add(CodigoRecuperacao(usuario_id=usuario.id, codigo_hash=_hasher.hash(bruto)))
    return codigos


# ---------- Conferir (login, desativar, novos códigos) ----------


def _segredo(registro: DoisFatores) -> str:
    try:
        return cifra.decifrar(registro.segredo_cifrado)
    except cifra.ChaveErrada as exc:
        raise ErroDoisFatores(
            "Não foi possível conferir o código do aplicativo (a chave de cifra do servidor "
            "mudou). Use um código de recuperação ou peça ao dono para redefinir."
        ) from exc


def _normalizar_recuperacao(digitado: str) -> str | None:
    limpo = "".join(c for c in digitado.upper() if c.isalnum())
    return limpo if len(limpo) == 10 else None


def conferir(db: Session, usuario: Usuario, digitado: str) -> str | None:
    """Confere o código de quem tem as duas etapas ativas.

    Devolve "aplicativo" ou "recuperacao" (e gasta o código de recuperação), ou None se não
    vale. Código do aplicativo já usado é recusado. Quem chama faz o commit.
    """
    registro = usuario.dois_fatores
    if registro is None or registro.ativo_desde is None:
        return None
    so_digitos = "".join(c for c in digitado if c.isdigit())
    if len(so_digitos) == totp.DIGITOS and len(digitado.strip()) <= totp.DIGITOS + 2:
        passo = totp.conferir(_segredo(registro), so_digitos, relogio(), registro.ultimo_passo)
        if passo is None:
            return None
        registro.ultimo_passo = passo
        return "aplicativo"
    bruto = _normalizar_recuperacao(digitado)
    if bruto is None:
        return None
    pendentes = db.scalars(
        select(CodigoRecuperacao)
        .where(CodigoRecuperacao.usuario_id == usuario.id, CodigoRecuperacao.usado_em.is_(None))
        .with_for_update()
    ).all()
    for codigo in pendentes:
        try:
            _hasher.verify(codigo.codigo_hash, bruto)
        except (VerificationError, InvalidHashError):
            continue
        codigo.usado_em = relogio()
        return "recuperacao"
    return None


# ---------- Desligar ----------


def desligar(db: Session, usuario: Usuario) -> None:
    """Apaga o segredo e os códigos de recuperação. Quem chama confere permissão e faz o commit."""
    usuario.dois_fatores = None
    db.execute(delete(CodigoRecuperacao).where(CodigoRecuperacao.usuario_id == usuario.id))
    # As sessões abertas deixam de contar como "entrou com o código" (exigência por perfil).
    db.execute(
        update(SessaoLogin).where(SessaoLogin.usuario_id == usuario.id).values(dois_fatores=False)
    )


def main(argv: list[str] | None = None) -> None:
    """Linha de comando: redefinir as duas etapas de alguém (acesso ao servidor = dono)."""
    from app import audit, sessoes
    from app.db import SessionLocal

    args = sys.argv[1:] if argv is None else argv
    if len(args) != 2 or args[0] != "redefinir":
        sys.exit("Uso: python -m app.dois_fatores redefinir EMAIL")
    audit.instalar(SessionLocal)
    with SessionLocal() as db:
        usuario = db.scalar(select(Usuario).where(Usuario.email == args[1].strip().lower()))
        if usuario is None:
            sys.exit("Usuário não encontrado.")
        if not usuario.dois_fatores_ativo:
            print(f"{usuario.nome} não usa a verificação em duas etapas. Nada a fazer.")
            return
        desligar(db, usuario)
        sessoes.derrubar_todas(db, usuario, "duas etapas redefinidas")
        audit.registrar_evento(
            db,
            "redefiniu",
            "seguranca",
            entidade_id=usuario.id,
            resumo=f"Verificação em duas etapas de {usuario.nome} redefinida pelo servidor",
        )
        db.commit()
        print(
            f"Verificação em duas etapas de {usuario.nome} redefinida. As sessões abertas "
            "foram encerradas; no próximo login a pessoa entra só com a senha e ativa de novo."
        )


if __name__ == "__main__":
    main()
