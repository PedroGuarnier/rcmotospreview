"""Cliente HTTP da API da B3 para o gravame (SNG / Revolução SNG), com `httpx`, sem SDK.

Manuais da B3 (Configuração chamada API V2.2, Inclusão de Apontamento, Baixa, Cancelamento,
Inclusão de Contrato, Consulta Última Posição e Histórico). O que importa aqui:

- Toda chamada vai com o certificado de cliente da loja (mTLS), o mesmo para o token.
- Token: `POST /api/oauth/token` (form `grant_type=client_credentials`, client_id e
  client_secret) com o cabeçalho `chave` (chave de integração do CADU). Vale `expires_in`
  segundos; renovamos antes e, se a B3 responder 401, pegamos outro e repetimos uma vez.
- Sucesso de negócio é `data.codigoRetorno == 30` (consulta: `data.mensagemNegocio`). Erro
  vem em `data.codigoRetorno` ou em `{"erros": [{codigo, titulo, detalhe}]}`: lemos os dois.
- Tudo é síncrono: a resposta já traz o resultado (sem protocolo para consultar depois).

Credenciais e certificado só no ambiente do servidor; nunca em log, evento ou mensagem de
erro. Os testes nunca chamam a B3: injetam um `httpx.MockTransport` com `usar_transporte()`.
"""

from __future__ import annotations

import ssl
import threading
import time
from pathlib import Path
from typing import Any

import httpx

from app.config import Config, obter_config

TIMEOUT = httpx.Timeout(40.0, connect=10.0)  # a B3 espera o Detran responder
USER_AGENT = "RCMotosDigital/1.0"
PREFIXO = "/api/rsng/v2"
SUCESSO = 30
SEM_RESULTADO = 35  # consulta: o veículo nunca teve apontamento (não é falha)
FOLGA_TOKEN = 120  # segundos: renova o token antes de vencer

# Códigos que pedem "tente de novo mais tarde" (indisponibilidade da B3 ou do Detran).
REPETIR = {31, 46, 61, 62, 63, 64, 65, 70, 71, 77, 82, 85, 88, 521}

_transporte: httpx.BaseTransport | None = None
_tokens: dict[tuple[str, str], tuple[str, float]] = {}
_trava = threading.Lock()


def usar_transporte(transporte: httpx.BaseTransport | None) -> None:
    """Testes: todas as chamadas passam a ir para este transporte (None volta à rede)."""
    global _transporte
    _transporte = transporte
    _tokens.clear()


class ErroB3(Exception):
    """Falha ao falar com a B3. `mensagem` já vem em português, pronta para a tela; `codigo`
    é o código de retorno da B3 quando houver (ex.: 75 = já existe restrição)."""

    def __init__(
        self,
        mensagem: str,
        *,
        codigo: int | None = None,
        status: int | None = None,
        corpo: Any = None,
    ):
        super().__init__(mensagem)
        self.mensagem = mensagem
        self.codigo = codigo
        self.status = status
        self.corpo = corpo

    @property
    def repetir(self) -> bool:
        return (
            self.codigo in REPETIR
            or self.status in (429, 500, 502, 503, 504)
            or (self.status is None and self.codigo is None)
        )


# ---------- configuração

OBRIGATORIOS = {
    "B3_URL": "b3_url",
    "B3_CLIENT_ID": "b3_client_id",
    "B3_CLIENT_SECRET": "b3_client_secret",
    "B3_CHAVE": "b3_chave",
    "B3_CERTIFICADO": "b3_certificado",
    "B3_CERTIFICADO_CHAVE": "b3_certificado_chave",
    "B3_CREDOR_NOME": "b3_credor_nome",
    "B3_CREDOR_CNPJ": "b3_credor_cnpj",
    "B3_CREDOR_LOGRADOURO": "b3_credor_logradouro",
    "B3_CREDOR_NUMERO": "b3_credor_numero",
    "B3_CREDOR_BAIRRO": "b3_credor_bairro",
    "B3_CREDOR_UF": "b3_credor_uf",
    "B3_CREDOR_MUNICIPIO_TOM": "b3_credor_municipio_tom",
    "B3_CREDOR_CEP": "b3_credor_cep",
    "B3_CREDOR_TELEFONE": "b3_credor_telefone",
    "B3_CIDADE_LIBERACAO": "b3_cidade_liberacao",
    "B3_UF_LICENCIAMENTO": "b3_uf_licenciamento",
}


