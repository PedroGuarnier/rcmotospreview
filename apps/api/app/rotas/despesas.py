"""Despesas da loja: lançamento, recorrentes, categorias e comprovante (arquivo privado).

Dono e financeiro lançam e editam; o gerente vê; o vendedor não vê. Categorias: só o dono.
"""

from datetime import date
from decimal import Decimal

from fastapi import APIRouter, Depends, File, HTTPException, Query, UploadFile, status
from fastapi.responses import FileResponse
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app import despesas as svc
from app import schemas
from app.db import obter_db
from app.models import CategoriaDespesa, Despesa, DespesaRecorrente, Usuario
from app.permissoes import P, exigir
from app.tempo import hoje

router = APIRouter(prefix="/despesas", tags=["despesas"])

ZERO = Decimal("0.00")


def _ref(categoria: CategoriaDespesa) -> schemas.PessoaRef:
    return schemas.PessoaRef(id=categoria.id, nome=categoria.nome)


def _despesa_out(d: Despesa, dia: date) -> schemas.DespesaOut:
    return schemas.DespesaOut(
        id=d.id,
        categoria=_ref(d.categoria),
        descricao=d.descricao,
        valor=d.valor,
        competencia=svc.texto_mes(d.competencia),
        vencimento=d.vencimento,
        data_pagamento=d.data_pagamento,
        paga=d.paga,
        vencida=not d.paga and d.vencimento is not None and d.vencimento < dia,
        forma=d.forma,
        observacao=d.observacao,
        comprovante=d.comprovante_arquivo is not None,
        comprovante_nome=d.comprovante_nome,
        recorrente_id=d.recorrente_id,
        registrado_por=d.registrado_por.nome if d.registrado_por else None,
        criado_em=d.criado_em,
    )


def _recorrente_out(r: DespesaRecorrente) -> schemas.RecorrenteOut:
    proxima = svc.proxima_competencia(r)
    return schemas.RecorrenteOut(
        id=r.id,
        categoria=_ref(r.categoria),
        descricao=r.descricao,
        valor=r.valor,
        dia=r.dia,
        forma=r.forma,
        observacao=r.observacao,
        inicio=svc.texto_mes(r.inicio),
        fim=svc.texto_mes(r.fim) if r.fim else None,
        ativa=r.ativa,
        gerada_ate=svc.texto_mes(r.gerada_ate) if r.gerada_ate else None,
        proxima=svc.texto_mes(proxima) if proxima else None,
    )


def _conferir_data(dia: date | None, nome: str) -> None:
    """Data fora de 2000–2099 é erro de digitação (e viraria competência que a tela não abre)."""
    if dia is not None and not svc.ANO_MIN <= dia.year <= svc.ANO_MAX:
        raise HTTPException(422, f"{nome} inválida: confira o ano.")


def _conferir_pagamento(data_pagamento: date | None) -> None:
    _conferir_data(data_pagamento, "Data de pagamento")
    if data_pagamento is not None and data_pagamento > hoje():
        raise HTTPException(422, "A data de pagamento não pode ser futura.")


# ---------- categorias


@router.get("/categorias", response_model=list[schemas.CategoriaDespesaOut])
def listar_categorias(
    _: Usuario = Depends(exigir(P.despesas_ver)), db: Session = Depends(obter_db)
):
    svc.garantir_categorias(db)
    db.commit()
    uso = dict(
        db.execute(
            select(Despesa.categoria_id, func.count(Despesa.id)).group_by(Despesa.categoria_id)
        ).all()
    )
    recorrentes = dict(
        db.execute(
            select(DespesaRecorrente.categoria_id, func.count(DespesaRecorrente.id)).group_by(
                DespesaRecorrente.categoria_id
            )
        ).all()
    )
    categorias = db.scalars(
        select(CategoriaDespesa).order_by(CategoriaDespesa.ordem, CategoriaDespesa.nome)
    ).all()
    return [
        schemas.CategoriaDespesaOut(
            id=c.id,
            nome=c.nome,
            ativa=c.ativa,
            ordem=c.ordem,
            despesas=uso.get(c.id, 0) + recorrentes.get(c.id, 0),
        )
        for c in categorias
    ]


