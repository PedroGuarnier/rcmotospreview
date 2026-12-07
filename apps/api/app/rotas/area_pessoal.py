"""Minha área: rotas da área pessoal (ver `app/area_pessoal.py` para as regras de privacidade).

Tudo aqui é da pessoa logada: cada consulta filtra por `usuario_id` e um id de outra pessoa
responde 404, como se não existisse (não confirma nem que existe). Não há parâmetro de usuário
em nenhuma rota — nem o dono abre a área de outra pessoa.
"""

from datetime import date
from decimal import Decimal
from typing import Literal

from fastapi import APIRouter, Depends, File, HTTPException, Query, UploadFile, status
from fastapi.responses import FileResponse, Response
from sqlalchemy import extract, func, select
from sqlalchemy.orm import Session, selectinload

from app import area_pessoal as svc
from app import despesas as base
from app import schemas
from app.db import obter_db
from app.models import (
    CategoriaPessoal,
    HistoricoPessoal,
    ItemVeiculoPessoal,
    LancamentoPessoal,
    RecorrentePessoal,
    TipoPessoal,
    Usuario,
    VeiculoPessoal,
)
from app.permissoes import P, pode, usuario_atual
from app.rotas.auth import _conferir_senha_logado
from app.tempo import hoje

router = APIRouter(prefix="/minha-area", tags=["minha área"])

ZERO = Decimal("0.00")

FECHADA = (
    "A sua área pessoal não está liberada. Peça a um dono da loja para liberar em Equipe "
    "(se você já usava, seus dados continuam guardados)."
)


def pessoa(usuario: Usuario = Depends(usuario_atual)) -> Usuario:
    """A pessoa logada, com a área pessoal liberada pelo dono."""
    if not pode(usuario, P.area_pessoal):
        raise HTTPException(status.HTTP_403_FORBIDDEN, FECHADA)
    return usuario


def _preparar(db: Session, eu: Usuario) -> date:
    """Categorias padrão na primeira visita e os lançamentos recorrentes do mês em dia."""
    dia = hoje()
    svc.garantir_categorias(db, eu.id)
    db.commit()
    svc.gerar_recorrentes(db, dia, usuario_id=eu.id)
    return dia


def _meu(db: Session, modelo, item_id: int, eu: Usuario, nome: str):
    item = db.get(modelo, item_id)
    if item is None or item.usuario_id != eu.id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, f"{nome} não encontrado(a).")
    return item


# ---------- saída


def _ref_veiculo(v: VeiculoPessoal | None) -> schemas.VeiculoPessoalRef | None:
    if v is None:
        return None
    return schemas.VeiculoPessoalRef(id=v.id, descricao=v.descricao, tipo=v.tipo)


def _lanc_out(lanc: LancamentoPessoal, dia: date) -> schemas.LancamentoPessoalOut:
    pendente_com_data = not lanc.quitado and lanc.vencimento is not None
    return schemas.LancamentoPessoalOut(
        id=lanc.id,
        tipo=lanc.tipo,
        categoria=schemas.PessoaRef(id=lanc.categoria.id, nome=lanc.categoria.nome),
        veiculo=_ref_veiculo(lanc.veiculo),
        item_veiculo=lanc.item_veiculo,
        descricao=lanc.descricao,
        valor=lanc.valor,
        competencia=base.texto_mes(lanc.competencia),
        vencimento=lanc.vencimento,
        data_pagamento=lanc.data_pagamento,
        quitado=lanc.quitado,
        atrasado=pendente_com_data and lanc.vencimento < dia,
        dias_para_vencer=(lanc.vencimento - dia).days if pendente_com_data else None,
        observacao=lanc.observacao,
        comprovante=lanc.comprovante_arquivo is not None,
        comprovante_nome=lanc.comprovante_nome,
        recorrente_id=lanc.recorrente_id,
    )


def _rec_out(r: RecorrentePessoal) -> schemas.RecorrentePessoalOut:
    proxima = base.proxima_competencia(r)
    return schemas.RecorrentePessoalOut(
        id=r.id,
        tipo=r.tipo,
        categoria=schemas.PessoaRef(id=r.categoria.id, nome=r.categoria.nome),
        veiculo=_ref_veiculo(r.veiculo),
        item_veiculo=r.item_veiculo,
        descricao=r.descricao,
        valor=r.valor,
        dia=r.dia,
        observacao=r.observacao,
        inicio=base.texto_mes(r.inicio),
        fim=base.texto_mes(r.fim) if r.fim else None,
        ativa=r.ativa,
        proxima=base.texto_mes(proxima) if proxima else None,
    )


def _totais_out(t: svc.Totais) -> schemas.TotaisPessoais:
    return schemas.TotaisPessoais(
        entradas=t.entradas,
        recebido=t.recebido,
        a_receber=t.a_receber,
        saidas=t.saidas,
        pago=t.pago,
        a_pagar=t.a_pagar,
        vencido=t.vencido,
        saldo_previsto=t.saldo_previsto,
        saldo_realizado=t.saldo_realizado,
    )