def faltando(config: Config | None = None) -> list[str]:
    """Nomes das variáveis que faltam no ambiente (só os nomes, nunca valores). Com
    transporte de teste, os arquivos do certificado não precisam existir."""
    config = config or obter_config()
    falta = [nome for nome, campo in OBRIGATORIOS.items() if not str(getattr(config, campo))]
    if _transporte is None:
        for nome, campo in (
            ("B3_CERTIFICADO", "b3_certificado"),
            ("B3_CERTIFICADO_CHAVE", "b3_certificado_chave"),
        ):
            caminho = getattr(config, campo)
            if caminho and nome not in falta and not Path(caminho).is_file():
                falta.append(f"{nome} (arquivo não encontrado)")
    return falta


def configurado(config: Config | None = None) -> bool:
    return not faltando(config)


def homologacao(config: Config | None = None) -> bool:
    url = (config or obter_config()).b3_url
    return "-cert" in url or "uif-cert" in url


# ---------- cliente


def _contexto_tls(config: Config) -> ssl.SSLContext:
    contexto = ssl.create_default_context()
    contexto.load_cert_chain(
        certfile=config.b3_certificado,
        keyfile=config.b3_certificado_chave,
        password=config.b3_certificado_senha or None,
    )
    return contexto


class ClienteB3:
    def __init__(self, config: Config, transporte: httpx.BaseTransport | None = None):
        self.config = config
        self.url = config.b3_url.rstrip("/")
        opcoes: dict[str, Any] = {}
        if transporte is None:
            try:
                opcoes["verify"] = _contexto_tls(config)
            except (OSError, ssl.SSLError) as exc:
                raise ErroB3(
                    "Não foi possível abrir o certificado da B3 no servidor (B3_CERTIFICADO / "
                    "B3_CERTIFICADO_CHAVE). Confira os arquivos e a senha."
                ) from exc
        self._http = httpx.Client(
            base_url=self.url,
            timeout=TIMEOUT,
            transport=transporte,
            headers={"User-Agent": USER_AGENT, "Accept": "application/json"},
            **opcoes,
        )

    def fechar(self) -> None:
        self._http.close()

    def __enter__(self) -> ClienteB3:
        return self

    def __exit__(self, *_: object) -> None:
        self.fechar()

    # ----- token

    def _token(self, renovar: bool = False) -> str:
        chave = (self.url, self.config.b3_client_id)
        with _trava:
            guardado = _tokens.get(chave)
            if guardado and not renovar and guardado[1] > time.monotonic():
                return guardado[0]
            try:
                r = self._http.post(
                    "/api/oauth/token",
                    data={
                        "grant_type": "client_credentials",
                        "client_id": self.config.b3_client_id,
                        "client_secret": self.config.b3_client_secret,
                    },
                    headers={"chave": self.config.b3_chave},
                )
            except httpx.TimeoutException as exc:
                raise ErroB3("A B3 não respondeu a tempo. Tente de novo em instantes.") from exc
            except httpx.HTTPError as exc:
                raise ErroB3("Não foi possível falar com a B3 (sem conexão).") from exc
            corpo = _json(r)
            token = (corpo or {}).get("access_token") if r.is_success else None
            if not token:
                if r.status_code in (400, 401, 403):
                    raise ErroB3(
                        "A B3 recusou o acesso da loja (confira client_id, client_secret, a "
                        "chave do CADU e o certificado do ambiente certo).",
                        status=r.status_code,
                    )
                raise ErroB3(
                    "A B3 não entregou o acesso agora. Tente de novo em instantes.",
                    status=r.status_code,
                )
            try:
                validade = int((corpo or {}).get("expires_in") or 300)
            except (TypeError, ValueError):
                validade = 300
            _tokens[chave] = (token, time.monotonic() + max(validade - FOLGA_TOKEN, 30))
            return token

    # ----- baixo nível

    def _chamar(
        self, metodo: str, caminho: str, *, json: dict | None = None, params: dict | None = None
    ) -> dict:
        for tentativa in (1, 2):
            token = self._token(renovar=tentativa == 2)
            try:
                r = self._http.request(
                    metodo,
                    PREFIXO + caminho,
                    json=json,
                    params=params,
                    headers={"Authorization": f"Bearer {token}"},
                )
            except httpx.TimeoutException as exc:
                raise ErroB3(
                    "A B3 não respondeu a tempo. Antes de tentar de novo, use “Consultar na B3” "
                    "para ver se a operação entrou."
                ) from exc
            except httpx.HTTPError as exc:
                raise ErroB3("Não foi possível falar com a B3 (sem conexão).") from exc
            if r.status_code == 401 and tentativa == 1:
                continue  # token vencido antes da hora: pega outro e repete uma vez
            corpo = _json(r)
            codigo, mensagem = codigo_e_mensagem(corpo)
            if r.is_success and codigo in (SUCESSO, None) and corpo is not None:
                return corpo
            raise ErroB3(
                _mensagem(codigo, mensagem, r.status_code),
                codigo=codigo,
                status=r.status_code,
                corpo=corpo,
            )
        raise AssertionError("inalcançável")

    # ----- operações

    def incluir_apontamento(self, dados: dict) -> dict:
        """Registra o gravame (e o contrato, quando a UF registra junto). Devolve `data`,
        com `numApontamento`."""
        return self._chamar("POST", "/apontamentos/transacoes/inclusoes", json={"data": dados})[
            "data"
        ]

    def incluir_contrato(self, dados: dict) -> dict:
        return self._chamar("POST", "/apontamentos/contratos", json={"data": dados})["data"]

    def baixar(self, validacao: dict) -> dict:
        return self._chamar(
            "POST", "/apontamentos/transacoes/baixas", json={"data": {"dadosValidacao": validacao}}
        )["data"]

    def cancelar(self, validacao: dict) -> dict:
        return self._chamar(
            "POST",
            "/apontamentos/transacoes/cancelamentos",
            json={"data": {"dadosValidacao": validacao}},
        )["data"]

    def ultima_posicao(self, chassi: str | None, placa: str | None = None) -> dict | None:
        """O apontamento mais recente do veículo (qualquer situação), ou None se nunca teve."""
        params = {k: v for k, v in (("numChassi", chassi), ("numPlaca", placa)) if v}
        try:
            corpo = self._chamar("GET", "/apontamentos/ultimas-posicoes", params=params)
        except ErroB3 as erro:
            if erro.codigo == SEM_RESULTADO:
                return None
            raise
        return (corpo.get("data") or {}).get("apontamento")