def _nome_livre(db: Session, nome: str, ignorar_id: int | None = None) -> None:
    existente = db.scalar(
        select(CategoriaDespesa).where(func.lower(CategoriaDespesa.nome) == nome.lower())
    )
    if existente is not None and existente.id != ignorar_id:
        raise HTTPException(status.HTTP_409_CONFLICT, f'Já existe a categoria "{existente.nome}".')


@router.post(
    "/categorias", response_model=schemas.CategoriaDespesaOut, status_code=status.HTTP_201_CREATED
)
def criar_categoria(
    dados: schemas.CategoriaDespesaCriar,
    _: Usuario = Depends(exigir(P.despesas_categorias)),
    db: Session = Depends(obter_db),
):
    svc.garantir_categorias(db)
    _nome_livre(db, dados.nome)
    ordem = db.scalar(select(func.coalesce(func.max(CategoriaDespesa.ordem), -1) + 1))
    categoria = CategoriaDespesa(nome=dados.nome, ordem=ordem)
    db.add(categoria)
    db.commit()
    return schemas.CategoriaDespesaOut(
        id=categoria.id, nome=categoria.nome, ativa=True, ordem=categoria.ordem, despesas=0
    )


@router.patch("/categorias/{categoria_id}", response_model=schemas.CategoriaDespesaOut)
def editar_categoria(
    categoria_id: int,
    dados: schemas.CategoriaDespesaEditar,
    _: Usuario = Depends(exigir(P.despesas_categorias)),
    db: Session = Depends(obter_db),
):
    categoria = db.get(CategoriaDespesa, categoria_id)
    if categoria is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Categoria não encontrada.")
    if dados.nome is not None:
        _nome_livre(db, dados.nome, categoria.id)
        categoria.nome = dados.nome
    if dados.ativa is not None:
        if not dados.ativa and categoria.ativa:
            ativas = db.scalar(
                select(func.count(CategoriaDespesa.id)).where(CategoriaDespesa.ativa.is_(True))
            )
            if ativas <= 1:
                raise HTTPException(status.HTTP_409_CONFLICT, "Deixe ao menos uma categoria ativa.")
        categoria.ativa = dados.ativa
    if dados.ordem is not None:
        categoria.ordem = dados.ordem
    db.commit()
    usadas = db.scalar(select(func.count(Despesa.id)).where(Despesa.categoria_id == categoria.id))
    return schemas.CategoriaDespesaOut(
        id=categoria.id,
        nome=categoria.nome,
        ativa=categoria.ativa,
        ordem=categoria.ordem,
        despesas=usadas,
    )


@router.delete("/categorias/{categoria_id}", status_code=status.HTTP_204_NO_CONTENT)
def excluir_categoria(
    categoria_id: int,
    _: Usuario = Depends(exigir(P.despesas_categorias)),
    db: Session = Depends(obter_db),
):
    categoria = db.get(CategoriaDespesa, categoria_id)
    if categoria is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Categoria não encontrada.")
    em_uso = db.scalar(
        select(Despesa.id).where(Despesa.categoria_id == categoria.id).limit(1)
    ) or db.scalar(
        select(DespesaRecorrente.id).where(DespesaRecorrente.categoria_id == categoria.id).limit(1)
    )
    if em_uso:
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            "Esta categoria tem despesas lançadas: desative em vez de excluir.",
        )
    if db.scalar(select(func.count(CategoriaDespesa.id))) <= 1:
        raise HTTPException(status.HTTP_409_CONFLICT, "Deixe ao menos uma categoria.")
    db.delete(categoria)
    db.commit()


# ---------- recorrentes


@router.get("/recorrentes", response_model=list[schemas.RecorrenteOut])
def listar_recorrentes(
    _: Usuario = Depends(exigir(P.despesas_ver)), db: Session = Depends(obter_db)
):
    recorrentes = db.scalars(
        select(DespesaRecorrente).order_by(
            DespesaRecorrente.ativa.desc(), DespesaRecorrente.dia, DespesaRecorrente.id
        )
    ).all()
    return [_recorrente_out(r) for r in recorrentes]