def _alertas_out(db: Session, eu: Usuario, dia: date) -> schemas.AlertasPessoaisOut:
    lista = svc.alertas(db, eu.id, dia)
    return schemas.AlertasPessoaisOut(
        quantidade=len(lista),
        urgentes=sum(1 for a in lista if a.gravidade in ("vencido", "hoje")),
        itens=[
            schemas.AlertaPessoal(
                lancamento=_lanc_out(a.lancamento, dia), dias=a.dias, gravidade=a.gravidade
            )
            for a in lista
        ],
    )


# ---------- validações comuns


def _conferir_pagamento(dia: date | None) -> None:
    svc.conferir_data(dia, "Data do pagamento")
    if dia is not None and dia > hoje():
        raise HTTPException(422, "A data do pagamento não pode ser futura.")


def _veiculo_e_item(
    db: Session,
    eu: Usuario,
    tipo: TipoPessoal,
    veiculo_id: int | None,
    item: ItemVeiculoPessoal | None,
) -> None:
    if veiculo_id is not None:
        svc.obter_veiculo(db, eu.id, veiculo_id)
    if item is not None:
        if veiculo_id is None:
            raise HTTPException(422, "Escolha o veículo do item (IPVA, seguro…).")
        if tipo != TipoPessoal.despesa:
            raise HTTPException(422, "Item do veículo (IPVA, seguro…) é só para despesa.")


def _categoria_para(
    db: Session, eu: Usuario, tipo: TipoPessoal, categoria_id: int | None, veiculo_id: int | None
) -> int:
    """A categoria informada (da pessoa e do tipo certo); sem ela, gasto com veículo vai para
    "Veículos"."""
    if categoria_id is not None:
        return svc.obter_categoria(db, eu.id, categoria_id, tipo).id
    if veiculo_id is not None and tipo == TipoPessoal.despesa:
        categoria = svc.categoria_veiculos(db, eu.id)
        if categoria is not None:
            return categoria.id
    raise HTTPException(422, "Escolha a categoria.")


# ---------- resumo e avisos


@router.get("/resumo", response_model=schemas.ResumoPessoalOut)
def resumo(
    mes: str | None = Query(None, description="AAAA-MM (padrão: mês atual)"),
    eu: Usuario = Depends(pessoa),
    db: Session = Depends(obter_db),
):
    dia = _preparar(db, eu)
    alvo = base.mes_de(mes) if mes else base.primeiro_dia(dia)
    itens = svc.lancamentos_do_mes(db, eu.id, alvo)
    anteriores = svc.lancamentos_do_mes(db, eu.id, base.somar_meses(alvo, -1))

    def por_categoria(tipo: TipoPessoal) -> list[schemas.TotalCategoriaPessoal]:
        somas: dict[int, schemas.TotalCategoriaPessoal] = {}
        for lanc in itens:
            if lanc.tipo != tipo:
                continue
            total = somas.setdefault(
                lanc.categoria_id,
                schemas.TotalCategoriaPessoal(
                    categoria=schemas.PessoaRef(id=lanc.categoria.id, nome=lanc.categoria.nome),
                    total=ZERO,
                    quantidade=0,
                ),
            )
            total.total += lanc.valor
            total.quantidade += 1
        return sorted(somas.values(), key=lambda t: (-t.total, t.categoria.nome))

    # Veículos em uso: gasto no ano e o próximo item pendente.
    veiculos = db.scalars(
        select(VeiculoPessoal)
        .where(VeiculoPessoal.usuario_id == eu.id, VeiculoPessoal.ativo.is_(True))
        .order_by(VeiculoPessoal.descricao)
    ).all()
    gastos = _gastos_por_veiculo(db, eu, dia.year)
    resumo_veiculos = []
    for v in veiculos:
        proximo = db.scalar(
            select(LancamentoPessoal)
            .where(
                LancamentoPessoal.usuario_id == eu.id,
                LancamentoPessoal.veiculo_id == v.id,
                LancamentoPessoal.data_pagamento.is_(None),
                LancamentoPessoal.vencimento.is_not(None),
            )
            .options(selectinload(LancamentoPessoal.categoria))
            .order_by(LancamentoPessoal.vencimento, LancamentoPessoal.id)
            .limit(1)
        )
        resumo_veiculos.append(
            schemas.VeiculoResumoPessoal(
                veiculo=_ref_veiculo(v),
                gasto_no_ano=gastos.get(v.id, (ZERO, ZERO))[0],
                proximo=_lanc_out(proximo, dia) if proximo else None,
            )
        )

    vazio = (
        db.scalar(
            select(LancamentoPessoal.id).where(LancamentoPessoal.usuario_id == eu.id).limit(1)
        )
        is None
        and not veiculos
    )
    return schemas.ResumoPessoalOut(
        mes=base.texto_mes(alvo),
        hoje=dia,
        totais=_totais_out(svc.totais(itens, dia)),
        anterior=_totais_out(svc.totais(anteriores, dia)),
        saidas_por_categoria=por_categoria(TipoPessoal.despesa),
        entradas_por_categoria=por_categoria(TipoPessoal.receita),
        por_mes=[schemas.MesPessoal(**m) for m in svc.totais_por_mes(db, eu.id, alvo)],
        alertas=_alertas_out(db, eu, dia),
        proximos=[_lanc_out(lanc, dia) for lanc in svc.proximos(db, eu.id, dia)],
        veiculos=resumo_veiculos,
        vazio=vazio,
    )


