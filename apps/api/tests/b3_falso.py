"""B3 de mentira para os testes (httpx.MockTransport): token, inclusão, baixa, cancelamento e
última posição, guardando os apontamentos em memória pelo chassi. Os testes nunca chamam a B3.
"""

from __future__ import annotations

import json
from datetime import date

import httpx

CNPJ_LOJA = "11222333000181"  # ilustrativo


class B3Falsa:
    def __init__(self) -> None:
        self.apontamentos: dict[str, dict] = {}  # chassi -> apontamento
        self.chamadas: list[tuple[str, str, dict | None]] = []
        self.tokens = 0
        self.proximo = 12345678
        self.recusar_com: tuple[int, int, str] | None = None  # (http, codigo, mensagem)
        self.token_vencido_uma_vez = False

    def _erro(self, http: int, codigo: int, texto: str) -> httpx.Response:
        return httpx.Response(
            http, json={"erros": [{"codigo": codigo, "titulo": texto, "detalhe": texto}]}
        )

    def responder(self, request: httpx.Request) -> httpx.Response:
        caminho = request.url.path
        if caminho == "/api/oauth/token":
            assert request.headers.get("chave"), "a chave do CADU vai no token"
            corpo = dict(x.split("=", 1) for x in request.content.decode().split("&"))
            assert corpo["grant_type"] == "client_credentials"
            self.tokens += 1
            return httpx.Response(
                200,
                json={
                    "access_token": f"token-{self.tokens}",
                    "token_type": "Bearer",
                    "expires_in": 3600,
                },
            )
        assert request.headers.get("authorization", "").startswith("Bearer token-")
        if self.token_vencido_uma_vez:
            self.token_vencido_uma_vez = False
            return httpx.Response(401, json={"erros": [{"codigo": 0, "titulo": "Token"}]})
        dados = json.loads(request.content) if request.content else None
        self.chamadas.append((request.method, caminho, dados))
        if self.recusar_com:
            http, codigo, texto = self.recusar_com
            return self._erro(http, codigo, texto)
        base = "/api/rsng/v2/apontamentos"
        if caminho == f"{base}/transacoes/inclusoes":
            d = dados["data"]
            chassi = d["veiculo"]["numChassi"]
            atual = self.apontamentos.get(chassi)
            if atual and atual["descStatus"] == "ATIVO":
                return self._erro(422, 75, "Já existe restrição financeira para o veículo.")
            self.proximo += 1
            self.apontamentos[chassi] = {
                "numApontamento": self.proximo,
                "codTipo": 3,
                "descTipo": "ALIENACAO_FIDUCIARIA",
                "codStatus": 761,
                "descStatus": "ATIVO",
                "dtInclusao": date.today().isoformat(),
                "dtFechamento": None,
                "codDetalheTransacao": 3,
                "veiculo": d["veiculo"],
                "credor": {
                    "nome": d["credor"]["nome"],
                    "numDocumento": d["credor"]["numDocumento"],
                },
                "financiado": {
                    "nome": d["financiado"]["nome"],
                    "numDocumento": d["financiado"]["numDocumento"],
                },
                "contrato": {"dadosContrato": {"numContrato": d["contrato"]["numContrato"]}},
            }
            return httpx.Response(
                201,
                json={
                    "data": {
                        "codigoRetorno": 30,
                        "mensagemRetorno": "Inclusão de Apontamento realizada com sucesso.",
                        "numApontamento": self.proximo,
                    }
                },
            )
        if caminho in (f"{base}/transacoes/baixas", f"{base}/transacoes/cancelamentos"):
            v = dados["data"]["dadosValidacao"]
            ap = self.apontamentos.get(v["numChassiVeiculo"])
            if not ap or ap["numApontamento"] != v["numApontamento"]:
                return self._erro(422, 58, "Restrição não existe.")
            if ap["descStatus"] != "ATIVO":
                return self._erro(422, 59, "Restrição não está ativa.")
            baixa = caminho.endswith("baixas")
            ap.update(
                descStatus="BAIXADO" if baixa else "CANCELADO",
                codDetalheTransacao=4 if baixa else 7,
                dtFechamento=date.today().isoformat(),
            )
            return httpx.Response(
                201, json={"data": {"codigoRetorno": 30, "mensagemRetorno": "Sucesso."}}
            )
        if caminho == f"{base}/ultimas-posicoes":
            chassi = request.url.params.get("numChassi")
            ap = self.apontamentos.get(chassi or "")
            if ap is None:
                return self._erro(404, 35, "Não existe resultado.")
            return httpx.Response(
                200,
                json={
                    "data": {
                        "mensagemNegocio": {"codigoRetorno": 30, "mensagemRetorno": "Sucesso."},
                        "apontamento": ap,
                    }
                },
            )
        return httpx.Response(404, json={"erros": [{"codigo": 0, "titulo": "Não encontrado"}]})