def cliente(config: Config | None = None) -> ClienteB3:
    config = config or obter_config()
    falta = faltando(config)
    if falta:
        raise ErroB3("Integração com a B3 não configurada no servidor.")
    return ClienteB3(config, _transporte)


# ---------- respostas


def _json(r: httpx.Response) -> dict | None:
    try:
        corpo = r.json()
    except ValueError:
        return None
    return corpo if isinstance(corpo, dict) else None


def codigo_e_mensagem(corpo: dict | None) -> tuple[int | None, str | None]:
    """Código de retorno e mensagem da B3, de onde vierem (sucesso, consulta ou erro)."""
    if not corpo:
        return None, None
    dados = corpo.get("data") if isinstance(corpo.get("data"), dict) else {}
    negocio = dados.get("mensagemNegocio") if isinstance(dados.get("mensagemNegocio"), dict) else {}
    for fonte in (dados, negocio):
        if "codigoRetorno" in fonte:
            return _int(fonte.get("codigoRetorno")), fonte.get("mensagemRetorno")
    erros = corpo.get("erros")
    if isinstance(erros, list) and erros and isinstance(erros[0], dict):
        e = erros[0]
        texto = " — ".join(str(t) for t in (e.get("titulo"), e.get("detalhe")) if t)
        return _int(e.get("codigo")), texto or None
    return None, None


def _int(valor: Any) -> int | None:
    try:
        return int(valor)
    except (TypeError, ValueError):
        return None


# O que a tela diz nos códigos mais comuns (o resto usa o texto que a B3 manda).
MENSAGENS = {
    57: "O CNPJ do credor (B3_CREDOR_CNPJ) não é o da conta da loja na B3.",
    58: "A loja não aparece como participante na B3. Confira o cadastro na B3.",
    66: "Prazo de cancelamento expirado (30 dias do registro no Piauí): faça a baixa.",
    73: "Limite diário de baixas da B3 atingido. Tente de novo amanhã.",
    75: "Já existe gravame ativo para este veículo na B3. Use “Consultar na B3”.",
    76: "Limite diário de cancelamentos da B3 atingido. Tente de novo amanhã.",
    88: "A inclusão está em processo de aceite na B3. Tente de novo mais tarde.",
}


def _mensagem(codigo: int | None, texto: str | None, status: int) -> str:
    if codigo in MENSAGENS:
        base = MENSAGENS[codigo]
    elif texto:
        base = f"A B3 recusou: {texto}"
    elif status == 429:
        base = "Muitas chamadas à B3 em pouco tempo. Espere um pouco e tente de novo."
    elif status >= 500:
        base = "A B3 está fora do ar agora. Tente de novo mais tarde."
    elif status in (401, 403):
        base = "A B3 recusou o acesso da loja (confira as credenciais e o certificado)."
    else:
        base = f"A B3 recusou a operação (HTTP {status})."
    return f"{base} (código {codigo})" if codigo is not None else base