@router.get("/alertas", response_model=schemas.AlertasPessoaisOut)
def ver_alertas(eu: Usuario = Depends(pessoa), db: Session = Depends(obter_db)):
    """O número do menu e a lista do que vence (veículo: 15 dias; contas: 7 dias)."""
    return _alertas_out(db, eu, _preparar(db, eu))


# ---------- categorias


def _usos(db: Session, eu: Usuario) -> dict[int, int]:
    usos: dict[int, int] = {}
    for modelo in (LancamentoPessoal, RecorrentePessoal):
        for categoria_id, quantidade in db.execute(
            select(modelo.categoria_id, func.count(modelo.id))
            .where(modelo.usuario_id == eu.id)
            .group_by(modelo.categoria_id)
        ):
            usos[categoria_id] = usos.get(categoria_id, 0) + quantidade
    return usos


def _cat_out(c: CategoriaPessoal, usos: dict[int, int]) -> schemas.CategoriaPessoalOut:
    return schemas.CategoriaPessoalOut(
        id=c.id, tipo=c.tipo, nome=c.nome, ativa=c.ativa, ordem=c.ordem, usos=usos.get(c.id, 0)
    )


@router.get("/categorias", response_model=list[schemas.CategoriaPessoalOut])
def listar_categorias(eu: Usuario = Depends(pessoa), db: Session = Depends(obter_db)):
    svc.garantir_categorias(db, eu.id)
    db.commit()
    usos = _usos(db, eu)
    categorias = db.scalars(
        select(CategoriaPessoal)
        .where(CategoriaPessoal.usuario_id == eu.id)
        .order_by(CategoriaPessoal.tipo, CategoriaPessoal.ordem, CategoriaPessoal.nome)
    ).all()
    return [_cat_out(c, usos) for c in categorias]


def _nome_livre(
    db: Session, eu: Usuario, tipo: TipoPessoal, nome: str, ignorar: int | None = None
) -> None:
    existente = db.scalar(
        select(CategoriaPessoal).where(
            CategoriaPessoal.usuario_id == eu.id,
            CategoriaPessoal.tipo == tipo,
            func.lower(CategoriaPessoal.nome) == nome.lower(),
        )
    )
    if existente is not None and existente.id != ignorar:
        raise HTTPException(
            status.HTTP_409_CONFLICT, f'Você já tem a categoria "{existente.nome}".'
        )


@router.post(
    "/categorias", response_model=schemas.CategoriaPessoalOut, status_code=status.HTTP_201_CREATED
)
def criar_categoria(
    dados: schemas.CategoriaPessoalCriar,
    eu: Usuario = Depends(pessoa),
    db: Session = Depends(obter_db),
):
    svc.garantir_categorias(db, eu.id)
    _nome_livre(db, eu, dados.tipo, dados.nome)
    ordem = db.scalar(
        select(func.coalesce(func.max(CategoriaPessoal.ordem), -1) + 1).where(
            CategoriaPessoal.usuario_id == eu.id, CategoriaPessoal.tipo == dados.tipo
        )
    )
    categoria = CategoriaPessoal(usuario_id=eu.id, tipo=dados.tipo, nome=dados.nome, ordem=ordem)
    db.add(categoria)
    db.commit()
    return _cat_out(categoria, {})


@router.patch("/categorias/{categoria_id}", response_model=schemas.CategoriaPessoalOut)
def editar_categoria(
    categoria_id: int,
    dados: schemas.CategoriaPessoalEditar,
    eu: Usuario = Depends(pessoa),
    db: Session = Depends(obter_db),
):
    categoria = _meu(db, CategoriaPessoal, categoria_id, eu, "Categoria")
    if dados.nome is not None:
        _nome_livre(db, eu, categoria.tipo, dados.nome, categoria.id)
        categoria.nome = dados.nome
    if dados.ativa is not None and dados.ativa != categoria.ativa:
        if not dados.ativa:
            ativas = db.scalar(
                select(func.count(CategoriaPessoal.id)).where(
                    CategoriaPessoal.usuario_id == eu.id,
                    CategoriaPessoal.tipo == categoria.tipo,
                    CategoriaPessoal.ativa.is_(True),
                )
            )
            if ativas <= 1:
                raise HTTPException(status.HTTP_409_CONFLICT, "Deixe ao menos uma categoria ativa.")
        categoria.ativa = dados.ativa
    db.commit()
    return _cat_out(categoria, _usos(db, eu))


