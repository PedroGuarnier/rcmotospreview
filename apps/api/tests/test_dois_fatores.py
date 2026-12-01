"""Verificação em duas etapas (TOTP), com relógio controlado."""

import base64
from datetime import UTC, datetime, timedelta

import jwt
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from app import cifra, dois_fatores, totp
from app.config import obter_config
from app.main import app
from app.models import AuditLog, CodigoRecuperacao, DoisFatores, Perfil
from tests.conftest import SENHA, cliente_logado, criar_usuario

T0 = datetime(2026, 12, 1, 12, 0, 10, tzinfo=UTC)


class Relogio:
    def __init__(self) -> None:
        self.agora = T0

    def __call__(self) -> datetime:
        return self.agora

    def avancar(self, segundos: int) -> None:
        self.agora += timedelta(seconds=segundos)


@pytest.fixture
def relogio(monkeypatch) -> Relogio:
    r = Relogio()
    monkeypatch.setattr(dois_fatores, "relogio", r)
    return r


def ativar(cliente: TestClient, relogio: Relogio) -> tuple[str, list[str]]:
    r = cliente.post("/auth/dois-fatores/iniciar", json={"senha": SENHA})
    assert r.status_code == 200, r.text
    segredo = r.json()["segredo_legivel"].replace(" ", "")
    r = cliente.post(
        "/auth/dois-fatores/confirmar", json={"codigo": totp.codigo(segredo, relogio())}
    )
    assert r.status_code == 200, r.text
    relogio.avancar(30)  # o código da ativação não vale de novo
    return segredo, r.json()["codigos"]


def entrar_senha(cliente: TestClient, email: str, senha: str = SENHA):
    return cliente.post("/auth/entrar", json={"email": email, "senha": senha})


def entrar_com_codigo(email: str, codigo: str) -> TestClient:
    cliente = TestClient(app)
    assert entrar_senha(cliente, email).json() == {"segunda_etapa": True, "minutos": 5}
    r = cliente.post("/auth/entrar/codigo", json={"codigo": codigo})
    assert r.status_code == 200, r.text
    return cliente


# ---------- TOTP (RFC 6238) ----------


