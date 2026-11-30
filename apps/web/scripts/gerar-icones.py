"""Gera os ícones do sistema instalável a partir de public/logo.png.

Os PNGs ficam no git (public/icones/ e src/app/apple-icon.png); rode de novo só se o logo mudar.
Usa o Pillow que a API já tem:

    cd apps/web && uv run --project ../api python scripts/gerar-icones.py
"""

from pathlib import Path

from PIL import Image

WEB = Path(__file__).resolve().parent.parent
NAVY = (10, 9, 64, 255)  # #0A0940

logo = Image.open(WEB / "public" / "logo.png").convert("RGBA")


def icone(tamanho: int, fundo: tuple | None, fracao: float) -> Image.Image:
    """Logo (circular) centralizado ocupando `fracao` do lado; fundo navy ou transparente."""
    tela = Image.new("RGBA", (tamanho, tamanho), fundo or (0, 0, 0, 0))
    lado = round(tamanho * fracao)
    marca = logo.resize((lado, lado), Image.Resampling.LANCZOS)
    deslocamento = (tamanho - lado) // 2
    tela.alpha_composite(marca, (deslocamento, deslocamento))
    return tela


saida = WEB / "public" / "icones"
saida.mkdir(exist_ok=True)
for tamanho in (192, 512):
    # "any": o próprio círculo amarelo, sem fundo
    icone(tamanho, None, 1.0).save(saida / f"sistema-{tamanho}.png", optimize=True)
    # "maskable": fundo navy até a borda e o logo dentro da zona segura (círculo de 80%)
    icone(tamanho, NAVY, 0.78).save(saida / f"sistema-maskable-{tamanho}.png", optimize=True)

# iPhone (apple-touch-icon): sem transparência (o iOS pintaria de preto) e cantos arredondados pelo
# próprio iOS.
icone(180, NAVY, 0.86).convert("RGB").save(WEB / "src" / "app" / "apple-icon.png", optimize=True)