@router.delete("/categorias/{categoria_id}", status_code=status.HTTP_204_NO_CONTENT)
def excluir_categoria(
    categoria_id: int, eu: Usuario = Depends(pessoa), db: Session = Depends(obter_db)
):
    categoria = _meu(db, CategoriaPessoal, categoria_id, eu, "Categoria")
    if _usos(db, eu).get(categoria.id):
        raise HTTPException(
            status.HTTP_409_CONFLICT, "Esta categoria tem lançamentos: desative em vez de excluir."
        )
    restantes = db.scalar(
        select(func.count(CategoriaPessoal.id)).where(
            CategoriaPessoal.usuario_id == eu.id, CategoriaPessoal.tipo == categoria.tipo
        )
    )
    if restantes <= 1:
        raise HTTPException(status.HTTP_409_CONFLICT, "Deixe ao menos uma categoria.")
    db.delete(categoria)
    db.commit()


# ---------- lançamentos


@router.get("/lancamentos", response_model=schemas.LancamentosPessoaisOut)
def listar_lancamentos(
    mes: str | None = Query(None, description="AAAA-MM (padrão: mês atual)"),
    tipo: TipoPessoal | None = None,
    categoria_id: int | None = None,
    pendentes: bool = False,
    busca: str | None = Query(None, max_length=100),
    eu: Usuario = Depends(pessoa),
    db: Session = Depends(obter_db),
):
    dia = _preparar(db, eu)
    alvo = base.mes_de(mes) if mes else base.primeiro_dia(dia)
    todos = svc.lancamentos_do_mes(db, eu.id, alvo)
    termo = (busca or "").strip().lower()
    itens = [
        lanc
        for lanc in todos
        if (tipo is None or lanc.tipo == tipo)
        and (categoria_id is None or lanc.categoria_id == categoria_id)
        and (not pendentes or not lanc.quitado)
        and (not termo or termo in lanc.descricao.lower())
    ]
    return schemas.LancamentosPessoaisOut(
        mes=base.texto_mes(alvo),
        hoje=dia,
        itens=[_lanc_out(lanc, dia) for lanc in itens],
        totais=_totais_out(svc.totais(todos, dia)),
    )


@router.post(
    "/lancamentos",
    response_model=schemas.LancamentoPessoalOut,
    status_code=status.HTTP_201_CREATED,
)
def criar_lancamento(
    dados: schemas.LancamentoPessoalCriar,
    eu: Usuario = Depends(pessoa),
    db: Session = Depends(obter_db),
):
    svc.garantir_categorias(db, eu.id)
    _conferir_pagamento(dados.data_pagamento)
    svc.conferir_data(dados.vencimento, "Data de vencimento")
    _veiculo_e_item(db, eu, dados.tipo, dados.veiculo_id, dados.item_veiculo)
    dia = hoje()
    lanc = LancamentoPessoal(
        usuario_id=eu.id,
        tipo=dados.tipo,
        categoria_id=_categoria_para(db, eu, dados.tipo, dados.categoria_id, dados.veiculo_id),
        veiculo_id=dados.veiculo_id,
        item_veiculo=dados.item_veiculo,
        descricao=dados.descricao,
        valor=dados.valor,
        competencia=svc.competencia_de(dados.vencimento, dados.data_pagamento, dia),
        vencimento=dados.vencimento,
        data_pagamento=dados.data_pagamento,
        observacao=dados.observacao,
    )
    db.add(lanc)
    db.commit()
    db.refresh(lanc)
    return _lanc_out(lanc, dia)


@router.get("/lancamentos/{lancamento_id}", response_model=schemas.LancamentoPessoalOut)
def ver_lancamento(
    lancamento_id: int, eu: Usuario = Depends(pessoa), db: Session = Depends(obter_db)
):
    return _lanc_out(_meu(db, LancamentoPessoal, lancamento_id, eu, "Lançamento"), hoje())


