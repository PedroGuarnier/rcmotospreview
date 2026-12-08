"""Metas mensais por vendedor: progresso calculado das vendas ativas do mês (data da venda),
pelo vendedor da venda. Quantidade = veículos vendidos; faturamento = soma do valor das vendas."""

from calendar import monthrange
from datetime import date
from decimal import ROUND_HALF_UP, Decimal

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app import schemas
from app.despesas import somar_meses, texto_mes
from app.models import MetaVendedor, Perfil, StatusVenda, TipoVeiculo, Usuario, Veiculo, Venda
from app.permissoes import P, pode

ZERO = Decimal("0.00")
CAMPOS = (
    "quantidade",
    "faturamento",
    "quantidade_moto",
    "quantidade_carro",
    "faturamento_moto",
    "faturamento_carro",
)

Numeros = dict[TipoVeiculo, tuple[int, Decimal]]


def realizado(db: Session, mes: date, vendedor_ids: list[int]) -> dict[int, Numeros]:
    """Quantidade e faturamento por vendedor e tipo no mês."""
    if not vendedor_ids:
        return {}
    linhas = db.execute(
        select(Venda.vendedor_id, Veiculo.tipo, func.count(Venda.id), func.sum(Venda.valor))
        .join(Venda.veiculo)
        .where(
            Venda.status == StatusVenda.ativa,
            Venda.importada.is_(False),
            Venda.data_venda >= mes,
            Venda.data_venda < somar_meses(mes, 1),
            Venda.vendedor_id.in_(vendedor_ids),
        )
        .group_by(Venda.vendedor_id, Veiculo.tipo)
    ).all()
    saida: dict[int, Numeros] = {}
    for vendedor_id, tipo, qtd, total in linhas:
        saida.setdefault(vendedor_id, {})[tipo] = (qtd, Decimal(total or 0))
    return saida


def _pct(feito: Decimal | int, meta: Decimal | int) -> Decimal:
    return (Decimal(feito) * 100 / Decimal(meta)).quantize(Decimal("0.1"), rounding=ROUND_HALF_UP)


def montar(meta: MetaVendedor, numeros: Numeros) -> schemas.MetaOut:
    moto = numeros.get(TipoVeiculo.moto, (0, ZERO))
    carro = numeros.get(TipoVeiculo.carro, (0, ZERO))
    feito = {
        "quantidade": moto[0] + carro[0],
        "faturamento": moto[1] + carro[1],
        "quantidade_moto": moto[0],
        "quantidade_carro": carro[0],
        "faturamento_moto": moto[1],
        "faturamento_carro": carro[1],
    }
    percentuais = {
        campo: _pct(feito[campo], getattr(meta, campo))
        for campo in CAMPOS
        if getattr(meta, campo)  # 0 ou vazio = sem meta naquilo
    }
    return schemas.MetaOut(
        vendedor=schemas.PessoaRef.model_validate(meta.vendedor),
        mes=texto_mes(meta.mes),
        **{campo: getattr(meta, campo) for campo in CAMPOS},
        realizado=schemas.NumerosMeta(
            quantidade=feito["quantidade"], faturamento=feito["faturamento"]
        ),
        realizado_moto=schemas.NumerosMeta(quantidade=moto[0], faturamento=moto[1]),
        realizado_carro=schemas.NumerosMeta(quantidade=carro[0], faturamento=carro[1]),
        percentuais=percentuais,
        percentual=min(percentuais.values()) if percentuais else None,
        batida=bool(percentuais) and all(p >= 100 for p in percentuais.values()),
    )


def metas_do_mes(db: Session, mes: date, vendedor_id: int | None = None) -> list[schemas.MetaOut]:
    consulta = select(MetaVendedor).where(MetaVendedor.mes == mes)
    if vendedor_id is not None:
        consulta = consulta.where(MetaVendedor.vendedor_id == vendedor_id)
    metas = list(db.scalars(consulta))
    numeros = realizado(db, mes, [m.vendedor_id for m in metas])
    saida = [montar(m, numeros.get(m.vendedor_id, {})) for m in metas]
    # Quem está mais perto de bater primeiro; sem meta definida no fim.
    return sorted(saida, key=lambda m: (-(m.percentual or Decimal(-1)), m.vendedor.nome))


def historico(db: Session, vendedor_id: int, ate: date, meses: int) -> list[schemas.MetaOut]:
    desde = somar_meses(ate, -(meses - 1))
    metas = db.scalars(
        select(MetaVendedor)
        .where(
            MetaVendedor.vendedor_id == vendedor_id,
            MetaVendedor.mes >= desde,
            MetaVendedor.mes <= ate,
        )
        .order_by(MetaVendedor.mes.desc())
    ).all()
    return [montar(m, realizado(db, m.mes, [vendedor_id]).get(vendedor_id, {})) for m in metas]


def vendedores(db: Session) -> list[Usuario]:
    """Quem pode ter meta: usuários ativos que registram venda (vendedores primeiro)."""
    usuarios = db.scalars(select(Usuario).where(Usuario.ativo.is_(True))).all()
    candidatos = [u for u in usuarios if pode(u, P.vendas_registrar)]
    return sorted(candidatos, key=lambda u: (u.perfil != Perfil.vendedor, u.nome.lower()))


def dias(mes: date, hoje: date) -> tuple[int, int]:
    """(dias no mês, dias já transcorridos contando hoje; 0 se o mês ainda não começou)."""
    total = monthrange(mes.year, mes.month)[1]
    if hoje < mes:
        return total, 0
    if hoje >= somar_meses(mes, 1):
        return total, total
    return total, hoje.day
