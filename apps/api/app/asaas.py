"""Cliente HTTP da API do Asaas (https://docs.asaas.com), com `httpx`, sem SDK.

Só o que a cobrança das vendas parceladas usa: clientes, cobranças e parcelamentos, Pix
(QR code e copia e cola), linha digitável do boleto e as ações "apenas sandbox" (confirmar
pagamento e forçar vencimento), usadas nos testes de ponta a ponta.

A chave vai no cabeçalho `access_token` e nunca aparece em log, evento ou mensagem de erro.
Os testes nunca chamam o Asaas de verdade: injetam um `httpx.MockTransport` com
`usar_transporte()`.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from typing import Any

import httpx

from app.config import obter_config

TIMEOUT = httpx.Timeout(20.0, connect=10.0)
USER_AGENT = "RCMotosDigital/1.0"
POR_PAGINA = 100

# Transporte usado no lugar da rede (testes).
_transporte: httpx.BaseTransport | None = None


def usar_transporte(transporte: httpx.BaseTransport | None) -> None:
    """Testes: todas as chamadas passam a ir para este transporte (None volta à rede)."""
    global _transporte
    _transporte = transporte


class ErroAsaas(Exception):
    """Falha ao falar com o Asaas. `mensagem` já vem em português, pronta para a tela."""

    def __init__(self, mensagem: str, status: int | None = None, corpo: Any = None):
        super().__init__(mensagem)
        self.mensagem = mensagem
        self.status = status
        self.corpo = corpo


@dataclass(frozen=True)
class Pix:
    copia_e_cola: str
    imagem_base64: str | None
    expira_em: str | None


def _valor(valor: Decimal) -> float:
    # O Asaas recebe número JSON; o Decimal já vem com 2 casas.
    return float(valor)


class ClienteAsaas:
    def __init__(self, url: str, chave: str, transporte: httpx.BaseTransport | None = None):
        self.url = url.rstrip("/")
        self.sandbox = "sandbox" in self.url
        self._http = httpx.Client(
            base_url=self.url,
            timeout=TIMEOUT,
            transport=transporte,
            headers={
                "access_token": chave,
                "User-Agent": USER_AGENT,
                "Accept": "application/json",
            },
        )

    def fechar(self) -> None:
        self._http.close()

    def __enter__(self) -> ClienteAsaas:
        return self

    def __exit__(self, *_: object) -> None:
        self.fechar()

    # ----- baixo nível

    def _chamar(
        self, metodo: str, caminho: str, *, json: dict | None = None, params: dict | None = None
    ) -> Any:
        try:
            r = self._http.request(metodo, caminho, json=json, params=params)
        except httpx.TimeoutException as exc:
            raise ErroAsaas("O Asaas não respondeu a tempo. Tente de novo em instantes.") from exc
        except httpx.HTTPError as exc:
            raise ErroAsaas("Não foi possível falar com o Asaas (sem conexão).") from exc
        try:
            corpo = r.json()
        except ValueError:
            corpo = None
        if r.is_success:
            return corpo
        raise ErroAsaas(_mensagem_de_erro(r.status_code, corpo), r.status_code, corpo)

    def _listar(self, caminho: str, params: dict | None = None) -> list[dict]:
        itens: list[dict] = []
        offset = 0
        while True:
            pagina = self._chamar(
                "GET", caminho, params={**(params or {}), "offset": offset, "limit": POR_PAGINA}
            )
            dados = (pagina or {}).get("data") or []
            itens.extend(dados)
            if not (pagina or {}).get("hasMore") or not dados:
                return itens
            offset += len(dados)

    # ----- histórico (espelho da conta inteira)

    def listar_clientes(self) -> list[dict]:
        """Todos os clientes da conta, de todas as páginas."""
        return self._listar("/customers")

    def listar_cobrancas(self) -> list[dict]:
        """Todas as cobranças da conta (de todas as datas e situações), de todas as páginas."""
        return self._listar("/payments")

    # ----- clientes

    def buscar_cliente_por_documento(self, cpf_cnpj: str) -> dict | None:
        clientes = self._chamar("GET", "/customers", params={"cpfCnpj": cpf_cnpj, "limit": 10})
        ativos = [c for c in (clientes or {}).get("data") or [] if not c.get("deleted")]
        return ativos[0] if ativos else None

    def criar_cliente(
        self,
        *,
        nome: str,
        cpf_cnpj: str,
        email: str | None,
        celular: str | None,
        referencia: str,
        avisos_do_asaas: bool,
        endereco: dict[str, str] | None = None,
    ) -> dict:
        corpo: dict[str, Any] = {
            "name": nome,
            "cpfCnpj": cpf_cnpj,
            "externalReference": referencia,
            "notificationDisabled": not avisos_do_asaas,
        }
        if email:
            corpo["email"] = email
        if celular:
            corpo["mobilePhone"] = celular
        # Venda nova: endereço do comprador (o Asaas acha a cidade pelo CEP)
        if endereco:
            corpo.update(endereco)
        return self._chamar("POST", "/customers", json=corpo)

    def atualizar_endereco(self, cliente_id: str, endereco: dict[str, str]) -> dict:
        """Atualiza só o endereço de um cliente que já existe no Asaas."""
        return self._chamar("POST", f"/customers/{cliente_id}", json=endereco)

    # ----- cobranças e parcelamentos

    def criar_parcelamento(
        self,
        *,
        cliente: str,
        parcelas: int,
        valor_parcela: Decimal,
        primeiro_vencimento: date,
        descricao: str,
        referencia: str,
        encargos: dict | None = None,
    ) -> dict:
        """Duas ou mais parcelas. Forma UNDEFINED: o cliente escolhe boleto ou Pix.
        `encargos`: campos fine/interest/discount prontos (ver `montar_encargos`)."""
        return self._chamar(
            "POST",
            "/installments",
            json={
                "customer": cliente,
                "billingType": "UNDEFINED",
                "installmentCount": parcelas,
                "value": _valor(valor_parcela),
                "dueDate": primeiro_vencimento.isoformat(),
                "description": descricao[:500],
                "paymentExternalReference": referencia,
                **(encargos or {}),
            },
        )

    def criar_cobranca(
        self,
        *,
        cliente: str,
        valor: Decimal,
        vencimento: date,
        descricao: str,
        referencia: str,
        encargos: dict | None = None,
    ) -> dict:
        """Cobrança avulsa (parcelado em 1x, ou um pagamento de acordo)."""
        return self._chamar(
            "POST",
            "/payments",
            json={
                "customer": cliente,
                "billingType": "UNDEFINED",
                "value": _valor(valor),
                "dueDate": vencimento.isoformat(),
                "description": descricao[:500],
                "externalReference": referencia,
                **(encargos or {}),
            },
        )

    def cobrancas_da_referencia(self, referencia: str) -> list[dict]:
        return self._listar("/payments", {"externalReference": referencia})

    def cobrancas_do_parcelamento(self, parcelamento: str) -> list[dict]:
        return self._listar(f"/installments/{parcelamento}/payments")

    def obter_cobranca(self, cobranca: str) -> dict:
        return self._chamar("GET", f"/payments/{cobranca}")

    def pix(self, cobranca: str) -> Pix:
        dados = self._chamar("GET", f"/payments/{cobranca}/pixQrCode") or {}
        if not dados.get("payload"):
            raise ErroAsaas("O Asaas não devolveu o Pix desta parcela.")
        return Pix(dados["payload"], dados.get("encodedImage"), dados.get("expirationDate"))

    def linha_digitavel(self, cobranca: str) -> str | None:
        dados = self._chamar("GET", f"/payments/{cobranca}/identificationField") or {}
        return dados.get("identificationField")

    def cancelar_parcelas_do_parcelamento(self, parcelamento: str) -> Any:
        """Cancela as cobranças pendentes e vencidas do parcelamento (as pagas ficam)."""
        return self._chamar("DELETE", f"/installments/{parcelamento}/payments")

    def remover_cobranca(self, cobranca: str) -> Any:
        return self._chamar("DELETE", f"/payments/{cobranca}")

    def restaurar_cobranca(self, cobranca: str) -> dict:
        """Desfaz a remoção de uma cobrança (acordo desfeito depois de erro)."""
        return self._chamar("POST", f"/payments/{cobranca}/restore")

    # ----- apenas sandbox

    def _so_sandbox(self) -> None:
        if not self.sandbox:
            raise ErroAsaas("Esta ação só existe no sandbox do Asaas.")

    def sandbox_confirmar_pagamento(self, cobranca: str) -> dict:
        self._so_sandbox()
        return self._chamar("POST", f"/sandbox/payment/{cobranca}/confirm")

    def sandbox_forcar_vencimento(self, cobranca: str) -> dict:
        self._so_sandbox()
        return self._chamar("POST", f"/sandbox/payment/{cobranca}/overdue")


def montar_encargos(
    *,
    multa: Decimal | None,
    juros_mes: Decimal | None,
    desconto_tipo: str | None = None,
    desconto_valor: Decimal | None = None,
    desconto_dias: int | None = None,
) -> dict:
    """Campos `fine`, `interest` e `discount` da criação de cobrança/parcelamento, no
    formato da documentação do Asaas. Só entra o que está preenchido (vazio = não envia)."""
    campos: dict[str, Any] = {}
    if multa:
        campos["fine"] = {"value": _valor(multa), "type": "PERCENTAGE"}
    if juros_mes:
        campos["interest"] = {"value": _valor(juros_mes)}  # % ao mês
    if desconto_tipo and desconto_valor:
        campos["discount"] = {
            "value": _valor(desconto_valor),
            "dueDateLimitDays": desconto_dias or 0,  # 0 = até o vencimento
            "type": "PERCENTAGE" if desconto_tipo == "percentual" else "FIXED",
        }
    return campos


def _mensagem_de_erro(status: int, corpo: Any) -> str:
    descricoes = []
    if isinstance(corpo, dict):
        for erro in corpo.get("errors") or []:
            if isinstance(erro, dict) and erro.get("description"):
                descricoes.append(str(erro["description"]))
    detalhe = " ".join(descricoes)[:300]
    if status == 401:
        return "O Asaas recusou a chave de acesso (ASAAS_API_KEY inválida ou de outro ambiente)."
    if status == 429:
        return "Limite de chamadas do Asaas atingido. O sistema tenta de novo mais tarde."
    if status >= 500:
        return "O Asaas está com instabilidade. Tente de novo em instantes."
    if detalhe:
        return f"O Asaas recusou: {detalhe}"
    return f"O Asaas recusou a operação (HTTP {status})."


def configurado() -> bool:
    return bool(obter_config().asaas_api_key)


def cliente() -> ClienteAsaas:
    """Cliente com a configuração da loja. Sem chave configurada, falha com frase pronta."""
    cfg = obter_config()
    if not cfg.asaas_api_key:
        raise ErroAsaas("O Asaas não está configurado (falta ASAAS_API_KEY).")
    return ClienteAsaas(cfg.asaas_url, cfg.asaas_api_key, _transporte)