@router.patch("/lancamentos/{lancamento_id}", response_model=schemas.LancamentoPessoalOut)
def editar_lancamento(
    lancamento_id: int,
    dados: schemas.LancamentoPessoalEditar,
    eu: Usuario = Depends(pessoa),
    db: Session = Depends(obter_db),
):
    """Só os campos enviados mudam. O mês acompanha o vencimento (ou o pagamento), menos no
    lançamento gerado pela recorrente, que fica no mês em que foi gerado."""
    lanc = _meu(db, LancamentoPessoal, lancamento_id, eu, "Lançamento")
    enviados = dados.model_fields_set
    veiculo_id = dados.veiculo_id if "veiculo_id" in enviados else lanc.veiculo_id
    item = dados.item_veiculo if "item_veiculo" in enviados else lanc.item_veiculo
    if veiculo_id is None:
        item = None  # sem veículo não há item de veículo
    _veiculo_e_item(db, eu, lanc.tipo, veiculo_id, item)
    lanc.veiculo_id, lanc.item_veiculo = veiculo_id, item
    if "categoria_id" in enviados and dados.categoria_id is not None:
        if dados.categoria_id != lanc.categoria_id:
            svc.obter_categoria(db, eu.id, dados.categoria_id, lanc.tipo)
        lanc.categoria_id = dados.categoria_id
    for campo in ("descricao", "valor"):
        if campo in enviados and getattr(dados, campo) is not None:
            setattr(lanc, campo, getattr(dados, campo))
    if "observacao" in enviados:
        lanc.observacao = dados.observacao
    if "data_pagamento" in enviados:
        _conferir_pagamento(dados.data_pagamento)
        lanc.data_pagamento = dados.data_pagamento
    if "vencimento" in enviados:
        svc.conferir_data(dados.vencimento, "Data de vencimento")
        lanc.vencimento = dados.vencimento
    if lanc.recorrente_id is None and enviados & {"vencimento", "data_pagamento"}:
        lanc.competencia = svc.competencia_de(lanc.vencimento, lanc.data_pagamento, hoje())
    db.commit()
    db.refresh(lanc)
    return _lanc_out(lanc, hoje())


@router.delete("/lancamentos/{lancamento_id}", status_code=status.HTTP_204_NO_CONTENT)
def excluir_lancamento(
    lancamento_id: int, eu: Usuario = Depends(pessoa), db: Session = Depends(obter_db)
):
    """Lançamento gerado pela recorrente não volta a ser gerado (o mês já passou por ela)."""
    lanc = _meu(db, LancamentoPessoal, lancamento_id, eu, "Lançamento")
    arquivo = lanc.comprovante_arquivo
    db.delete(lanc)
    db.commit()
    base.apagar_comprovante(arquivo)


# ---------- comprovante (privado: só a própria pessoa baixa)


@router.post(
    "/lancamentos/{lancamento_id}/comprovante", response_model=schemas.LancamentoPessoalOut
)
def anexar_comprovante(
    lancamento_id: int,
    arquivo: UploadFile = File(...),
    eu: Usuario = Depends(pessoa),
    db: Session = Depends(obter_db),
):
    lanc = _meu(db, LancamentoPessoal, lancamento_id, eu, "Lançamento")
    caminho, tipo = base.salvar_comprovante(
        lanc.id, base.ler_comprovante(arquivo), pasta=f"pessoal/{eu.id}"
    )
    anterior = lanc.comprovante_arquivo
    lanc.comprovante_arquivo = caminho
    lanc.comprovante_tipo = tipo
    lanc.comprovante_nome = base.nome_original(arquivo.filename)
    try:
        db.commit()
    except Exception:
        base.apagar_comprovante(caminho)
        raise
    base.apagar_comprovante(anterior)
    db.refresh(lanc)
    return _lanc_out(lanc, hoje())


@router.get("/lancamentos/{lancamento_id}/comprovante")
def baixar_comprovante(
    lancamento_id: int, eu: Usuario = Depends(pessoa), db: Session = Depends(obter_db)
):
    lanc = _meu(db, LancamentoPessoal, lancamento_id, eu, "Lançamento")
    if not lanc.comprovante_arquivo:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Este lançamento não tem comprovante.")
    tipo = lanc.comprovante_tipo or "application/octet-stream"
    return FileResponse(
        base.caminho_comprovante(lanc.comprovante_arquivo),
        media_type=tipo,
        filename=f"comprovante-{lanc.id}.{base.TIPOS_COMPROVANTE.get(tipo, 'bin')}",
        headers={"Cache-Control": "private, no-store", "X-Content-Type-Options": "nosniff"},
    )


@router.delete(
    "/lancamentos/{lancamento_id}/comprovante", response_model=schemas.LancamentoPessoalOut
)
def remover_comprovante(
    lancamento_id: int, eu: Usuario = Depends(pessoa), db: Session = Depends(obter_db)
):
    lanc = _meu(db, LancamentoPessoal, lancamento_id, eu, "Lançamento")
    arquivo = lanc.comprovante_arquivo
    lanc.comprovante_arquivo = lanc.comprovante_nome = lanc.comprovante_tipo = None
    db.commit()
    base.apagar_comprovante(arquivo)
    db.refresh(lanc)
    return _lanc_out(lanc, hoje())


# ---------- recorrentes


