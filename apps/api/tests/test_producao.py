"""Checagens ao subir em produção (app/producao.py)."""

import pytest

from app import producao
from app.config import Config

SEGREDO = "9f3c1a7be04d52e8c6a1f09b3d7e25c4a8f61b0e9d3c72a5f4e8b1c6d0a9e3f7"
CHAVE = "1b8e5d2c9a7f04e3b6c1d8a5f2e9c07b4a1d6e3f8c5b2a9e0d7c4f1a8b5e2d9c"


def config(**campos) -> Config:
    base = {
        "ambiente": "producao",
        "segredo_jwt": SEGREDO,
        "chave_cifra": CHAVE,
        "site_url": "https://rcmotos.com.br",
        "sistema_url": "https://sistema.rcmotos.com.br",
        "dados_demo": False,
        "procedencia_provedor": "consultarplaca",
        "consultarplaca_email": "loja@rcmotos.com.br",
        "consultarplaca_api_key": "chave",
        "asaas_url": "https://api.asaas.com/v3",
        "asaas_api_key": "chave-asaas",
        "asaas_webhook_token": "f" + SEGREDO[:40],
        "ia_provedor": "groq",
        "groq_api_key": "chave-groq",
    }
    return Config(**{**base, **campos})


def test_configuracao_boa_passa_sem_avisos():
    resultado = producao.checar(config())
    assert resultado.erros == [] and resultado.avisos == []
    producao.aplicar(config())  # não levanta


@pytest.mark.parametrize(
    ("campos", "trecho"),
    [
        ({"segredo_jwt": "a" * 40}, "SEGREDO_JWT repete poucos caracteres"),
        ({"segredo_jwt": "troque-este-segredo-de-producao-123456789"}, "SEGREDO_JWT contém"),
        ({"chave_cifra": "curta"}, "CHAVE_CIFRA tem menos de 32"),
        ({"site_url": ""}, "SITE_URL vazio"),
        ({"site_url": "http://rcmotos.com.br"}, "SITE_URL precisa começar com https://"),
        ({"sistema_url": "https://localhost"}, "SISTEMA_URL precisa ter um domínio"),
        ({"sistema_url": "https://203.0.113.10"}, "SISTEMA_URL precisa ter um domínio"),
        ({"site_url": "https://rcmotos.com.br/loja"}, "SITE_URL deve ser só o endereço"),
        ({"sistema_url": "https://rcmotos.com.br"}, "endereços diferentes"),
        ({"sistema_url": "https://www.rcmotos.com.br"}, "não pode ser o www"),
        ({"site_url": "https://www.rcmotos.com.br"}, "SITE_URL sem www"),
        ({"dados_demo": True}, "DADOS_DEMO=true"),
        ({"procedencia_provedor": "demonstracao"}, "PROCEDENCIA_PROVEDOR=demonstracao"),
    ],
)
def test_erros_impedem_de_subir(campos, trecho, capsys):
    resultado = producao.checar(config(**campos))
    assert any(trecho in erro for erro in resultado.erros), resultado.erros
    with pytest.raises(SystemExit):
        producao.aplicar(config(**campos))
    assert "A API não sobe em produção" in capsys.readouterr().err


def test_segredo_padrao_recusado_ja_na_configuracao():
    with pytest.raises(ValueError, match="SEGREDO_JWT"):
        config(segredo_jwt="")


def test_asaas_sandbox_e_so_aviso(capsys):
    resultado = producao.checar(config(asaas_url="https://api-sandbox.asaas.com/v3"))
    assert resultado.erros == []
    assert any("SANDBOX" in aviso for aviso in resultado.avisos)
    producao.aplicar(config(asaas_url="https://api-sandbox.asaas.com/v3"))  # sobe
    assert "AVISO de produção" in capsys.readouterr().err


def test_outros_avisos():
    avisos = producao.checar(
        config(chave_cifra="", asaas_webhook_token="", groq_api_key="", consultarplaca_api_key="")
    ).avisos
    texto = " ".join(avisos)
    for trecho in ("CHAVE_CIFRA vazia", "ASAAS_WEBHOOK_TOKEN", "IA (groq) sem chave", "Consultar"):
        assert trecho in texto


def test_fora_de_producao_nao_checa():
    producao.aplicar(config(ambiente="desenvolvimento", dados_demo=True, site_url=""))