@router.post(
    "/recorrentes", response_model=schemas.RecorrenteOut, status_code=status.HTTP_201_CREATED
)
def criar_recorrente(
    dados: schemas.RecorrenteCriar,
    usuario: Usuario = Depends(exigir(P.despesas_editar)),
    db: Session = Depends(obter_db),
):
    dia = hoje()
    mes_atual = svc.primeiro_dia(dia)
    inicio = svc.mes_de(dados.inicio) if dados.inicio else mes_atual
    if inicio < svc.somar_meses(mes_atual, -svc.MESES_RETROATIVOS):
        raise HTTPException(
            422, f"O primeiro mês pode ser no máximo {svc.MESES_RETROATIVOS} meses atrás."
        )
    fim = svc.mes_de(dados.fim) if dados.fim else None
    if fim is not None and fim < inicio:
        raise HTTPException(422, "O último mês não pode ser antes do primeiro.")
    svc.obter_categoria(db, dados.categoria_id)
    recorrente = DespesaRecorrente(
        categoria_id=dados.categoria_id,
        descricao=dados.descricao,
        valor=dados.valor,
        dia=dados.dia,
        forma=dados.forma,
        observacao=dados.observacao,
        inicio=inicio,
        fim=fim,
        registrado_por_id=usuario.id,
    )
    db.add(recorrente)
    db.flush()
    # Já gera as competências que começaram (a deste mês aparece na lista na hora).
    svc.gerar_recorrentes(db, dia, recorrente_id=recorrente.id)
    db.refresh(recorrente)
    return _recorrente_out(recorrente)


def _obter_recorrente(db: Session, recorrente_id: int) -> DespesaRecorrente:
    recorrente = db.get(DespesaRecorrente, recorrente_id)
    if recorrente is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Despesa recorrente não encontrada.")
    return recorrente


@router.patch("/recorrentes/{recorrente_id}", response_model=schemas.RecorrenteOut)
def editar_recorrente(
    recorrente_id: int,
    dados: schemas.RecorrenteEditar,
    _: Usuario = Depends(exigir(P.despesas_editar)),
    db: Session = Depends(obter_db),
):
    """Vale para as próximas competências; as despesas já geradas são editadas na lista."""
    recorrente = _obter_recorrente(db, recorrente_id)
    enviados = dados.model_fields_set
    if "categoria_id" in enviados and dados.categoria_id is not None:
        svc.obter_categoria(db, dados.categoria_id)
        recorrente.categoria_id = dados.categoria_id
    for campo in ("descricao", "valor", "dia"):
        if campo in enviados and getattr(dados, campo) is not None:
            setattr(recorrente, campo, getattr(dados, campo))
    for campo in ("forma", "observacao"):
        if campo in enviados:
            setattr(recorrente, campo, getattr(dados, campo))
    if "fim" in enviados:
        fim = svc.mes_de(dados.fim) if dados.fim else None
        if fim is not None and fim < recorrente.inicio:
            raise HTTPException(422, "O último mês não pode ser antes do primeiro.")
        recorrente.fim = fim
    dia = hoje()
    if "ativa" in enviados and dados.ativa is not None and dados.ativa != recorrente.ativa:
        recorrente.ativa = dados.ativa
        if dados.ativa:
            # Retomada: volta a gerar a partir deste mês (não cobre o período pausado).
            anterior = svc.somar_meses(svc.primeiro_dia(dia), -1)
            if recorrente.gerada_ate is None or recorrente.gerada_ate < anterior:
                recorrente.gerada_ate = max(anterior, svc.somar_meses(recorrente.inicio, -1))
    db.flush()
    svc.gerar_recorrentes(db, dia, recorrente_id=recorrente.id)
    db.refresh(recorrente)
    return _recorrente_out(recorrente)


@router.delete("/recorrentes/{recorrente_id}", status_code=status.HTTP_204_NO_CONTENT)
def excluir_recorrente(
    recorrente_id: int,
    _: Usuario = Depends(exigir(P.despesas_editar)),
    db: Session = Depends(obter_db),
):
    """Para de gerar. As despesas já geradas continuam (sem o vínculo)."""
    recorrente = _obter_recorrente(db, recorrente_id)
    for despesa in db.scalars(select(Despesa).where(Despesa.recorrente_id == recorrente.id)):
        despesa.recorrente_id = None
    db.delete(recorrente)
    db.commit()


