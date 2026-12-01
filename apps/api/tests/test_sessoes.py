"""Sessões: aparelhos conectados, sair dos outros, sair de verdade."""

from datetime import timedelta

import jwt
from fastapi.testclient import TestClient
from sqlalchemy import select

from app import sessoes
from app.config import obter_config
from app.main import app
from app.models import AuditLog, Perfil, SessaoLogin
from tests.conftest import SENHA, cliente_logado, criar_usuario

CHROME_ANDROID = (
    "Mozilla/5.0 (Linux; Android 14; SM-A146M) AppleWebKit/537.36 (KHTML, like Gecko) "
    "Chrome/131.0.0.0 Mobile Safari/537.36"
)
SAFARI_IPHONE = (
    "Mozilla/5.0 (iPhone; CPU iPhone OS 18_1 like Mac OS X) AppleWebKit/605.1.15 "
    "(KHTML, like Gecko) Version/18.1 Mobile/15E148 Safari/604.1"
)
EDGE_WINDOWS = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) "
    "Chrome/131.0.0.0 Safari/537.36 Edg/131.0.0.0"
)


def logar(email: str, user_agent: str, ip: str | None = None) -> TestClient:
    cabecalhos = {"user-agent": user_agent}
    if ip:
        cabecalhos["x-forwarded-for"] = ip
    cliente = TestClient(app, headers=cabecalhos)
    r = cliente.post("/auth/entrar", json={"email": email, "senha": SENHA})
    assert r.status_code == 200, r.text
    return cliente


def test_dispositivo_e_ip_sem_guardar_o_ip_todo():
    assert sessoes.dispositivo_de(CHROME_ANDROID) == "Chrome no Android"
    assert sessoes.dispositivo_de(SAFARI_IPHONE) == "Safari no iPhone"
    assert sessoes.dispositivo_de(EDGE_WINDOWS) == "Edge no Windows"
    assert sessoes.dispositivo_de(None) == "Aparelho desconhecido"
    assert sessoes.dispositivo_de("curl/8.5") == "curl/8.5"


def test_ip_v4_dentro_de_v6_mostra_so_o_comeco():
    """QA: IPv4 em formato IPv6 (::ffff:a.b.c.d) não pode virar "0:0:x:x"."""

    class Req:
        def __init__(self, xff: str) -> None:
            self.headers = {"x-forwarded-for": xff}
            self.client = None

    assert sessoes.ip_parcial(Req("::ffff:200.150.12.34")) == "200.150.x.x"
    assert sessoes.ip_parcial(Req("não é ip")) is None


def test_lista_as_sessoes_ativas(db):
    usuario = criar_usuario(Perfil.gerente)
    celular = logar(usuario.email, CHROME_ANDROID, "200.150.12.34, 10.0.0.1")
    computador = logar(usuario.email, EDGE_WINDOWS, "2804:14c:5b:1234::1")

    lista = computador.get("/auth/sessoes").json()
    assert [s["dispositivo"] for s in lista] == ["Edge no Windows", "Chrome no Android"]
    assert lista[0]["atual"] is True and lista[1]["atual"] is False
    assert lista[0]["ip_parcial"] == "2804:14c:x:x"
    assert lista[1]["ip_parcial"] == "200.150.x.x"
    assert celular.get("/auth/sessoes").json()[0]["dispositivo"] == "Chrome no Android"
    # Nada do IP completo nem da chave da sessão no banco
    guardadas = db.scalars(select(SessaoLogin)).all()
    assert {s.ip_parcial for s in guardadas} == {"200.150.x.x", "2804:14c:x:x"}
    cookie = computador.cookies.get("rc_sessao")
    assert all(s.chave_hash not in cookie for s in guardadas)
    # Outra pessoa não vê nem encerra as sessões dele
    outro = cliente_logado(criar_usuario(Perfil.vendedor))
    assert len(outro.get("/auth/sessoes").json()) == 1
    assert outro.delete(f"/auth/sessoes/{lista[1]['id']}").status_code == 404


def test_sair_de_todos_os_outros_aparelhos(db):
    usuario = criar_usuario(Perfil.financeiro)
    celular = logar(usuario.email, CHROME_ANDROID)
    tablet = logar(usuario.email, SAFARI_IPHONE)
    computador = logar(usuario.email, EDGE_WINDOWS)

    r = computador.post("/auth/sessoes/encerrar-outras")
    assert r.json() == {"encerradas": 2}
    assert computador.get("/auth/eu").status_code == 200
    assert celular.get("/auth/eu").status_code == 401
    assert tablet.get("/auth/eu").status_code == 401
    assert len(computador.get("/auth/sessoes").json()) == 1
    resumo = db.scalar(select(AuditLog.resumo).where(AuditLog.acao == "encerrou"))
    assert resumo == "Saiu dos outros aparelhos (2)"
    assert computador.post("/auth/sessoes/encerrar-outras").json() == {"encerradas": 0}


