"""Histórico do Asaas: espelho de tudo o que está na conta da loja, inclusive de antes do sistema.

Pedido de 07/12/2026: "puxa o histórico todo pra plataforma, mas somente a conta TI pode ver
por enquanto". Então:

- `sincronizar` lê a conta inteira (clientes e cobranças, todas as páginas) e regrava o espelho
  (`asaas_clientes`, `asaas_cobrancas`). Só leitura no Asaas: nada é criado, alterado ou
  apagado lá. O que sumiu do Asaas desde a última vez fica marcado como excluído (não se apaga
  daqui: é histórico).
- O espelho não é dado de negócio do sistema: não vira venda, parcela, régua, painel nem
  resposta do assistente. Grava por SQL direto, sem audit log (como o cache da FIPE); quem
  atualizou e quando fica em `asaas_sincronizacoes`.
- Quem vê: a permissão `asaas.historico` (dono, gerente e financeiro, como a cobrança).
- Uma cobrança do espelho "está no sistema" quando é parcela de um carnê criado pelo sistema
  (`Parcela.asaas_id`); o resto é de antes do sistema ou foi feito direto no Asaas.
"""

from __future__ import annotations

from datetime import date, datetime, timedelta
from decimal import Decimal, InvalidOperation
from typing import Any

from sqlalchemy import select, update
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.orm import Session

from app import asaas, regua
from app.asaas import ClienteAsaas, ErroAsaas
from app.db import SessionLocal
from app.models import AsaasCliente, AsaasCobrancaEspelho, AsaasSincronizacao
from app.tempo import agora

TRAVA_HISTORICO = 74_101_2027  # pg_advisory_lock: uma atualização por vez
# Uma atualização "rodando" há mais que isso morreu no meio (processo reiniciado).
RODANDO_NO_MAXIMO = timedelta(minutes=30)
# O agendador atualiza sozinho uma vez por dia, depois que alguém atualizou pela primeira vez.
INTERVALO_AUTOMATICO = timedelta(hours=24)
LOTE = 500

PAGOS = {"RECEIVED", "CONFIRMED", "RECEIVED_IN_CASH", "DUNNING_RECEIVED"}
EM_DISPUTA = {
    "REFUND_REQUESTED",
    "REFUND_IN_PROGRESS",
    "CHARGEBACK_REQUESTED",
    "CHARGEBACK_DISPUTE",
    "AWAITING_CHARGEBACK_REVERSAL",
}
VENCIDOS = {"OVERDUE", "DUNNING_REQUESTED"}
A_VENCER = {"PENDING", "AWAITING_RISK_ANALYSIS"}


def grupo(status: str | None, excluida: bool = False) -> str:
    """recebida | a_vencer | vencida | estornada | excluida | outra"""
    if excluida:
        return "excluida"
    if status in PAGOS or status in EM_DISPUTA:
        return "recebida"
    if status in VENCIDOS:
        return "vencida"
    if status in A_VENCER:
        return "a_vencer"
    if status == "REFUNDED":
        return "estornada"
    return "outra"


# ---------- leitura do que vem do Asaas


def _data(valor: Any) -> date | None:
    if not valor or not isinstance(valor, str):
        return None
    try:
        return date.fromisoformat(valor[:10])
    except ValueError:
        return None


def _dinheiro(valor: Any) -> Decimal | None:
    if valor is None or isinstance(valor, bool):
        return None
    try:
        return Decimal(str(valor)).quantize(Decimal("0.01"))
    except (InvalidOperation, ValueError):
        return None


def _texto(valor: Any, tamanho: int) -> str | None:
    if valor is None or valor == "":
        return None
    return str(valor)[:tamanho]


def _inteiro(valor: Any) -> int | None:
    try:
        return int(valor) if valor is not None and not isinstance(valor, bool) else None
    except (TypeError, ValueError):
        return None


def linha_cliente(c: dict, sincronizacao_id: int) -> dict:
    return {
        "id": str(c["id"])[:40],
        "nome": _texto(c.get("name"), 200),
        "cpf_cnpj": _texto(c.get("cpfCnpj"), 20),
        "email": _texto(c.get("email"), 200),
        "telefone": _texto(c.get("phone"), 30),
        "celular": _texto(c.get("mobilePhone"), 30),
        "cadastrado_em": _data(c.get("dateCreated")),
        "excluido": bool(c.get("deleted")),
        "dados": c,
        "sincronizacao_id": sincronizacao_id,
    }


def linha_cobranca(p: dict, sincronizacao_id: int) -> dict:
    return {
        "id": str(p["id"])[:40],
        "cliente_id": _texto(p.get("customer"), 40),
        "parcelamento_id": _texto(p.get("installment"), 60),
        "numero_parcela": _inteiro(p.get("installmentNumber")),
        "valor": _dinheiro(p.get("value")),
        "valor_liquido": _dinheiro(p.get("netValue")),
        "status": _texto(p.get("status"), 40),
        "forma": _texto(p.get("billingType"), 20),
        "vencimento": _data(p.get("dueDate")),
        "pago_em": _data(p.get("clientPaymentDate")) or _data(p.get("paymentDate")),
        "criada_em": _data(p.get("dateCreated")),
        "descricao": _texto(p.get("description"), 500),
        "referencia_externa": _texto(p.get("externalReference"), 100),
        "link_fatura": _texto(p.get("invoiceUrl"), 300),
        "excluida": bool(p.get("deleted")),
        "dados": p,
        "sincronizacao_id": sincronizacao_id,
    }


# ---------- gravação (SQL direto: espelho técnico, fora do audit log)