# ---------- despesas


@router.get("", response_model=schemas.DespesasOut)
def listar(
    mes: str | None = Query(None, description="AAAA-MM da competência (padrão: mês atual)"),
    categoria_id: int | None = None,
    _: Usuario = Depends(exigir(P.despesas_ver)),
    db: Session = Depends(obter_db),
):
    dia = hoje()
    competencia = svc.mes_de(mes) if mes else svc.primeiro_dia(dia)
    todas = svc.despesas_do_mes(db, competencia)
    itens = [d for d in todas if categoria_id is None or d.categoria_id == categoria_id]

    por_categoria: dict[int, schemas.TotalCategoria] = {}
    for d in todas:
        total = por_categoria.setdefault(
            d.categoria_id,
            schemas.TotalCategoria(categoria=_ref(d.categoria), quantidade=0, total=ZERO),
        )
        total.quantidade += 1
        total.total += d.valor

    desde = svc.somar_meses(competencia, -5)
    linhas = db.execute(
        select(Despesa.competencia, Despesa.categoria_id, func.sum(Despesa.valor))
        .where(Despesa.competencia >= desde, Despesa.competencia <= competencia)
        .group_by(Despesa.competencia, Despesa.categoria_id)
    ).all()
    por_mes = []
    for i in range(6):
        mes_i = svc.somar_meses(desde, i)
        categorias = {cat: Decimal(v) for m, cat, v in linhas if m == mes_i}
        por_mes.append(
            schemas.TotalMesDespesas(
                mes=svc.texto_mes(mes_i),
                total=sum(categorias.values(), ZERO),
                por_categoria=categorias,
            )
        )

    def soma(lista) -> Decimal:
        return sum((d.valor for d in lista), ZERO)

    return schemas.DespesasOut(
        mes=svc.texto_mes(competencia),
        hoje=dia,
        itens=[_despesa_out(d, dia) for d in itens],
        total=soma(itens),
        pago=soma(d for d in itens if d.paga),
        a_pagar=soma(d for d in itens if not d.paga),
        vencido=soma(d for d in itens if not d.paga and d.vencimento and d.vencimento < dia),
        por_categoria=sorted(por_categoria.values(), key=lambda t: (-t.total, t.categoria.nome)),
        por_mes=por_mes,
    )


@router.post("", response_model=schemas.DespesaOut, status_code=status.HTTP_201_CREATED)
def criar(
    dados: schemas.DespesaCriar,
    usuario: Usuario = Depends(exigir(P.despesas_editar)),
    db: Session = Depends(obter_db),
):
    _conferir_pagamento(dados.data_pagamento)
    _conferir_data(dados.vencimento, "Data de vencimento")
    svc.obter_categoria(db, dados.categoria_id)
    if dados.competencia:
        competencia = svc.mes_de(dados.competencia)
    else:
        competencia = svc.primeiro_dia(dados.data_pagamento or dados.vencimento or hoje())
    despesa = Despesa(
        categoria_id=dados.categoria_id,
        descricao=dados.descricao,
        valor=dados.valor,
        competencia=competencia,
        vencimento=dados.vencimento,
        data_pagamento=dados.data_pagamento,
        forma=dados.forma,
        observacao=dados.observacao,
        registrado_por_id=usuario.id,
    )
    db.add(despesa)
    db.commit()
    db.refresh(despesa)
    return _despesa_out(despesa, hoje())


def _obter(db: Session, despesa_id: int) -> Despesa:
    despesa = db.get(Despesa, despesa_id)
    if despesa is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Despesa não encontrada.")
    return despesa


@router.get("/{despesa_id}", response_model=schemas.DespesaOut)
def ver(
    despesa_id: int,
    _: Usuario = Depends(exigir(P.despesas_ver)),
    db: Session = Depends(obter_db),
):
    return _despesa_out(_obter(db, despesa_id), hoje())


