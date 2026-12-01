"""Canais por onde a régua de cobrança fala com o cliente.

Hoje só existe o canal "registro": grava o que teria sido enviado (em `regua_disparos` e
`eventos_cobranca`) e a tela mostra. Quando a Meta aprovar o WhatsApp oficial, o canal novo
implementa `Canal.enviar` (template aprovado + variáveis) e entra em `obter_canal()`,
escolhido por COBRANCA_CANAL. A régua não muda.
"""

from dataclasses import dataclass
from typing import Literal, Protocol

from app.config import obter_config

StatusEnvio = Literal["registrado", "enviado", "falhou"]


@dataclass(frozen=True)
class Mensagem:
    telefone: str  # só dígitos, com DDD
    texto: str
    venda_id: int
    parcela_id: int | None = None  # None fora da cobrança (ex.: lembrete de transferência)
    # Do que se trata ("cobranca" | "transferencia"): o canal do WhatsApp escolhe o template
    # aprovado pela Meta por aqui.
    assunto: str = "cobranca"


@dataclass(frozen=True)
class ResultadoEnvio:
    status: StatusEnvio
    detalhe: str


class Canal(Protocol):
    nome: str

    def enviar(self, mensagem: Mensagem) -> ResultadoEnvio: ...


class CanalRegistro:
    """Não envia nada: só registra. Usado enquanto o WhatsApp oficial não está aprovado."""

    nome = "registro"

    def enviar(self, mensagem: Mensagem) -> ResultadoEnvio:
        return ResultadoEnvio(
            "registrado", "Só registrada: o envio pelo WhatsApp ainda não está ligado."
        )


def obter_canal() -> Canal:
    escolhido = obter_config().cobranca_canal
    if escolhido == "registro":
        return CanalRegistro()
    raise ValueError(f"Canal de cobrança desconhecido: {escolhido}")
