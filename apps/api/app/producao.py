"""Checagens ao subir a API em produção (AMBIENTE=producao).

Erros impedem a API de subir (o container reinicia mostrando o motivo no log; a web e o
agendador esperam a API ficar saudável). Avisos só aparecem no log.

Decisões (ver DEPLOY.md):
- Asaas de sandbox em produção é AVISO, não erro: a loja pode começar a usar o sistema antes
  de a conta de produção do Asaas ser aprovada, e no sandbox nenhum dinheiro de verdade se mexe.
  A troca é uma linha no .env (ASAAS_URL + ASAAS_API_KEY) quando a conta sair.
- Falta de chave da IA, do Asaas ou da Consultar Placa também é aviso: cada módulo já mostra na
  tela que está desligado.
"""

import ipaddress
import sys
from dataclasses import dataclass, field
from urllib.parse import urlsplit

from app.config import SEGREDO_PADRAO_DEV, Config

_PALAVRAS_FRACAS = ("troque", "segredo", "exemplo", "changeme", "senha", "password", "rcmotos")


@dataclass
class Resultado:
    erros: list[str] = field(default_factory=list)
    avisos: list[str] = field(default_factory=list)


def segredo_fraco(valor: str) -> str | None:
    """Motivo pelo qual o segredo é fraco, ou None se está bom."""
    if not valor or valor == SEGREDO_PADRAO_DEV:
        return "não definido"
    if len(valor) < 32:
        return "tem menos de 32 caracteres"
    if len(set(valor)) < 10:
        return "repete poucos caracteres (não parece aleatório)"
    if any(p in valor.lower() for p in _PALAVRAS_FRACAS):
        return "contém uma palavra comum (use um valor aleatório)"
    return None


def _host_publico(host: str) -> bool:
    if not host or host == "localhost" or host.endswith(".localhost") or "." not in host:
        return False
    try:
        ipaddress.ip_address(host.strip("[]"))
    except ValueError:
        return True
    return False  # IP: o HTTPS automático precisa de nome (domínio)


def _url(nome: str, valor: str, erros: list[str]) -> str | None:
    """Host da URL, se ela é válida para produção; senão registra o erro."""
    texto = valor.strip()
    if not texto:
        erros.append(f"{nome} vazio: informe o endereço público (ex.: https://rcmotos.com.br).")
        return None
    partes = urlsplit(texto)
    if partes.scheme != "https":
        erros.append(f"{nome} precisa começar com https:// (está {texto!r}).")
        return None
    host = (partes.hostname or "").lower()
    if not _host_publico(host):
        erros.append(f"{nome} precisa ter um domínio de verdade, não IP nem localhost ({texto!r}).")
        return None
    if partes.path not in ("", "/") or partes.query or partes.fragment:
        erros.append(f"{nome} deve ser só o endereço, sem caminho ({texto!r}).")
        return None
    return host


def checar(cfg: Config) -> Resultado:
    r = Resultado()

    motivo = segredo_fraco(cfg.segredo_jwt)
    if motivo:
        r.erros.append(f"SEGREDO_JWT {motivo}. Gere com: openssl rand -hex 32")
    if cfg.chave_cifra:
        motivo = segredo_fraco(cfg.chave_cifra)
        if motivo:
            r.erros.append(f"CHAVE_CIFRA {motivo}. Gere com: openssl rand -hex 32")
    else:
        r.avisos.append(
            "CHAVE_CIFRA vazia: os segredos das duas etapas usam uma chave derivada do "
            "SEGREDO_JWT (trocar o SEGREDO_JWT obriga a reativar). Defina uma própria."
        )

    site = _url("SITE_URL", cfg.site_url, r.erros)
    sistema = _url("SISTEMA_URL", cfg.sistema_url, r.erros)
    if site and site.startswith("www."):
        # O Caddy (infra/caddy/iniciar.sh) recusa: o www é que redireciona para o site.
        r.erros.append(f"SITE_URL sem www (o www redireciona para ele): {cfg.site_url.strip()!r}.")
    elif site and sistema:
        if site == sistema:
            r.erros.append("SITE_URL e SISTEMA_URL precisam ter endereços diferentes.")
        elif sistema == f"www.{site}":
            r.erros.append("SISTEMA_URL não pode ser o www do site (ele redireciona para o site).")

    if cfg.dados_demo:
        r.erros.append("DADOS_DEMO=true em produção: os números da tela seriam ilustrativos.")
    if cfg.procedencia_provedor.strip().lower() == "demonstracao":
        r.erros.append(
            "PROCEDENCIA_PROVEDOR=demonstracao em produção: os laudos seriam ilustrativos. "
            "Use consultarplaca (com a conta da loja) ou deixe vazio."
        )
    elif cfg.procedencia_provedor.strip().lower() == "consultarplaca" and not (
        cfg.consultarplaca_email and cfg.consultarplaca_api_key
    ):
        r.avisos.append("Consultar Placa sem CONSULTARPLACA_EMAIL/CONSULTARPLACA_API_KEY.")

    if cfg.asaas_sandbox:
        r.avisos.append(
            "ASAAS_URL é o SANDBOX: carnês e Pix são de teste, sem dinheiro de verdade. "
            "Troque para https://api.asaas.com/v3 com a chave de produção quando a conta sair."
        )
    if not cfg.asaas_api_key:
        r.avisos.append("ASAAS_API_KEY vazia: vendas parceladas ficam sem carnê até ligar.")
    elif len(cfg.asaas_webhook_token) < 20:
        r.avisos.append(
            "ASAAS_WEBHOOK_TOKEN vazio ou curto: os pagamentos não dão baixa sozinhos "
            "(gere com openssl rand -hex 32 e cadastre o mesmo no webhook do Asaas)."
        )

    chave_ia = cfg.groq_api_key if cfg.ia_provedor == "groq" else cfg.anthropic_api_key
    if not chave_ia:
        r.avisos.append(f"IA ({cfg.ia_provedor}) sem chave: o assistente não responde perguntas.")
    return r


def aplicar(cfg: Config) -> None:
    """Chamado ao subir a API: fora de produção não faz nada."""
    if not cfg.producao:
        return
    resultado = checar(cfg)
    for aviso in resultado.avisos:
        print(f"AVISO de produção: {aviso}", file=sys.stderr, flush=True)
    if resultado.erros:
        linhas = "\n".join(f"  - {erro}" for erro in resultado.erros)
        print(
            f"A API não sobe em produção com esta configuração:\n{linhas}\n"
            "Corrija o .env e reinicie (ver DEPLOY.md).",
            file=sys.stderr,
            flush=True,
        )
        raise SystemExit(1)
