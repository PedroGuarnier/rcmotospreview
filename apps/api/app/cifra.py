"""Cifra de segredos guardados no banco (hoje: o segredo da verificação em duas etapas).

Fernet (AES-128-CBC + HMAC-SHA256, da biblioteca `cryptography`) com chave derivada por HKDF:
- de CHAVE_CIFRA, se definida (recomendado em produção: openssl rand -hex 32);
- senão, do SEGREDO_JWT (com outro rótulo, então a chave nunca é a mesma do JWT).

Quem tiver uma cópia do banco (um backup, por exemplo) sem a chave não consegue gerar os
códigos de ninguém. Trocar a chave depois de alguém ativar as duas etapas faz os segredos
antigos não abrirem mais: a pessoa entra com um código de recuperação (que é hash e não
depende da chave) e ativa de novo, ou o dono redefine as duas etapas dela.
"""

import base64
from functools import lru_cache

from cryptography.fernet import Fernet, InvalidToken
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.kdf.hkdf import HKDF

from app.config import obter_config

ROTULO = b"rcmotos/dois-fatores/v1"


class ChaveErrada(Exception):
    """O texto foi cifrado com outra chave (CHAVE_CIFRA ou SEGREDO_JWT trocados)."""


@lru_cache(maxsize=4)
def _fernet(material: str) -> Fernet:
    chave = HKDF(algorithm=hashes.SHA256(), length=32, salt=None, info=ROTULO).derive(
        material.encode("utf-8")
    )
    return Fernet(base64.urlsafe_b64encode(chave))


def _atual() -> Fernet:
    cfg = obter_config()
    return _fernet(cfg.chave_cifra or cfg.segredo_jwt)


def cifrar(texto: str) -> str:
    return _atual().encrypt(texto.encode("utf-8")).decode("ascii")


def decifrar(cifrado: str) -> str:
    try:
        return _atual().decrypt(cifrado.encode("ascii")).decode("utf-8")
    except InvalidToken as exc:
        raise ChaveErrada from exc