def _gravar(db: Session, modelo: type, linhas: list[dict]) -> None:
    tabela = modelo.__table__
    for inicio in range(0, len(linhas), LOTE):
        lote = linhas[inicio : inicio + LOTE]
        comando = pg_insert(tabela).values(lote)
        campos = {c: comando.excluded[c] for c in lote[0] if c != "id"}
        campos["atualizado_em"] = agora()
        db.execute(comando.on_conflict_do_update(index_elements=[tabela.c.id], set_=campos))


def _sem_repetir(itens: list[dict]) -> list[dict]:
    """A paginação por offset pode repetir um item se algo mudar no meio; fica o último."""
    por_id = {str(i["id"]): i for i in itens if isinstance(i, dict) and i.get("id")}
    return list(por_id.values())


def _aplicar(db: Session, sinc: AsaasSincronizacao, clientes: list[dict], cobrancas: list[dict]):
    clientes = _sem_repetir(clientes)
    cobrancas = _sem_repetir(cobrancas)
    if clientes:
        _gravar(db, AsaasCliente, [linha_cliente(c, sinc.id) for c in clientes])
    if cobrancas:
        _gravar(db, AsaasCobrancaEspelho, [linha_cobranca(p, sinc.id) for p in cobrancas])
    # O que não veio nesta leitura completa foi excluído no Asaas: marca, não apaga.
    db.execute(
        update(AsaasCliente)
        .where(AsaasCliente.sincronizacao_id != sinc.id, AsaasCliente.excluido.is_(False))
        .values(excluido=True)
    )
    db.execute(
        update(AsaasCobrancaEspelho)
        .where(
            AsaasCobrancaEspelho.sincronizacao_id != sinc.id,
            AsaasCobrancaEspelho.excluida.is_(False),
        )
        .values(excluida=True)
    )
    sinc.clientes = len(clientes)
    sinc.cobrancas = len(cobrancas)


# ---------- atualização


def em_andamento(db: Session) -> AsaasSincronizacao | None:
    rodando = db.scalar(
        select(AsaasSincronizacao)
        .where(AsaasSincronizacao.situacao == "rodando")
        .order_by(AsaasSincronizacao.id.desc())
    )
    if rodando is None:
        return None
    if agora() - rodando.iniciada_em > RODANDO_NO_MAXIMO:
        rodando.situacao = "erro"
        rodando.terminada_em = agora()
        rodando.erro = "Interrompida (o sistema reiniciou no meio). Atualize de novo."
        db.commit()
        return None
    return rodando


def iniciar(db: Session, por_id: int | None) -> AsaasSincronizacao:
    """Registra o pedido (situação "rodando"); `executar` faz o trabalho."""
    sinc = AsaasSincronizacao(situacao="rodando", por_id=por_id, iniciada_em=agora())
    db.add(sinc)
    db.commit()
    db.refresh(sinc)
    return sinc


def executar(sinc_id: int, cli: ClienteAsaas | None = None) -> AsaasSincronizacao:
    """Lê a conta inteira e regrava o espelho, numa sessão própria (roda depois da resposta)."""
    with SessionLocal() as db:
        sinc = db.get(AsaasSincronizacao, sinc_id)
        assert sinc is not None
        with regua.trava(TRAVA_HISTORICO) as obtida:
            if not obtida:
                return _terminar(db, sinc, "Outra atualização já estava em andamento.")
            try:
                proprio = cli is None
                cli = cli or asaas.cliente()
                try:
                    clientes = cli.listar_clientes()
                    cobrancas = cli.listar_cobrancas()
                finally:
                    if proprio:
                        cli.fechar()
                _aplicar(db, sinc, clientes, cobrancas)
            except ErroAsaas as exc:
                db.rollback()
                return _terminar(db, sinc, str(exc))
            except Exception as exc:  # o registro não pode ficar "rodando" para sempre
                db.rollback()
                _terminar(db, sinc, f"Erro inesperado: {type(exc).__name__}.")
                raise
            fim = _terminar(db, sinc, None)
    _importar_novos()
    return fim


def _importar_novos() -> None:
    """Depois da primeira importação pela tela, o que apareceu no Asaas entra sozinho."""
    from app import importacao_asaas  # só aqui: o espelho não depende da importação

    with SessionLocal() as db:
        try:
            importacao_asaas.automatica(db)
        except Exception:  # noqa: BLE001 - o espelho já foi atualizado; a importação tenta amanhã
            db.rollback()


def _terminar(db: Session, sinc: AsaasSincronizacao, erro: str | None) -> AsaasSincronizacao:
    sinc = db.merge(sinc)
    sinc.situacao = "erro" if erro else "ok"
    sinc.erro = erro[:500] if erro else None
    sinc.terminada_em = agora()
    db.commit()
    db.refresh(sinc)
    return sinc


def ultima_ok(db: Session) -> AsaasSincronizacao | None:
    return db.scalar(
        select(AsaasSincronizacao)
        .where(AsaasSincronizacao.situacao == "ok")
        .order_by(AsaasSincronizacao.id.desc())
    )


def automatica(db: Session, momento: datetime | None = None) -> AsaasSincronizacao | None:
    """No agendador: uma vez por dia, só se alguém já atualizou pela tela alguma vez."""
    if not asaas.configurado():
        return None
    ultima = ultima_ok(db)
    if ultima is None or ultima.terminada_em is None:
        return None
    if (momento or agora()) - ultima.terminada_em < INTERVALO_AUTOMATICO:
        return None
    if em_andamento(db) is not None:
        return None
    sinc = iniciar(db, None)
    return executar(sinc.id)
