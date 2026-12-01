"""Códigos de 6 dígitos que mudam a cada 30 s (TOTP, RFC 6238), os mesmos do Google
Authenticator, Authy, Microsoft Authenticator e afins.

Funções puras: o "agora" chega como parâmetro, para os testes controlarem o relógio.
A implementação é curta (HMAC-SHA1 da biblioteca padrão) e conferida com os vetores
oficiais da RFC em tests/test_dois_fatores.py.
"""

import base64
import hashlib
import hmac
import io
import secrets
import struct
from datetime import datetime
from urllib.parse import quote, urlencode

import segno

PERIODO = 30  # segundos
DIGITOS = 6
# Aceita o código do intervalo anterior e do seguinte (relógio do celular adiantado ou atrasado
# até ~30 s, ou o código digitado na virada do intervalo).
JANELA = 1


def gerar_segredo() -> str:
    """Segredo novo em base32 (160 bits, o tamanho recomendado pela RFC 4226)."""
    return base64.b32encode(secrets.token_bytes(20)).decode("ascii")


def _bytes(segredo: str) -> bytes:
    limpo = segredo.replace(" ", "").upper()
    return base64.b32decode(limpo + "=" * (-len(limpo) % 8))


def passo_de(momento: datetime) -> int:
    """Número do intervalo de 30 s em que o momento cai (contado desde 01/01/1970 UTC)."""
    return int(momento.timestamp()) // PERIODO


def codigo_do_passo(segredo: str, passo: int, digitos: int = DIGITOS) -> str:
    resumo = hmac.new(_bytes(segredo), struct.pack(">Q", passo), hashlib.sha1).digest()
    deslocamento = resumo[-1] & 0x0F
    numero = struct.unpack(">I", resumo[deslocamento : deslocamento + 4])[0] & 0x7FFFFFFF
    return str(numero % 10**digitos).zfill(digitos)


def codigo(segredo: str, momento: datetime) -> str:
    return codigo_do_passo(segredo, passo_de(momento))


def conferir(
    segredo: str, digitado: str, momento: datetime, ultimo_passo: int | None = None
) -> int | None:
    """Devolve o passo do código, se ele vale agora; senão None.

    Código de um passo igual ou anterior a `ultimo_passo` (já usado) é recusado: quem viu o
    código por cima do ombro não consegue reaproveitá-lo.
    """
    digitado = "".join(c for c in digitado if c.isdigit())
    if len(digitado) != DIGITOS:
        return None
    atual = passo_de(momento)
    for passo in range(atual - JANELA, atual + JANELA + 1):
        if ultimo_passo is not None and passo <= ultimo_passo:
            continue
        if hmac.compare_digest(codigo_do_passo(segredo, passo), digitado):
            return passo
    return None


def uri(segredo: str, conta: str, emissor: str) -> str:
    """Endereço otpauth:// que o aplicativo lê pelo QR code."""
    rotulo = f"{quote(emissor, safe='')}:{quote(conta, safe='@')}"
    parametros = urlencode(
        {
            "secret": segredo,
            "issuer": emissor,
            "algorithm": "SHA1",
            "digits": DIGITOS,
            "period": PERIODO,
        },
        quote_via=quote,
    )
    return f"otpauth://totp/{rotulo}?{parametros}"


def qr_svg(texto: str) -> str:
    """QR code em SVG (gerado aqui no servidor: o segredo não passa por serviço de terceiros)."""
    saida = io.BytesIO()
    segno.make(texto, error="m").save(
        saida, kind="svg", border=2, xmldecl=False, omitsize=True, dark="#0A0940"
    )
    return saida.getvalue().decode("utf-8")


def segredo_legivel(segredo: str) -> str:
    """Segredo em grupos de 4, para digitar à mão no aplicativo."""
    return " ".join(segredo[i : i + 4] for i in range(0, len(segredo), 4))
