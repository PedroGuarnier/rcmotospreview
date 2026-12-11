"""Áudio no assistente: transcrição pelo Whisper do Groq, sempre com transporte falso."""

import httpx
import pytest
from sqlalchemy import select

from app.db import SessionLocal
from app.ia import voz
from app.main import app
from app.models import AuditLog

WEBM = b"\x1aE\xdf\xa3" + b"\x00" * 64  # o conteúdo não importa para o transporte falso


class WhisperFalso:
    def __init__(self, resposta: httpx.Response | Exception | None = None):
        self.resposta = resposta or httpx.Response(200, json={"text": " Vendi a CG pro João. "})
        self.pedidos: list[httpx.Request] = []

    def __call__(self, pedido: httpx.Request) -> httpx.Response:
        self.pedidos.append(pedido)
        if isinstance(self.resposta, Exception):
            raise self.resposta
        return self.resposta


def transcritor(falso: WhisperFalso) -> voz.Transcritor:
    http = httpx.Client(transport=httpx.MockTransport(falso))
    return voz.Transcritor("chave-falsa", voz.MODELO_PADRAO, http)


def test_transcreve_e_limpa_o_texto():
    falso = WhisperFalso()
    texto = transcritor(falso).transcrever(WEBM, "audio/webm;codecs=opus", "Estoque: Honda CG 160.")
    assert texto == "Vendi a CG pro João."
    pedido = falso.pedidos[0]
    assert str(pedido.url) == voz.GROQ_TRANSCRICAO
    assert pedido.headers["authorization"] == "Bearer chave-falsa"
    corpo = pedido.content
    assert b'name="model"' in corpo and voz.MODELO_PADRAO.encode() in corpo
    assert b'name="language"' in corpo and b"Estoque: Honda CG 160." in corpo
    assert b'filename="audio.webm"' in corpo


@pytest.mark.parametrize(
    ("resposta", "tipo"),
    [
        (httpx.Response(200, json={"text": "Legendas pela comunidade Amara.org"}), "vazio"),
        (httpx.Response(200, json={"text": "  "}), "vazio"),
        (httpx.Response(200, json={"text": "Obrigado."}), "vazio"),
        (httpx.Response(429, json={}), "limite"),
        (httpx.Response(401, json={}), "chave"),
        (httpx.Response(413, json={}), "grande"),
        (httpx.Response(400, json={"error": "too short"}), "vazio"),
        (httpx.Response(500, json={}), "fora_do_ar"),
        (httpx.Response(200, text="oops"), "fora_do_ar"),
        (httpx.ConnectTimeout("tempo"), "fora_do_ar"),
    ],
)
def test_erros_viram_tipo(resposta, tipo):
    with pytest.raises(voz.ErroVoz) as erro:
        transcritor(WhisperFalso(resposta)).transcrever(WEBM, "audio/webm")
    assert erro.value.tipo == tipo
    assert erro.value.mensagem == voz.MENSAGENS[tipo]


def test_recusa_antes_de_chamar():
    falso = WhisperFalso()
    t = transcritor(falso)
    with pytest.raises(voz.ErroVoz, match="formato"):
        t.transcrever(WEBM, "video/mp4")
    with pytest.raises(voz.ErroVoz, match="vazio"):
        t.transcrever(b"", "audio/ogg")
    with pytest.raises(voz.ErroVoz, match="grande"):
        t.transcrever(b"\x00" * (voz.LIMITE_BYTES + 1), "audio/mp4")
    assert falso.pedidos == []


def test_prompt_leva_os_modelos_sem_repetir_e_com_limite():
    prompt = voz.montar_prompt(["Honda CG 160", "Honda CG 160", " ", "Yamaha Fazer 250"])
    assert prompt.endswith("Estoque: Honda CG 160, Yamaha Fazer 250.")
    assert voz.montar_prompt([]) == voz.PROMPT_BASE
    assert len(voz.montar_prompt([f"Modelo {i}" for i in range(200)])) <= 700


@pytest.fixture
def whisper():
    falso = WhisperFalso()
    app.dependency_overrides[voz.transcritor] = lambda: transcritor(falso)
    yield falso
    app.dependency_overrides.pop(voz.transcritor, None)


def enviar(api, conteudo: bytes = WEBM, tipo: str = "audio/webm;codecs=opus"):
    return api.post("/assistente/audio", files={"arquivo": ("audio.webm", conteudo, tipo)})


def test_rota_devolve_o_texto_e_nao_grava_nada(dono, whisper):
    from tests.conftest import novo_veiculo

    novo_veiculo(dono, marca="Honda", modelo="CG 160 Fan", situacao="a_venda")
    with SessionLocal() as db:
        antes = db.scalar(select(AuditLog.id).order_by(AuditLog.id.desc()).limit(1))
    r = enviar(dono)
    assert r.status_code == 200, r.text
    assert r.json() == {"texto": "Vendi a CG pro João."}
    assert b"Honda CG 160 Fan" in whisper.pedidos[0].content  # o estoque vai no prompt
    with SessionLocal() as db:  # transcrever não é ação: o Histórico fica igual
        assert db.scalar(select(AuditLog.id).order_by(AuditLog.id.desc()).limit(1)) == antes


def test_rota_mapeia_os_erros(dono, whisper):
    whisper.resposta = httpx.Response(429, json={})
    r = enviar(dono)
    assert r.status_code == 429 and r.json()["detail"] == voz.MENSAGENS["limite"]
    whisper.resposta = httpx.Response(200, json={"text": "Obrigado."})
    assert enviar(dono).status_code == 422
    assert enviar(dono, tipo="image/png").status_code == 415
    whisper.resposta = httpx.Response(500, json={})
    assert enviar(dono).status_code == 502


def test_sem_chave_o_audio_fica_desligado(dono):
    r = enviar(dono)
    assert r.status_code == 503 and r.json()["detail"] == voz.MENSAGENS["desligada"]
    assert dono.get("/auth/eu").json()["voz_ligada"] is False


def test_vendedor_fala_e_financeiro_sem_ia_nao(vendedor, financeiro, whisper):
    assert enviar(vendedor).status_code == 200
    assert enviar(financeiro).status_code == 403
    assert whisper.pedidos and len(whisper.pedidos) == 1


def test_sem_login(anonimo, whisper):
    assert enviar(anonimo).status_code == 401
    assert whisper.pedidos == []


def test_voz_ligada_com_a_chave(dono, monkeypatch):
    monkeypatch.setattr(voz, "obter_config", lambda: type("C", (), {"groq_api_key": "x"})())
    assert voz.voz_ligada() is True
    assert dono.get("/auth/eu").json()["voz_ligada"] is True