@router.get("/recorrentes", response_model=list[schemas.RecorrentePessoalOut])
def listar_recorrentes(eu: Usuario = Depends(pessoa), db: Session = Depends(obter_db)):
    recorrentes = db.scalars(
        select(RecorrentePessoal)
        .where(RecorrentePessoal.usuario_id == eu.id)
        .options(selectinload(RecorrentePessoal.categoria), selectinload(RecorrentePessoal.veiculo))
        .order_by(
            RecorrentePessoal.ativa.desc(),
            RecorrentePessoal.tipo.desc(),  # receitas primeiro
            RecorrentePessoal.dia,
            RecorrentePessoal.id,
        )
    ).all()
    return [_rec_out(r) for r in recorrentes]


@router.post(
    "/recorrentes",
    response_model=schemas.RecorrentePessoalOut,
    status_code=status.HTTP_201_CREATED,
)
def criar_recorrente(
    dados: schemas.RecorrentePessoalCriar,
    eu: Usuario = Depends(pessoa),
    db: Session = Depends(obter_db),
):
    svc.garantir_categorias(db, eu.id)
    dia = hoje()
    mes_atual = base.primeiro_dia(dia)
    inicio = base.mes_de(dados.inicio) if dados.inicio else mes_atual
    if inicio < base.somar_meses(mes_atual, -base.MESES_RETROATIVOS):
        raise HTTPException(
            422, f"O primeiro mês pode ser no máximo {base.MESES_RETROATIVOS} meses atrás."
        )
    fim = base.mes_de(dados.fim) if dados.fim else None
    if fim is not None and fim < inicio:
        raise HTTPException(422, "O último mês não pode ser antes do primeiro.")
    _veiculo_e_item(db, eu, dados.tipo, dados.veiculo_id, dados.item_veiculo)
    recorrente = RecorrentePessoal(
        usuario_id=eu.id,
        tipo=dados.tipo,
        categoria_id=_categoria_para(db, eu, dados.tipo, dados.categoria_id, dados.veiculo_id),
        veiculo_id=dados.veiculo_id,
        item_veiculo=dados.item_veiculo,
        descricao=dados.descricao,
        valor=dados.valor,
        dia=dados.dia,
        observacao=dados.observacao,
        inicio=inicio,
        fim=fim,
    )
    db.add(recorrente)
    db.flush()
    svc.gerar_recorrentes(db, dia, usuario_id=eu.id, recorrente_id=recorrente.id)
    db.refresh(recorrente)
    return _rec_out(recorrente)


@router.patch("/recorrentes/{recorrente_id}", response_model=schemas.RecorrentePessoalOut)
def editar_recorrente(
    recorrente_id: int,
    dados: schemas.RecorrentePessoalEditar,
    eu: Usuario = Depends(pessoa),
    db: Session = Depends(obter_db),
):
    """Vale para os próximos meses; os lançamentos já gerados são editados na lista."""
    rec = _meu(db, RecorrentePessoal, recorrente_id, eu, "Recorrente")
    enviados = dados.model_fields_set
    veiculo_id = dados.veiculo_id if "veiculo_id" in enviados else rec.veiculo_id
    item = dados.item_veiculo if "item_veiculo" in enviados else rec.item_veiculo
    if veiculo_id is None:
        item = None
    _veiculo_e_item(db, eu, rec.tipo, veiculo_id, item)
    rec.veiculo_id, rec.item_veiculo = veiculo_id, item
    if "categoria_id" in enviados and dados.categoria_id is not None:
        if dados.categoria_id != rec.categoria_id:
            svc.obter_categoria(db, eu.id, dados.categoria_id, rec.tipo)
        rec.categoria_id = dados.categoria_id
    for campo in ("descricao", "valor", "dia"):
        if campo in enviados and getattr(dados, campo) is not None:
            setattr(rec, campo, getattr(dados, campo))
    if "observacao" in enviados:
        rec.observacao = dados.observacao
    if "fim" in enviados:
        fim = base.mes_de(dados.fim) if dados.fim else None
        if fim is not None and fim < rec.inicio:
            raise HTTPException(422, "O último mês não pode ser antes do primeiro.")
        rec.fim = fim
    dia = hoje()
    if "ativa" in enviados and dados.ativa is not None and dados.ativa != rec.ativa:
        rec.ativa = dados.ativa
        if dados.ativa:
            # Retomada: volta a lançar a partir deste mês (não cobre o período pausado).
            anterior = base.somar_meses(base.primeiro_dia(dia), -1)
            if rec.gerada_ate is None or rec.gerada_ate < anterior:
                rec.gerada_ate = max(anterior, base.somar_meses(rec.inicio, -1))
    db.flush()
    svc.gerar_recorrentes(db, dia, usuario_id=eu.id, recorrente_id=rec.id)
    db.refresh(rec)
    return _rec_out(rec)


