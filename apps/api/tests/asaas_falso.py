"""Asaas falso para os testes (httpx.MockTransport): nenhum teste chama o Asaas de verdade.

Imita só o que o sistema usa, no formato da documentação (docs.asaas.com): clientes,
parcelamentos, cobranças, Pix e as ações de sandbox.
"""

import json
from calendar import monthrange
from datetime import date

import httpx


def somar_meses(dia: date, meses: int) -> date:
    total = dia.month - 1 + meses
    ano, mes = dia.year + total // 12, total % 12 + 1
    return date(ano, mes, min(dia.day, monthrange(ano, mes)[1]))


def gerar_cpf(base: int) -> str:
    """CPF de teste válido (dígitos verificadores corretos) a partir de um número."""
    nums = [int(c) for c in f"{base:09d}"[-9:]]
    for tamanho in (9, 10):
        soma = sum(n * p for n, p in zip(nums, range(tamanho + 1, 1, -1), strict=True))
        resto = soma % 11
        nums.append(0 if resto < 2 else 11 - resto)
    return "".join(map(str, nums))


class AsaasFalso:
    def __init__(self) -> None:
        self.clientes: dict[str, dict] = {}
        self.parcelamentos: dict[str, dict] = {}
        self.cobrancas: dict[str, dict] = {}
        self.chamadas: list[tuple[str, str]] = []
        self.falhar_criacao = False  # POST /installments e /payments respondem 500
        self.falhar_remocao = False  # DELETE /payments/{id} responde 500
        self.timeout_depois_de_criar = False  # cria e "perde" a resposta (timeout)
        self.cabecalhos: list[httpx.Headers] = []
        self.por_pagina = 100  # o Asaas devolve no máximo 100 por página
        self.falhar_listagem = False  # GET /payments (lista completa) responde 500

    # ----- ajudantes dos testes

    def criacoes(self) -> int:
        return sum(
            1 for m, c in self.chamadas if m == "POST" and c in ("/installments", "/payments")
        )

    def pagar(self, cobranca_id: str, status: str = "RECEIVED", dia: str = "2026-11-30") -> dict:
        c = self.cobrancas[cobranca_id]
        c.update(status=status, paymentDate=dia, clientPaymentDate=dia)
        return c

    def da_parcela(self, numero: int) -> dict:
        return next(c for c in self.cobrancas.values() if c["installmentNumber"] == numero)

    def vencer(self, cobranca_id: str, juros_e_multa: float | None = None) -> dict:
        """Cobrança vencida; com `juros_e_multa`, o Asaas informa o valor (interestValue)."""
        c = self.cobrancas[cobranca_id]
        c.update(status="OVERDUE", interestValue=juros_e_multa)
        return c

    def da_referencia(self, referencia: str) -> list[dict]:
        return [
            c
            for c in self.cobrancas.values()
            if c["externalReference"] == referencia and not c["deleted"]
        ]

    # ----- servidor

    def _cobranca(
        self,
        n: int,
        cliente: str,
        valor: float,
        vencimento: date,
        ref: str,
        inst,
        encargos: dict | None = None,
    ):
        cid = f"pay_{len(self.cobrancas) + 1:06d}"
        cobranca = {
            "object": "payment",
            "id": cid,
            "customer": cliente,
            "installment": inst,
            "value": valor,
            "netValue": valor - 1.99,
            "originalValue": None,
            "billingType": "UNDEFINED",
            "status": "PENDING",
            "dueDate": vencimento.isoformat(),
            "originalDueDate": vencimento.isoformat(),
            "paymentDate": None,
            "clientPaymentDate": None,
            "installmentNumber": n if inst else None,
            "invoiceUrl": f"https://sandbox.asaas.com/i/{cid}",
            "bankSlipUrl": f"https://sandbox.asaas.com/b/pdf/{cid}",
            "externalReference": ref,
            "deleted": False,
            "interestValue": None,
            "fine": {"value": 0, "type": "PERCENTAGE"},
            "interest": {"value": 0, "type": "PERCENTAGE"},
            "discount": {"value": 0, "limitDate": None, "dueDateLimitDays": 0, "type": "FIXED"},
        }
        for campo in ("fine", "interest", "discount"):
            if encargos and campo in encargos:
                cobranca[campo] = {**cobranca[campo], **encargos[campo]}
        self.cobrancas[cid] = cobranca
        return cobranca

    def _lista(self, itens: list[dict], q: httpx.QueryParams | None = None) -> httpx.Response:
        offset = int(q.get("offset", 0)) if q else 0
        limite = min(int(q.get("limit", 10)), self.por_pagina) if q else 100
        pagina = itens[offset : offset + limite]
        return httpx.Response(
            200,
            json={
                "object": "list",
                "hasMore": offset + len(pagina) < len(itens),
                "totalCount": len(itens),
                "limit": limite,
                "offset": offset,
                "data": pagina,
            },
        )

    def responder(self, request: httpx.Request) -> httpx.Response:
        caminho = request.url.path.removeprefix("/v3")
        self.chamadas.append((request.method, caminho))
        self.cabecalhos.append(request.headers)
        q = request.url.params
        corpo = json.loads(request.content) if request.content else {}

        if request.method == "GET" and caminho == "/customers":
            if "cpfCnpj" not in q:  # a conta inteira (histórico)
                return self._lista(list(self.clientes.values()), q)
            achados = [c for c in self.clientes.values() if c["cpfCnpj"] == q.get("cpfCnpj")]
            return self._lista(achados)
        if request.method == "POST" and caminho == "/customers":
            cid = f"cus_{len(self.clientes) + 1:06d}"
            self.clientes[cid] = {"object": "customer", "id": cid, **corpo, "deleted": False}
            return httpx.Response(200, json=self.clientes[cid])
        if request.method == "POST" and caminho.startswith("/customers/"):
            cid = caminho.removeprefix("/customers/")
            if cid not in self.clientes:
                return httpx.Response(
                    404, json={"errors": [{"description": "Cliente não encontrado"}]}
                )
            self.clientes[cid].update(corpo)
            return httpx.Response(200, json=self.clientes[cid])
        if request.method == "POST" and caminho == "/installments":
            if self.falhar_criacao:
                return httpx.Response(500, json={"errors": []})
            iid = f"inst-{len(self.parcelamentos) + 1}"
            self.parcelamentos[iid] = {"object": "installment", "id": iid, **corpo}
            vencimento = date.fromisoformat(corpo["dueDate"])
            for n in range(1, corpo["installmentCount"] + 1):
                self._cobranca(
                    n,
                    corpo["customer"],
                    corpo["value"],
                    somar_meses(vencimento, n - 1),
                    corpo["paymentExternalReference"],
                    iid,
                    corpo,
                )
            if self.timeout_depois_de_criar:
                raise httpx.ReadTimeout("timeout", request=request)
            return httpx.Response(200, json=self.parcelamentos[iid])
        if request.method == "POST" and caminho == "/payments":
            if self.falhar_criacao:
                return httpx.Response(500, json={"errors": []})
            c = self._cobranca(
                1,
                corpo["customer"],
                corpo["value"],
                date.fromisoformat(corpo["dueDate"]),
                corpo["externalReference"],
                None,
                corpo,
            )
            return httpx.Response(200, json=c)
        if request.method == "GET" and caminho == "/payments" and "externalReference" not in q:
            if self.falhar_listagem:
                return httpx.Response(500, json={"errors": []})
            return self._lista([c for c in self.cobrancas.values() if not c["deleted"]], q)
        if request.method == "GET" and caminho == "/payments":
            ref = q.get("externalReference")
            return self._lista(
                [
                    c
                    for c in self.cobrancas.values()
                    if c["externalReference"] == ref and not c["deleted"]
                ]
            )
        if (
            request.method == "GET"
            and caminho.startswith("/installments/")
            and caminho.endswith("/payments")
        ):
            iid = caminho.split("/")[2]
            return self._lista(
                [c for c in self.cobrancas.values() if c["installment"] == iid and not c["deleted"]]
            )
        if request.method == "DELETE" and caminho.startswith("/installments/"):
            iid = caminho.split("/")[2]
            for c in self.cobrancas.values():
                if c["installment"] == iid and c["status"] in ("PENDING", "OVERDUE"):
                    c["deleted"] = True
            return httpx.Response(200, json={"deleted": True})
        if request.method == "DELETE" and caminho.startswith("/payments/"):
            if self.falhar_remocao:
                return httpx.Response(500, json={"errors": []})
            c = self.cobrancas[caminho.split("/")[2]]
            if c["deleted"]:
                return httpx.Response(
                    400, json={"errors": [{"code": "invalid", "description": "Já removida."}]}
                )
            c["deleted"] = True
            return httpx.Response(200, json={"deleted": True})
        if request.method == "POST" and caminho.endswith("/restore"):
            c = self.cobrancas[caminho.split("/")[2]]
            c["deleted"] = False
            return httpx.Response(200, json=c)
        if request.method == "GET" and caminho.endswith("/pixQrCode"):
            cid = caminho.split("/")[2]
            return httpx.Response(
                200,
                json={
                    "encodedImage": "aW1hZ2Vt",
                    "payload": f"00020126PIX-{cid}",
                    "expirationDate": "2027-12-31 23:59:59",
                },
            )
        if request.method == "GET" and caminho.startswith("/payments/"):
            return httpx.Response(200, json=self.cobrancas[caminho.split("/")[2]])
        return httpx.Response(404, json={"errors": [{"code": "not_found", "description": caminho}]})