@router.patch("/{despesa_id}", response_model=schemas.DespesaOut)
def editar(
    despesa_id: int,
    dados: schemas.DespesaEditar,
    _: Usuario = Depends(exigir(P.despesas_editar)),
    db: Session = Depends(obter_db),
):
    """Só os campos enviados mudam. `data_pagamento: null` volta a despesa para "a pagar"."""
    despesa = _obter(db, despesa_id)
    enviados = dados.model_fields_set
    if "categoria_id" in enviados and dados.categoria_id is not None:
        if dados.categoria_id != despesa.categoria_id:
            svc.obter_categoria(db, dados.categoria_id)
        despesa.categoria_id = dados.categoria_id
    for campo in ("descricao", "valor"):
        if campo in enviados and getattr(dados, campo) is not None:
            setattr(despesa, campo, getattr(dados, campo))
    if "competencia" in enviados and dados.competencia:
        despesa.competencia = svc.mes_de(dados.competencia)
    if "data_pagamento" in enviados:
        _conferir_pagamento(dados.data_pagamento)
        despesa.data_pagamento = dados.data_pagamento
    if "vencimento" in enviados:
        _conferir_data(dados.vencimento, "Data de vencimento")
    for campo in ("vencimento", "forma", "observacao"):
        if campo in enviados:
            setattr(despesa, campo, getattr(dados, campo))
    db.commit()
    db.refresh(despesa)
    return _despesa_out(despesa, hoje())


@router.delete("/{despesa_id}", status_code=status.HTTP_204_NO_CONTENT)
def excluir(
    despesa_id: int,
    _: Usuario = Depends(exigir(P.despesas_editar)),
    db: Session = Depends(obter_db),
):
    """Despesa gerada por recorrente não volta a ser gerada (a recorrente já passou do mês)."""
    despesa = _obter(db, despesa_id)
    arquivo = despesa.comprovante_arquivo
    db.delete(despesa)
    db.commit()
    svc.apagar_comprovante(arquivo)


# ---------- comprovante (privado: nunca pela rota pública /arquivos)


@router.post("/{despesa_id}/comprovante", response_model=schemas.DespesaOut)
def anexar_comprovante(
    despesa_id: int,
    arquivo: UploadFile = File(...),
    _: Usuario = Depends(exigir(P.despesas_editar)),
    db: Session = Depends(obter_db),
):
    despesa = _obter(db, despesa_id)
    caminho, tipo = svc.salvar_comprovante(despesa.id, svc.ler_comprovante(arquivo))
    anterior = despesa.comprovante_arquivo
    despesa.comprovante_arquivo = caminho
    despesa.comprovante_tipo = tipo
    despesa.comprovante_nome = svc.nome_original(arquivo.filename)
    try:
        db.commit()
    except Exception:
        svc.apagar_comprovante(caminho)
        raise
    svc.apagar_comprovante(anterior)
    db.refresh(despesa)
    return _despesa_out(despesa, hoje())


@router.get("/{despesa_id}/comprovante")
def baixar_comprovante(
    despesa_id: int,
    _: Usuario = Depends(exigir(P.despesas_ver)),
    db: Session = Depends(obter_db),
):
    despesa = _obter(db, despesa_id)
    if not despesa.comprovante_arquivo:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Esta despesa não tem comprovante.")
    caminho = svc.caminho_comprovante(despesa.comprovante_arquivo)
    tipo = despesa.comprovante_tipo or "application/octet-stream"
    extensao = svc.TIPOS_COMPROVANTE.get(tipo, "bin")
    return FileResponse(
        caminho,
        media_type=tipo,
        filename=f"comprovante-despesa-{despesa.id}.{extensao}",  # attachment
        headers={"Cache-Control": "private, no-store", "X-Content-Type-Options": "nosniff"},
    )


@router.delete("/{despesa_id}/comprovante", response_model=schemas.DespesaOut)
def remover_comprovante(
    despesa_id: int,
    _: Usuario = Depends(exigir(P.despesas_editar)),
    db: Session = Depends(obter_db),
):
    despesa = _obter(db, despesa_id)
    arquivo = despesa.comprovante_arquivo
    despesa.comprovante_arquivo = None
    despesa.comprovante_nome = None
    despesa.comprovante_tipo = None
    db.commit()
    svc.apagar_comprovante(arquivo)
    db.refresh(despesa)
    return _despesa_out(despesa, hoje())
