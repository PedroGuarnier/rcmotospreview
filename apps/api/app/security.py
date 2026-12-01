from datetime import UTC, datetime, timedelta

import jwt
from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError

from app.config import obter_config

_hasher = PasswordHasher()
# Hash usado quando o e-mail não existe, para o tempo de resposta não revelar isso.
_HASH_FALSO = _hasher.hash("senha-inexistente")

ALGORITMO = "HS256"


def gerar_hash(senha: str) -> str:
    return _hasher.hash(senha)


def conferir_senha(senha: str, senha_hash: str | None) -> bool:
    try:
        return _hasher.verify(senha_hash or _HASH_FALSO, senha) and senha_hash is not None
    except (VerificationError, InvalidHashError):
        return False


def criar_token(usuario_id: int, chave_sessao: str) -> str:
    """Cookie da sessão: o usuário e a chave da sessão (o banco guarda só o hash da chave)."""
    cfg = obter_config()
    agora = datetime.now(UTC)
    payload = {
        "sub": str(usuario_id),
        "sid": chave_sessao,
        "tipo": "sessao",
        "iat": agora,
        "exp": agora + timedelta(hours=cfg.sessao_horas),
    }
    return jwt.encode(payload, cfg.segredo_jwt, algorithm=ALGORITMO)


def ler_token(token: str) -> tuple[int, str] | None:
    """Devolve (usuario_id, chave_sessao) ou None se o token for inválido/expirado."""
    try:
        dados = jwt.decode(token, obter_config().segredo_jwt, algorithms=[ALGORITMO])
        if dados.get("tipo") != "sessao":
            return None
        return int(dados["sub"]), str(dados["sid"])
    except (jwt.PyJWTError, KeyError, ValueError):
        return None


def criar_token_pendente(usuario_id: int, versao_sessao: int) -> str:
    """Senha certa, falta o código da verificação em duas etapas: vale poucos minutos e não
    dá acesso a nada além de /auth/entrar/codigo."""
    cfg = obter_config()
    agora = datetime.now(UTC)
    payload = {
        "sub": str(usuario_id),
        "vs": versao_sessao,
        "tipo": "segunda_etapa",
        "iat": agora,
        "exp": agora + timedelta(minutes=cfg.dois_fatores_minutos),
    }
    return jwt.encode(payload, cfg.segredo_jwt, algorithm=ALGORITMO)


def ler_token_pendente(token: str) -> tuple[int, int] | None:
    """Devolve (usuario_id, versao_sessao) ou None."""
    try:
        dados = jwt.decode(token, obter_config().segredo_jwt, algorithms=[ALGORITMO])
        if dados.get("tipo") != "segunda_etapa":
            return None
        return int(dados["sub"]), int(dados["vs"])
    except (jwt.PyJWTError, KeyError, ValueError):
        return None