@router.delete("/recorrentes/{recorrente_id}", status_code=status.HTTP_204_NO_CONTENT)
def excluir_recorrente(
    recorrente_id: int, eu: Usuario = Depends(pessoa), db: Session = Depends(obter_db)
):
    """Para de lançar. Os lançamentos já gerados continuam (sem o vínculo)."""
    rec = _meu(db, RecorrentePessoal, recorrente_id, eu, "Recorrente")
    for lanc in db.scalars(
        select(LancamentoPessoal).where(LancamentoPessoal.recorrente_id == rec.id)
    ):
        lanc.recorrente_id = None
    db.delete(rec)
    db.commit()


# ---------- veículos


def _gastos_por_veiculo(db: Session, eu: Usuario, ano: int) -> dict[int, tuple[Decimal, Decimal]]:
    """veículo → (gasto no ano, gasto total). Gasto = despesas do veículo (pagas ou não)."""
    no_ano = func.sum(LancamentoPessoal.valor).filter(
        extract("year", LancamentoPessoal.competencia) == ano
    )
    linhas = db.execute(
        select(LancamentoPessoal.veiculo_id, no_ano, func.sum(LancamentoPessoal.valor))
        .where(
            LancamentoPessoal.usuario_id == eu.id,
            LancamentoPessoal.veiculo_id.is_not(None),
            LancamentoPessoal.tipo == TipoPessoal.despesa,
        )
        .group_by(LancamentoPessoal.veiculo_id)
    ).all()
    return {v: (Decimal(a or 0), Decimal(t or 0)) for v, a, t in linhas}


def _pendentes_por_veiculo(db: Session, eu: Usuario) -> dict[int, int]:
    return dict(
        db.execute(
            select(LancamentoPessoal.veiculo_id, func.count(LancamentoPessoal.id))
            .where(
                LancamentoPessoal.usuario_id == eu.id,
                LancamentoPessoal.veiculo_id.is_not(None),
                LancamentoPessoal.data_pagamento.is_(None),
            )
            .group_by(LancamentoPessoal.veiculo_id)
        ).all()
    )


def _veiculo_out(
    v: VeiculoPessoal, gastos: dict[int, tuple[Decimal, Decimal]], pendentes: dict[int, int]
) -> dict:
    ano, total = gastos.get(v.id, (ZERO, ZERO))
    return {
        "id": v.id,
        "tipo": v.tipo,
        "descricao": v.descricao,
        "placa": v.placa,
        "ano": v.ano,
        "cor": v.cor,
        "observacao": v.observacao,
        "ativo": v.ativo,
        "gasto_no_ano": ano,
        "gasto_total": total,
        "pendentes": pendentes.get(v.id, 0),
    }


@router.get("/veiculos", response_model=list[schemas.VeiculoPessoalOut])
def listar_veiculos(eu: Usuario = Depends(pessoa), db: Session = Depends(obter_db)):
    veiculos = db.scalars(
        select(VeiculoPessoal)
        .where(VeiculoPessoal.usuario_id == eu.id)
        .order_by(VeiculoPessoal.ativo.desc(), VeiculoPessoal.descricao)
    ).all()
    gastos = _gastos_por_veiculo(db, eu, hoje().year)
    pendentes = _pendentes_por_veiculo(db, eu)
    return [schemas.VeiculoPessoalOut(**_veiculo_out(v, gastos, pendentes)) for v in veiculos]


@router.post(
    "/veiculos", response_model=schemas.VeiculoPessoalOut, status_code=status.HTTP_201_CREATED
)
def criar_veiculo(
    dados: schemas.VeiculoPessoalCriar,
    eu: Usuario = Depends(pessoa),
    db: Session = Depends(obter_db),
):
    svc.garantir_categorias(db, eu.id)
    veiculo = VeiculoPessoal(usuario_id=eu.id, **dados.model_dump())
    db.add(veiculo)
    db.commit()
    return schemas.VeiculoPessoalOut(**_veiculo_out(veiculo, {}, {}))