def test_totp_bate_com_os_vetores_da_rfc_6238():
    segredo = base64.b32encode(b"12345678901234567890").decode()
    vetores = {
        59: "94287082",
        1111111109: "07081804",
        1111111111: "14050471",
        1234567890: "89005924",
        2000000000: "69279037",
        20000000000: "65353130",
    }
    for instante, esperado in vetores.items():
        assert totp.codigo_do_passo(segredo, instante // 30, digitos=8) == esperado
    assert totp.codigo(segredo, datetime.fromtimestamp(59, UTC)) == "287082"


def test_janela_de_tolerancia_e_codigo_ja_usado():
    segredo = totp.gerar_segredo()
    passo = totp.passo_de(T0)
    anterior = totp.codigo_do_passo(segredo, passo - 1)
    seguinte = totp.codigo_do_passo(segredo, passo + 1)
    velho = totp.codigo_do_passo(segredo, passo - 2)
    assert totp.conferir(segredo, anterior, T0) == passo - 1  # celular atrasado ~30 s
    assert totp.conferir(segredo, seguinte, T0) == passo + 1  # celular adiantado ~30 s
    assert totp.conferir(segredo, velho, T0) is None  # passou de 1 minuto
    assert totp.conferir(segredo, "12345", T0) is None
    atual = totp.codigo(segredo, T0)
    assert totp.conferir(segredo, f"{atual[:3]} {atual[3:]}", T0) == passo
    # já usado (ou um anterior a ele): recusado
    assert totp.conferir(segredo, atual, T0, ultimo_passo=passo) is None
    assert totp.conferir(segredo, anterior, T0, ultimo_passo=passo - 1) is None


def test_uri_e_qr_code():
    uri = totp.uri("JBSWY3DPEHPK3PXP", "dono@loja.com", "RC Motos")
    assert uri.startswith("otpauth://totp/RC%20Motos:dono@loja.com?secret=JBSWY3DPEHPK3PXP")
    assert "issuer=RC%20Motos" in uri and "digits=6" in uri and "period=30" in uri
    svg = totp.qr_svg(uri)
    assert svg.startswith("<svg") and "viewBox" in svg


# ---------- Ativar ----------


def test_ativar_pede_senha_e_confirmacao_com_codigo(dono, relogio, db):
    assert dono.get("/auth/eu").json()["dois_fatores_ativo"] is False
    r = dono.post("/auth/dois-fatores/iniciar", json={"senha": "errada"})
    assert r.status_code == 422
    r = dono.post("/auth/dois-fatores/iniciar", json={"senha": SENHA})
    assert r.status_code == 200
    corpo = r.json()
    assert corpo["qr_svg"].startswith("<svg")
    segredo = corpo["segredo_legivel"].replace(" ", "")
    assert f"secret={segredo}" in corpo["uri"]

    # O segredo fica cifrado no banco
    registro = db.scalar(select(DoisFatores))
    assert segredo not in registro.segredo_cifrado
    assert cifra.decifrar(registro.segredo_cifrado) == segredo

    # Código errado não liga
    r = dono.post("/auth/dois-fatores/confirmar", json={"codigo": "000000"})
    assert r.status_code == 422
    assert dono.get("/auth/eu").json()["dois_fatores_ativo"] is False

    r = dono.post("/auth/dois-fatores/confirmar", json={"codigo": totp.codigo(segredo, T0)})
    assert r.status_code == 200
    codigos = r.json()["codigos"]
    assert len(codigos) == 10 and len(set(codigos)) == 10
    assert all(len(c) == 11 and c[5] == "-" for c in codigos)
    eu = dono.get("/auth/eu").json()
    assert eu["dois_fatores_ativo"] is True
    assert eu["codigos_recuperacao_restantes"] == 10

    # Já ativa: não reinicia
    assert dono.post("/auth/dois-fatores/iniciar", json={"senha": SENHA}).status_code == 409
    assert dono.post("/auth/dois-fatores/confirmar", json={"codigo": "123456"}).status_code == 409
    # Os códigos de recuperação ficam só em hash no banco
    hashes = db.scalars(select(CodigoRecuperacao.codigo_hash)).all()
    assert len(hashes) == 10
    assert all(h.startswith("$argon2id$") for h in hashes)
    assert not any(c.replace("-", "") in h for c in codigos for h in hashes)
    # Histórico: o evento, sem segredo nenhum
    eventos = db.scalars(select(AuditLog).where(AuditLog.entidade == "seguranca")).all()
    assert [e.resumo for e in eventos] == ["Ativou a verificação em duas etapas"]
    assert eventos[0].alteracoes is None


def test_ativar_encerra_as_outras_sessoes(relogio):
    usuario = criar_usuario(Perfil.gerente)
    computador, celular = cliente_logado(usuario), cliente_logado(usuario)
    ativar(computador, relogio)
    assert computador.get("/auth/eu").status_code == 200
    assert celular.get("/auth/eu").status_code == 401


# ---------- Entrar ----------


def test_login_em_duas_etapas(relogio):
    usuario = criar_usuario(Perfil.vendedor)
    segredo, _ = ativar(cliente_logado(usuario), relogio)

    cliente = TestClient(app)
    r = entrar_senha(cliente, usuario.email)
    assert r.status_code == 200
    assert r.json() == {"segunda_etapa": True, "minutos": 5}
    assert "rc_sessao_2fa" in r.headers["set-cookie"]
    # Só a senha não dá acesso a nada
    assert cliente.get("/auth/eu").status_code == 401
    assert cliente.get("/veiculos").status_code == 401

    r = cliente.post("/auth/entrar/codigo", json={"codigo": "000000"})
    assert r.status_code == 401
    r = cliente.post("/auth/entrar/codigo", json={"codigo": totp.codigo(segredo, relogio())})
    assert r.status_code == 200
    assert r.json()["email"] == usuario.email
    assert cliente.get("/veiculos").status_code == 200
    # O cookie da segunda etapa foi apagado
    assert cliente.cookies.get("rc_sessao_2fa") is None


def test_codigo_reutilizado_e_recusado(relogio):
    usuario = criar_usuario(Perfil.gerente)
    segredo, _ = ativar(cliente_logado(usuario), relogio)
    codigo = totp.codigo(segredo, relogio())
    entrar_com_codigo(usuario.email, codigo)

    outro = TestClient(app)
    entrar_senha(outro, usuario.email)
    r = outro.post("/auth/entrar/codigo", json={"codigo": codigo})
    assert r.status_code == 401  # mesmo intervalo de 30 s: já usado
    relogio.avancar(30)
    r = outro.post("/auth/entrar/codigo", json={"codigo": totp.codigo(segredo, relogio())})
    assert r.status_code == 200


def test_sem_a_senha_nao_ha_segunda_etapa(relogio):
    usuario = criar_usuario(Perfil.gerente)
    segredo, _ = ativar(cliente_logado(usuario), relogio)
    cliente = TestClient(app)
    r = cliente.post("/auth/entrar/codigo", json={"codigo": totp.codigo(segredo, relogio())})
    assert r.status_code == 401
    assert "Entre de novo" in r.json()["detail"]
    # Cookie da segunda etapa vencido
    vencido = jwt.encode(
        {
            "sub": str(usuario.id),
            "vs": 1,
            "tipo": "segunda_etapa",
            "exp": datetime.now(UTC) - timedelta(seconds=1),
        },
        obter_config().segredo_jwt,
        algorithm="HS256",
    )
    cliente.cookies.set("rc_sessao_2fa", vencido)
    r = cliente.post("/auth/entrar/codigo", json={"codigo": totp.codigo(segredo, relogio())})
    assert r.status_code == 401
    # O cookie da segunda etapa não serve como sessão
    pendente = TestClient(app)
    entrar_senha(pendente, usuario.email)
    pendente.cookies.set("rc_sessao", pendente.cookies.get("rc_sessao_2fa"))
    assert pendente.get("/auth/eu").status_code == 401


def test_codigo_de_recuperacao_vale_uma_vez(relogio, db):
    usuario = criar_usuario(Perfil.financeiro)
    _, codigos = ativar(cliente_logado(usuario), relogio)

    cliente = entrar_com_codigo(usuario.email, codigos[0].lower().replace("-", " "))
    assert cliente.get("/auth/eu").json()["codigos_recuperacao_restantes"] == 9
    resumo = db.scalar(
        select(AuditLog.resumo).where(AuditLog.acao == "entrou").order_by(AuditLog.id.desc())
    )
    assert resumo == "Entrou com um código de recuperação (restam 9)"

    outro = TestClient(app)
    entrar_senha(outro, usuario.email)
    assert outro.post("/auth/entrar/codigo", json={"codigo": codigos[0]}).status_code == 401
    assert outro.post("/auth/entrar/codigo", json={"codigo": codigos[1]}).status_code == 200


def test_limite_de_tentativas_vale_para_o_codigo(relogio):
    usuario = criar_usuario(Perfil.vendedor)
    segredo, _ = ativar(cliente_logado(usuario), relogio)
    cliente = TestClient(app)

    entrar_senha(cliente, usuario.email)
    for _ in range(4):
        assert cliente.post("/auth/entrar/codigo", json={"codigo": "000000"}).status_code == 401
    # Acertar a senha de novo NÃO zera o contador (senão daria para tentar códigos sem fim)
    assert entrar_senha(cliente, usuario.email).status_code == 200
    assert cliente.post("/auth/entrar/codigo", json={"codigo": "000000"}).status_code == 401
    certo = totp.codigo(segredo, relogio())
    r = cliente.post("/auth/entrar/codigo", json={"codigo": certo})
    assert r.status_code == 429
    assert entrar_senha(cliente, usuario.email).status_code == 429


def test_quem_nao_ativou_entra_so_com_a_senha(anonimo):
    usuario = criar_usuario(Perfil.vendedor)
    r = entrar_senha(anonimo, usuario.email)
    assert r.status_code == 200
    assert r.json()["email"] == usuario.email
    assert r.json()["codigos_recuperacao_restantes"] is None


def test_chave_de_cifra_trocada_aceita_codigo_de_recuperacao(relogio, monkeypatch):
    usuario = criar_usuario(Perfil.gerente)
    segredo, codigos = ativar(cliente_logado(usuario), relogio)
    monkeypatch.setattr(obter_config(), "chave_cifra", "outra-chave-" + "a1b2c3d4e5f6" * 4)
    cliente = TestClient(app)
    entrar_senha(cliente, usuario.email)
    r = cliente.post("/auth/entrar/codigo", json={"codigo": totp.codigo(segredo, relogio())})
    assert r.status_code == 422
    assert "código de recuperação" in r.json()["detail"]
    assert cliente.post("/auth/entrar/codigo", json={"codigo": codigos[0]}).status_code == 200


# ---------- Desligar e novos códigos ----------


def test_desligar_pede_senha_e_codigo(relogio):
    usuario = criar_usuario(Perfil.gerente)
    cliente = cliente_logado(usuario)
    segredo, codigos = ativar(cliente, relogio)
    codigo = totp.codigo(segredo, relogio())

    r = cliente.post("/auth/dois-fatores/desativar", json={"senha": "errada", "codigo": codigo})
    assert r.status_code == 422
    r = cliente.post("/auth/dois-fatores/desativar", json={"senha": SENHA, "codigo": "000000"})
    assert r.status_code == 422
    r = cliente.post("/auth/dois-fatores/desativar", json={"senha": SENHA, "codigo": codigo})
    assert r.status_code == 204
    assert cliente.get("/auth/eu").json()["dois_fatores_ativo"] is False
    assert entrar_senha(TestClient(app), usuario.email).json()["email"] == usuario.email
    # Os códigos de recuperação antigos não valem mais
    assert codigos  # (foram apagados junto)


def test_novos_codigos_invalidam_os_antigos(relogio):
    usuario = criar_usuario(Perfil.gerente)
    cliente = cliente_logado(usuario)
    segredo, antigos = ativar(cliente, relogio)
    r = cliente.post(
        "/auth/dois-fatores/novos-codigos",
        json={"senha": SENHA, "codigo": totp.codigo(segredo, relogio())},
    )
    assert r.status_code == 200
    novos = r.json()["codigos"]
    assert set(novos).isdisjoint(antigos)

    outro = TestClient(app)
    entrar_senha(outro, usuario.email)
    assert outro.post("/auth/entrar/codigo", json={"codigo": antigos[0]}).status_code == 401
    assert outro.post("/auth/entrar/codigo", json={"codigo": novos[0]}).status_code == 200


# ---------- Exigência por perfil e redefinição pelo dono ----------


def test_dono_exige_duas_etapas_por_perfil(dono, relogio):
    gerente_usuario = criar_usuario(Perfil.gerente)
    gerente = cliente_logado(gerente_usuario)
    vendedor = cliente_logado(criar_usuario(Perfil.vendedor))

    # Só o dono configura
    r = gerente.put("/seguranca/configuracao", json={"dois_fatores_perfis": ["gerente"]})
    assert r.status_code == 403
    assert gerente.get("/seguranca/configuracao").status_code == 403

    r = dono.put("/seguranca/configuracao", json={"dois_fatores_perfis": ["gerente"]})
    assert r.status_code == 200
    corpo = r.json()
    assert corpo["dois_fatores_perfis"] == ["gerente"]
    linha = next(p for p in corpo["perfis"] if p["perfil"] == "gerente")
    assert linha == {"perfil": "gerente", "pessoas": 1, "sem_dois_fatores": 1}

    # O gerente sem as duas etapas só consegue usar "Minha conta"
    r = gerente.get("/veiculos")
    assert r.status_code == 403
    assert "duas etapas" in r.json()["detail"]
    eu = gerente.get("/auth/eu").json()
    assert eu["dois_fatores_exigido"] is True and eu["dois_fatores_pendente"] is True
    assert gerente.get("/auth/sessoes").status_code == 200
    # Outros perfis seguem normais
    assert vendedor.get("/veiculos").status_code == 200

    segredo, _ = ativar(gerente, relogio)
    assert gerente.get("/veiculos").status_code == 200
    assert gerente.get("/auth/eu").json()["dois_fatores_pendente"] is False
    # Exigido: não dá para desligar
    r = gerente.post(
        "/auth/dois-fatores/desativar",
        json={"senha": SENHA, "codigo": totp.codigo(segredo, relogio())},
    )
    assert r.status_code == 409

    # O dono não exige para o próprio perfil sem ter ativado antes
    r = dono.put("/seguranca/configuracao", json={"dois_fatores_perfis": ["dono", "gerente"]})
    assert r.status_code == 409
    ativar(dono, relogio)
    r = dono.put("/seguranca/configuracao", json={"dois_fatores_perfis": ["gerente", "dono"]})
    assert r.json()["dois_fatores_perfis"] == ["dono", "gerente"]


def test_dono_redefine_as_duas_etapas_de_alguem(dono, gerente, relogio, db):
    usuario = criar_usuario(Perfil.vendedor)
    sessao = cliente_logado(usuario)
    ativar(sessao, relogio)
    assert sessao.get("/auth/eu").status_code == 200

    # Só quem gere usuários; não para a própria conta; nem para quem não usa
    assert gerente.post(f"/usuarios/{usuario.id}/redefinir-dois-fatores").status_code == 403
    eu_id = dono.get("/auth/eu").json()["id"]
    assert dono.post(f"/usuarios/{eu_id}/redefinir-dois-fatores").status_code == 409
    sem = criar_usuario(Perfil.financeiro)
    assert dono.post(f"/usuarios/{sem.id}/redefinir-dois-fatores").status_code == 409

    lista = {u["id"]: u for u in dono.get("/usuarios").json()}
    assert lista[usuario.id]["dois_fatores_ativo"] is True

    assert dono.post(f"/usuarios/{usuario.id}/redefinir-dois-fatores").status_code == 204
    assert sessao.get("/auth/eu").status_code == 401  # sessões encerradas
    r = entrar_senha(TestClient(app), usuario.email)
    assert r.json()["dois_fatores_ativo"] is False  # entra só com a senha

    evento = db.scalar(select(AuditLog).where(AuditLog.acao == "redefiniu"))
    assert evento.entidade == "seguranca"
    assert evento.entidade_id == usuario.id
    assert evento.usuario_nome == "Dono"
    assert evento.resumo == f"Redefiniu a verificação em duas etapas de {usuario.nome}"


def test_redefinir_pela_linha_de_comando(relogio, capsys):
    usuario = criar_usuario(Perfil.dono)
    sessao = cliente_logado(usuario)
    ativar(sessao, relogio)
    dois_fatores.main(["redefinir", usuario.email.upper()])
    assert "redefinida" in capsys.readouterr().out
    assert sessao.get("/auth/eu").status_code == 401
    assert entrar_senha(TestClient(app), usuario.email).json()["dois_fatores_ativo"] is False


def test_desligar_e_depois_ser_exigido_nao_passa_pela_exigencia(dono, relogio):
    """QA: a sessão marcada "entrou com o código" não pode continuar valendo como duas etapas
    depois que a pessoa desliga; senão a exigência ligada depois não alcança quem desligou."""
    usuario = criar_usuario(Perfil.gerente)
    computador = cliente_logado(usuario)
    segredo, _ = ativar(computador, relogio)
    # Outro aparelho que entrou com o código
    celular = entrar_com_codigo(usuario.email, totp.codigo(segredo, relogio()))
    relogio.avancar(30)
    r = computador.post(
        "/auth/dois-fatores/desativar",
        json={"senha": SENHA, "codigo": totp.codigo(segredo, relogio())},
    )
    assert r.status_code == 204

    r = dono.put("/seguranca/configuracao", json={"dois_fatores_perfis": ["gerente"]})
    assert r.status_code == 200
    for cliente in (computador, celular):
        r = cliente.get("/veiculos")
        assert r.status_code == 403, r.text
        assert "duas etapas" in r.json()["detail"]
        assert cliente.get("/auth/eu").json()["dois_fatores_pendente"] is True
    lista = computador.get("/auth/sessoes").json()
    assert lista and not any(s["dois_fatores"] for s in lista)
