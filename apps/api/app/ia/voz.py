"""Áudio para o assistente: a pessoa fala e o texto entra na conversa como se tivesse digitado.

A transcrição é do Whisper no Groq (`/openai/v1/audio/transcriptions`), com a mesma chave
`GROQ_API_KEY` das perguntas, qualquer que seja o `IA_PROVEDOR` (o Claude não transcreve
áudio). Sem a chave, o microfone não aparece. O áudio não é gravado no servidor: vai para o
Groq e só o texto volta. Daí em diante é uma mensagem comum: o motor de regras lê, mostra a
ficha e nada é gravado sem o "sim".

O `prompt` do Whisper puxa a escrita para o jeito da loja (placa, CPF, valores com R$,
"12x de"), e leva os modelos que estão à venda para os nomes saírem certos.
Testado com transporte falso (`httpx.MockTransport`), sem rede.
"""

import re
from dataclasses import dataclass
from typing import Literal

import httpx

from app.config import obter_config

GROQ_TRANSCRICAO = "https://api.groq.com/openai/v1/audio/transcriptions"
MODELO_PADRAO = "whisper-large-v3"
TIMEOUT = 30.0
LIMITE_BYTES = 8 * 1024 * 1024  # uns 8 minutos de áudio de celular; a tela para em 2
TIPOS = {
    "audio/webm": "webm",
    "audio/ogg": "ogg",
    "audio/mp4": "m4a",
    "audio/x-m4a": "m4a",
    "audio/aac": "m4a",
    "audio/mpeg": "mp3",
    "audio/wav": "wav",
    "audio/x-wav": "wav",
}
PROMPT_BASE = (
    "RC Motos, loja de motos e carros. Vendi a Honda CG 160 Fan placa ABC1D23 para o João "
    "da Silva, CPF 123.456.789-09, por R$ 14.900, com R$ 3.000 de entrada e 12x de R$ 1.150, "
    "primeira parcela dia 10/01. À vista no Pix, financiado pelo banco, parcelado na loja."
)
# O que o Whisper costuma "ouvir" no silêncio ou no ruído (vem das legendas de treino).
_ALUCINACOES = re.compile(
    r"^\W*(?:legendas? (?:pela comunidade|por).*|amara\.org.*|obrigad[oa]\.?|"
    r"tchau\.?|inscreva-se.*|\.+|…)\W*$",
    re.IGNORECASE,
)

TipoErro = Literal["desligada", "vazio", "grande", "formato", "limite", "chave", "fora_do_ar"]
MENSAGENS: dict[TipoErro, str] = {
    "desligada": "O áudio não está ligado neste sistema.",
    "vazio": "Não deu para entender o áudio. Tente de novo, mais perto do microfone.",
    "grande": "O áudio ficou grande demais. Grave em partes menores.",
    "formato": "Este formato de áudio não é aceito.",
    "limite": "Muitos áudios em pouco tempo. Espere um minuto e tente de novo.",
    "chave": "O serviço de áudio recusou a chave. Avise o administrador.",
    "fora_do_ar": "O serviço de áudio não respondeu. Tente de novo ou escreva a mensagem.",
}


class ErroVoz(Exception):
    def __init__(self, tipo: TipoErro, detalhe: str = ""):
        super().__init__(f"{tipo}: {detalhe}" if detalhe else tipo)
        self.tipo = tipo
        self.mensagem = MENSAGENS[tipo]


def voz_ligada() -> bool:
    return bool(obter_config().groq_api_key.strip())


def tipo_base(tipo: str | None) -> str:
    """ "audio/webm;codecs=opus" → "audio/webm"."""
    return (tipo or "").split(";")[0].strip().lower()


def montar_prompt(modelos: list[str]) -> str:
    """Base + modelos do estoque. O Whisper só olha os últimos 224 tokens do prompt."""
    extra = ", ".join(dict.fromkeys(m.strip() for m in modelos if m.strip()))
    texto = f"{PROMPT_BASE} Estoque: {extra}." if extra else PROMPT_BASE
    return texto[:700]


@dataclass
class Transcritor:
    chave: str
    modelo: str
    http: httpx.Client

    def transcrever(self, conteudo: bytes, tipo: str, prompt: str = PROMPT_BASE) -> str:
        base = tipo_base(tipo)
        if base not in TIPOS:
            raise ErroVoz("formato", base)
        if not conteudo:
            raise ErroVoz("vazio")
        if len(conteudo) > LIMITE_BYTES:
            raise ErroVoz("grande")
        try:
            resposta = self.http.post(
                GROQ_TRANSCRICAO,
                headers={"Authorization": f"Bearer {self.chave}"},
                files={"file": (f"audio.{TIPOS[base]}", conteudo, base)},
                data={
                    "model": self.modelo,
                    "language": "pt",
                    "response_format": "json",
                    "temperature": "0",
                    "prompt": prompt,
                },
                timeout=TIMEOUT,
            )
        except httpx.TimeoutException as exc:
            raise ErroVoz("fora_do_ar", "tempo") from exc
        except httpx.HTTPError as exc:
            raise ErroVoz("fora_do_ar", type(exc).__name__) from exc
        if resposta.status_code == 429:
            raise ErroVoz("limite")
        if resposta.status_code in (401, 403):
            raise ErroVoz("chave")
        if resposta.status_code == 413:
            raise ErroVoz("grande")
        if resposta.status_code == 400:
            # áudio curto demais, corrompido ou num formato que o Groq não abre
            raise ErroVoz("vazio", resposta.text[:200])
        if resposta.status_code >= 300:
            raise ErroVoz("fora_do_ar", f"HTTP {resposta.status_code}")
        try:
            texto = str(resposta.json().get("text") or "")
        except ValueError as exc:
            raise ErroVoz("fora_do_ar", "resposta sem JSON") from exc
        return limpar(texto)


def limpar(texto: str) -> str:
    texto = " ".join(texto.split())
    if not texto or _ALUCINACOES.match(texto):
        raise ErroVoz("vazio")
    return texto


_HTTP: httpx.Client | None = None


def transcritor() -> Transcritor | None:
    """Dependência do FastAPI: o transcritor configurado, ou None sem a chave do Groq."""
    global _HTTP
    cfg = obter_config()
    chave = cfg.groq_api_key.strip()
    if not chave:
        return None
    if _HTTP is None:
        _HTTP = httpx.Client(timeout=TIMEOUT)
    return Transcritor(chave, cfg.voz_modelo.strip() or MODELO_PADRAO, _HTTP)
