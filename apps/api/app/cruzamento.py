"""Cruzamento do BNDV com o Asaas (14/12/2026).

Pedido do Pedro: "não dá pra fazer uma correlação dos clientes com os q a gente puxou do
asaas?". Decisões:
- **Clientes**: as duas importações acham o mesmo cliente pelo CPF/CNPJ (BNDV:
  `importacao_bndv.importar`; Asaas: `importacao_asaas.cliente_do_sistema`). Quando um lado
  tem o documento e o outro entrou sem ele, o cliente sem documento com o mesmo nome (um só)
  é o mesmo e ganha o documento. Nada que já está preenchido é sobrescrito.
- **Compras**: cada compra do BNDV (`CompraAnterior`) liga ao carnê do Asaas (venda importada,
  `Venda.importada`) do mesmo cliente que é dela: pela placa, quando a descrição da cobrança
  trazia a placa; senão, pela data (o carnê é criado da data da venda no BNDV até
  `JANELA_DEPOIS` dias depois; aceita até `JANELA_ANTES` dias antes). Na dúvida (empate), não
  liga. As cobranças avulsas só ligam pela placa (podem ser de mais de uma compra).
- O veículo da venda importada ganha do BNDV a placa (se não tinha e a placa não é de outro
  veículo) e a marca/modelo (só se a descrição do Asaas não identificou). Nada de valores:
  o BNDV não trouxe, e a venda importada continua fora do faturamento, lucro e comissões.
- Grava pelo ORM (audit log com o autor de `db.info["usuario"]`). Roda no fim das duas
  importações; como a do Asaas também roda todo dia no agendador, o que já estava importado
  dos dois lados se liga sozinho.
- Não lê o espelho do Asaas: só o que já está no sistema.
"""

from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from app.importacao_bndv import ORIGEM, separar_descricao
from app.models import Cobranca, CompraAnterior, StatusVenda, Veiculo, Venda

JANELA_DEPOIS = 60  # carnê criado até 60 dias depois da venda no BNDV
JANELA_ANTES = 7  # ou até 7 dias antes (venda lançada no BNDV com atraso)


def _dentro(venda: Venda, compra: CompraAnterior) -> int | None:
    """Distância em dias (com sinal: positivo = carnê depois da venda), ou None se fora."""
    dias = (venda.data_venda - compra.data_venda).days
    return dias if -JANELA_ANTES <= dias <= JANELA_DEPOIS else None


def _ligar(db: Session, compra: CompraAnterior, venda: Venda) -> None:
    compra.venda_id = venda.id
    v = venda.veiculo
    if not v.importado:
        return
    if not v.placa and compra.placa:
        ocupada = db.scalar(select(Veiculo.id).where(Veiculo.placa == compra.placa))
        if ocupada is None:
            v.placa = compra.placa
    if v.marca == "Não informada":
        tipo, marca, modelo = separar_descricao(compra.veiculo)
        if marca != "Não informada":
            v.tipo, v.marca, v.modelo = tipo, marca[:60], modelo[:120]
            v.ilustracao_escolha = "automatica"
    nota = f"Compra no BNDV em {compra.data_venda:%d/%m/%Y}: “{compra.veiculo[:160]}”."
    if nota not in (v.observacoes or ""):
        v.observacoes = f"{v.observacoes} {nota}".strip() if v.observacoes else nota


def cruzar(db: Session) -> int:
    """Liga as compras do BNDV aos carnês do Asaas. Devolve quantas ligou. Não faz commit."""
    ligadas_vendas = select(CompraAnterior.venda_id).where(CompraAnterior.venda_id.is_not(None))
    vendas = db.scalars(
        select(Venda)
        .where(
            Venda.importada.is_(True),
            Venda.status == StatusVenda.ativa,
            Venda.id.not_in(ligadas_vendas),
        )
        .options(selectinload(Venda.veiculo))
        .order_by(Venda.id)
    ).all()
    if not vendas:
        return 0
    compras = db.scalars(
        select(CompraAnterior)
        .where(CompraAnterior.origem == ORIGEM, CompraAnterior.venda_id.is_(None))
        .order_by(CompraAnterior.id)
    ).all()
    if not compras:
        return 0
    avulsas = set(
        db.scalars(
            select(Cobranca.venda_id).where(
                Cobranca.venda_id.in_([v.id for v in vendas]),
                Cobranca.asaas_parcelamento_id.is_(None),
            )
        )
    )
    livres_v = {v.id: v for v in vendas}
    livres_c = {c.id: c for c in compras}
    ligadas = 0

    # 1) Pela placa (a descrição da cobrança no Asaas trazia a placa).
    por_placa: dict[str, list[CompraAnterior]] = {}
    for c in compras:
        if c.placa:
            por_placa.setdefault(c.placa, []).append(c)
    for v in vendas:
        placa = v.veiculo.placa
        if not placa:
            continue
        candidatas = [
            c
            for c in por_placa.get(placa, [])
            if c.id in livres_c and c.cliente_id in (None, v.cliente_id)
        ]
        if not candidatas:
            continue
        compra = min(candidatas, key=lambda c: abs((v.data_venda - c.data_venda).days))
        _ligar(db, compra, v)
        del livres_v[v.id], livres_c[compra.id]
        ligadas += 1

    # 2) Pela data, dentro do mesmo cliente: os pares mais próximos primeiro; empate não liga.
    pares: list[tuple[int, int, int]] = []  # (distância, venda, compra)
    for v in livres_v.values():
        if v.id in avulsas:
            continue
        for c in livres_c.values():
            if c.cliente_id != v.cliente_id:
                continue
            dias = _dentro(v, c)
            if dias is not None:
                pares.append((abs(dias), v.id, c.id))
    pares.sort()
    for dist, vid, cid in pares:
        if vid not in livres_v or cid not in livres_c:
            continue
        # outro par à mesma distância com a mesma venda ou a mesma compra: na dúvida, não liga
        empate = any(
            (ov == vid) != (oc == cid) and ov in livres_v and oc in livres_c
            for d, ov, oc in pares
            if d == dist
        )
        if empate:
            continue
        _ligar(db, livres_c[cid], livres_v[vid])
        del livres_v[vid], livres_c[cid]
        ligadas += 1
    if ligadas:
        db.flush()
    return ligadas