@router.get("/veiculos/{veiculo_id}", response_model=schemas.VeiculoPessoalDetalhe)
def ver_veiculo(veiculo_id: int, eu: Usuario = Depends(pessoa), db: Session = Depends(obter_db)):
    veiculo = _meu(db, VeiculoPessoal, veiculo_id, eu, "Veículo")
    dia = _preparar(db, eu)
    lancamentos = db.scalars(
        select(LancamentoPessoal)
        .where(LancamentoPessoal.usuario_id == eu.id, LancamentoPessoal.veiculo_id == veiculo.id)
        .options(selectinload(LancamentoPessoal.categoria), selectinload(LancamentoPessoal.veiculo))
        .order_by(
            func.coalesce(LancamentoPessoal.vencimento, LancamentoPessoal.data_pagamento).desc(),
            LancamentoPessoal.id.desc(),
        )
    ).all()
    por_item: dict[ItemVeiculoPessoal | None, Decimal] = {}
    for lanc in lancamentos:
        if lanc.tipo == TipoPessoal.despesa and lanc.competencia.year == dia.year:
            por_item[lanc.item_veiculo] = por_item.get(lanc.item_veiculo, ZERO) + lanc.valor
    proximos = sorted(
        (lanc for lanc in lancamentos if not lanc.quitado and lanc.vencimento),
        key=lambda lanc: lanc.vencimento,
    )
    return schemas.VeiculoPessoalDetalhe(
        **_veiculo_out(
            veiculo, _gastos_por_veiculo(db, eu, dia.year), _pendentes_por_veiculo(db, eu)
        ),
        lancamentos=[_lanc_out(lanc, dia) for lanc in lancamentos],
        por_item_no_ano=[
            schemas.ItemVeiculoTotal(item=item, total=total)
            for item, total in sorted(por_item.items(), key=lambda par: -par[1])
        ],
        proximos=[_lanc_out(lanc, dia) for lanc in proximos],
    )


@router.patch("/veiculos/{veiculo_id}", response_model=schemas.VeiculoPessoalOut)
def editar_veiculo(
    veiculo_id: int,
    dados: schemas.VeiculoPessoalEditar,
    eu: Usuario = Depends(pessoa),
    db: Session = Depends(obter_db),
):
    veiculo = _meu(db, VeiculoPessoal, veiculo_id, eu, "Veículo")
    enviados = dados.model_fields_set
    for campo in ("tipo", "descricao", "ativo"):
        if campo in enviados and getattr(dados, campo) is not None:
            setattr(veiculo, campo, getattr(dados, campo))
    for campo in ("placa", "ano", "cor", "observacao"):
        if campo in enviados:
            setattr(veiculo, campo, getattr(dados, campo))
    db.commit()
    return schemas.VeiculoPessoalOut(
        **_veiculo_out(
            veiculo, _gastos_por_veiculo(db, eu, hoje().year), _pendentes_por_veiculo(db, eu)
        )
    )


@router.delete("/veiculos/{veiculo_id}", status_code=status.HTTP_204_NO_CONTENT)
def excluir_veiculo(
    veiculo_id: int, eu: Usuario = Depends(pessoa), db: Session = Depends(obter_db)
):
    """Os lançamentos continuam (sem o veículo e sem o item). Para só tirar da lista e dos
    avisos, guardando o histórico de gastos, use "guardar" (ativo = falso)."""
    veiculo = _meu(db, VeiculoPessoal, veiculo_id, eu, "Veículo")
    for modelo in (LancamentoPessoal, RecorrentePessoal):
        for item in db.scalars(select(modelo).where(modelo.veiculo_id == veiculo.id)):
            item.veiculo_id = None
            item.item_veiculo = None
    db.delete(veiculo)
    db.commit()


# ---------- histórico (só da própria pessoa)


@router.get("/historico", response_model=list[schemas.EventoPessoalOut])
def historico(
    antes_de: int | None = Query(None, description="Paginação: id do último evento já visto"),
    limite: int = Query(50, ge=1, le=200),
    eu: Usuario = Depends(pessoa),
    db: Session = Depends(obter_db),
):
    consulta = select(HistoricoPessoal).where(HistoricoPessoal.usuario_id == eu.id)
    if antes_de is not None:
        consulta = consulta.where(HistoricoPessoal.id < antes_de)
    return db.scalars(consulta.order_by(HistoricoPessoal.id.desc()).limit(limite)).all()


# ---------- baixar tudo e apagar tudo


@router.get("/exportar")
def exportar(
    formato: Literal["xlsx", "csv"] = "xlsx",
    eu: Usuario = Depends(pessoa),
    db: Session = Depends(obter_db),
):
    conteudo, nome, tipo = svc.exportar(db, eu, hoje(), formato)
    return Response(
        conteudo,
        media_type=tipo,
        headers={
            "Content-Disposition": f'attachment; filename="{nome}"',
            "Cache-Control": "private, no-store",
        },
    )


@router.post("/apagar-tudo", status_code=status.HTTP_204_NO_CONTENT)
def apagar_tudo(
    dados: schemas.ApagarAreaPessoal,
    eu: Usuario = Depends(pessoa),
    db: Session = Depends(obter_db),
):
    """Apaga a área pessoal inteira da própria pessoa, com a senha e a palavra APAGAR.
    Não dá para desfazer (só o backup do servidor ainda terá a cópia até ele girar)."""
    if dados.confirmacao.strip().upper() != "APAGAR":
        raise HTTPException(422, "Para confirmar, escreva APAGAR.")
    _conferir_senha_logado(db, eu, dados.senha)
    arquivos = svc.apagar_tudo(db, eu.id)
    db.commit()
    for arquivo in arquivos:
        base.apagar_comprovante(arquivo)