def test_encerrar_um_aparelho():
    usuario = criar_usuario(Perfil.vendedor)
    celular = logar(usuario.email, CHROME_ANDROID)
    computador = logar(usuario.email, EDGE_WINDOWS)
    lista = computador.get("/auth/sessoes").json()
    atual, outra = lista[0]["id"], lista[1]["id"]
    assert computador.delete(f"/auth/sessoes/{atual}").status_code == 409
    assert computador.delete(f"/auth/sessoes/{outra}").status_code == 204
    assert celular.get("/auth/eu").status_code == 401
    assert computador.delete(f"/auth/sessoes/{outra}").status_code == 404


def test_sair_encerra_a_sessao_no_servidor():
    usuario = criar_usuario(Perfil.gerente)
    cliente = cliente_logado(usuario)
    cookie = cliente.cookies.get("rc_sessao")
    assert cliente.post("/auth/sair").status_code == 204
    # Mesmo quem guardou o cookie não entra mais com ele
    copia = TestClient(app)
    copia.cookies.set("rc_sessao", cookie)
    assert copia.get("/auth/eu").status_code == 401


def test_trocar_senha_encerra_as_outras_sessoes(db):
    usuario = criar_usuario(Perfil.gerente)
    celular = logar(usuario.email, CHROME_ANDROID)
    computador = logar(usuario.email, EDGE_WINDOWS)
    r = computador.post(
        "/auth/trocar-senha", json={"senha_atual": SENHA, "nova_senha": "nova-senha-123"}
    )
    assert r.status_code == 200
    assert computador.get("/auth/eu").status_code == 200
    assert celular.get("/auth/eu").status_code == 401
    assert [s["dispositivo"] for s in computador.get("/auth/sessoes").json()] == ["Edge no Windows"]
    motivos = db.scalars(select(SessaoLogin.encerrada_motivo)).all()
    assert "senha trocada" in motivos


def test_dono_desativa_e_redefine_senha_derrubam_as_sessoes(dono):
    usuario = criar_usuario(Perfil.vendedor)
    sessao = cliente_logado(usuario)
    r = dono.post(f"/usuarios/{usuario.id}/redefinir-senha", json={"nova_senha": "outra-senha-1"})
    assert r.status_code == 204
    assert sessao.get("/auth/eu").status_code == 401


def test_ultimo_acesso_atualiza_de_tempos_em_tempos(monkeypatch, db):
    usuario = criar_usuario(Perfil.gerente)
    cliente = cliente_logado(usuario)
    inicio = db.scalar(select(SessaoLogin)).ultimo_acesso
    real = sessoes.agora

    monkeypatch.setattr(sessoes, "agora", lambda: real() + timedelta(minutes=2))
    cliente.get("/auth/eu")
    db.expire_all()
    assert db.scalar(select(SessaoLogin)).ultimo_acesso == inicio  # menos de 5 min: não grava

    monkeypatch.setattr(sessoes, "agora", lambda: real() + timedelta(minutes=6))
    cliente.get("/auth/eu")
    db.expire_all()
    assert db.scalar(select(SessaoLogin)).ultimo_acesso > inicio


def test_sessao_expirada_e_token_antigo_nao_valem(monkeypatch):
    usuario = criar_usuario(Perfil.gerente)
    cliente = cliente_logado(usuario)
    real = sessoes.agora
    monkeypatch.setattr(
        sessoes, "agora", lambda: real() + timedelta(hours=obter_config().sessao_horas, seconds=1)
    )
    assert cliente.get("/auth/eu").status_code == 401
    monkeypatch.setattr(sessoes, "agora", real)

    # Cookie no formato antigo (sem a chave da sessão): pede login de novo
    antigo = jwt.encode(
        {"sub": str(usuario.id), "vs": 1}, obter_config().segredo_jwt, algorithm="HS256"
    )
    velho = TestClient(app)
    velho.cookies.set("rc_sessao", antigo)
    assert velho.get("/auth/eu").status_code == 401


def test_sessoes_antigas_sao_apagadas_no_login(monkeypatch, db):
    usuario = criar_usuario(Perfil.gerente)
    cliente_logado(usuario).post("/auth/sair")
    real = sessoes.agora
    monkeypatch.setattr(sessoes, "agora", lambda: real() + timedelta(days=31))
    cliente_logado(usuario)
    assert len(db.scalars(select(SessaoLogin)).all()) == 1
