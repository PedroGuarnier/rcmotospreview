"""Configurações → Modelos de documentos: a biblioteca dos textos do advogado (contrato,
recibo, garantia, termo de responsabilidade, termo de devolução, notificação extrajudicial).
Regras em `app/modelos_documento.py`; importação do Word em `app/importar_docx.py`.

Quem gerencia: `documentos.modelos` (dono e gerente). A emissão de cada documento fica nas
rotas da venda (`/vendas/{id}/documentos/{tipo}`) e da linha (`/linha/vendas/{id}/notificacao`).
"""

from __future__ import annotations

from pathlib import PurePath

from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, UploadFile, status
from sqlalchemy import false, select
from sqlalchemy.orm import Session, selectinload

from app import documentos_venda as docs
from app import importar_docx, linha, schemas
from app import modelos_documento as biblioteca
from app.db import obter_db
from app.models import ModeloDocumento, OrigemModelo, StatusVenda, Usuario, Venda
from app.permissoes import P, acompanha_proprias, exigir, pode
from app.rotas.vendas import _obter as obter_venda
from app.tempo import hoje

router = APIRouter(prefix="/configuracoes/modelos", tags=["modelos de documentos"])

TipoModelo = schemas.TipoModeloDocumento


def _analise(tipo: str, texto: str) -> schemas.AnaliseModeloOut:
    a = biblioteca.analisar(tipo, texto)
    return schemas.AnaliseModeloOut(
        desconhecidas=a.desconhecidas,
        ausentes=a.ausentes,
        lacunas=[
            schemas.LacunaOut(
                linha=x.linha,
                coluna=x.coluna,
                trecho=x.trecho,
                campo=x.campo,
                antes=x.antes,
                depois=x.depois,
            )
            for x in a.lacunas
        ],
        negrito_sem_fechar=a.negrito_sem_fechar,
        usadas=a.usadas,
    )


def serializar(
    modelo: ModeloDocumento, usados: set[int], nomes: dict[int, str]
) -> schemas.ModeloOut:
    """`usados`: modelos com que algum documento já saiu; `nomes`: id → nome (para "cópia
    de …")."""
    return schemas.ModeloOut(
        id=modelo.id,
        tipo=modelo.tipo,
        nome=modelo.nome,
        texto=modelo.texto,
        padrao=modelo.padrao,
        arquivado=modelo.arquivado,
        provisorio=biblioteca.e_provisorio(modelo.texto),
        origem=modelo.origem,
        arquivo_nome=modelo.arquivo_nome,
        baseado_em_id=modelo.baseado_em_id,
        baseado_em_nome=nomes.get(modelo.baseado_em_id) if modelo.baseado_em_id else None,
        foi_padrao_em=modelo.foi_padrao_em,
        texto_alterado_em=modelo.texto_alterado_em,
        pode_excluir=biblioteca.pode_excluir(modelo, modelo.id in usados),
        criado_por=schemas.PessoaRef.model_validate(modelo.criado_por)
        if modelo.criado_por
        else None,
        criado_em=modelo.criado_em,
        atualizado_em=modelo.atualizado_em,
        analise=_analise(modelo.tipo, modelo.texto),
    )


def _um(db: Session, modelo: ModeloDocumento) -> schemas.ModeloOut:
    base = db.get(ModeloDocumento, modelo.baseado_em_id) if modelo.baseado_em_id else None
    return serializar(
        modelo,
        biblioteca.usados_em_documentos(db, [modelo.id]),
        {base.id: base.nome} if base else {},
    )


def _tipo_out(db: Session, tipo: str) -> schemas.TipoModelosOut:
    modelos = biblioteca.do_tipo(db, tipo)
    padrao = next((m for m in modelos if m.padrao), None)
    usados_tipo = biblioteca.usados_em_documentos(db, [m.id for m in modelos])
    nomes_tipo = {m.id: m.nome for m in modelos}
    return schemas.TipoModelosOut(
        tipo=tipo,
        titulo=biblioteca.TITULOS[tipo],
        descricao=biblioteca.DESCRICOES[tipo],
        variaveis=biblioteca.variaveis(tipo),
        importantes=list(biblioteca.IMPORTANTES[tipo]),
        provisorio_texto=biblioteca.provisorio(tipo),
        padrao_id=padrao.id if padrao else None,
        modelos=[serializar(m, usados_tipo, nomes_tipo) for m in modelos],
    )


def _recarregar(db: Session, modelo: ModeloDocumento) -> schemas.ModeloOut:
    db.commit()
    db.refresh(modelo)
    return _um(db, modelo)


@router.get("", response_model=schemas.BibliotecaModelosOut)
def biblioteca_de_modelos(
    _: Usuario = Depends(exigir(P.documentos_modelos)),
    db: Session = Depends(obter_db),
):
    """Todos os tipos, cada um com o provisório do sistema e os modelos da loja."""
    return schemas.BibliotecaModelosOut(tipos=[_tipo_out(db, t) for t in biblioteca.TIPOS])


@router.get("/tipos/{tipo}", response_model=schemas.TipoModelosOut)
def modelos_do_tipo(
    tipo: TipoModelo,
    _: Usuario = Depends(exigir(P.documentos_modelos)),
    db: Session = Depends(obter_db),
):
    return _tipo_out(db, tipo)


@router.post("/tipos/{tipo}/provisorio", response_model=schemas.TipoModelosOut)
def voltar_ao_provisorio(
    tipo: TipoModelo,
    _: Usuario = Depends(exigir(P.documentos_modelos)),
    db: Session = Depends(obter_db),
):
    """Nenhum padrão: os documentos deste tipo voltam a sair com o provisório do sistema.
    Os modelos da loja continuam na biblioteca."""
    biblioteca.voltar_ao_provisorio(db, tipo)
    db.commit()
    return _tipo_out(db, tipo)


@router.post("/importar", response_model=schemas.ImportacaoModeloOut)
def importar(
    tipo: TipoModelo = Form(...),
    arquivo: UploadFile = File(...),
    _: Usuario = Depends(exigir(P.documentos_modelos)),
):
    """Lê o .docx (Word) ou .txt e devolve o texto no formato dos modelos, SEM salvar: a tela
    abre o editor com o texto, a pessoa encaixa os campos e salva com POST /configuracoes/modelos
    (origem e arquivo_nome vêm desta resposta)."""
    dados = arquivo.file.read(importar_docx.TAMANHO_MAXIMO + 1)
    nome_arquivo = PurePath(arquivo.filename or "modelo").name[:200]
    try:
        lido = importar_docx.importar(dados, nome_arquivo)
    except importar_docx.ErroImportacao as exc:
        grande = isinstance(exc, importar_docx.GrandeDemais)
        codigo = status.HTTP_413_CONTENT_TOO_LARGE if grande else 422
        raise HTTPException(codigo, str(exc)) from exc
    texto, trocadas = biblioteca.converter_chaves_desconhecidas(tipo, lido.texto)
    avisos = list(lido.avisos)
    if trocadas:
        avisos.append(
            "Campos entre chaves que o sistema não conhece viraram lacunas entre colchetes: "
            + ", ".join(f"[{v}]" for v in trocadas)
            + ". Troque pelos campos da lista."
        )
    if biblioteca.e_provisorio(texto):
        avisos.append("O texto tem a faixa “MODELO PROVISÓRIO”: apague a linha se já foi revisado.")
    nome_base = PurePath(nome_arquivo).stem.strip() or biblioteca.TITULOS[tipo]
    return schemas.ImportacaoModeloOut(
        tipo=tipo,
        texto=texto,
        origem=OrigemModelo(lido.origem),
        arquivo_nome=nome_arquivo,
        nome_sugerido=f"{nome_base} — {hoje():%d/%m/%Y}"[:120],
        avisos=avisos,
        analise=_analise(tipo, texto),
    )


@router.post("/previa", response_model=schemas.PreviaModeloOut)
def previa(
    dados: schemas.PreviaModeloEntrada,
    usuario: Usuario = Depends(exigir(P.documentos_modelos)),
    db: Session = Depends(obter_db),
):
    """O texto do editor preenchido com uma venda de verdade (ou com o exemplo ilustrativo,
    sem `venda_id`). Não grava nada; campo desconhecido fica como está, apontado na análise."""
    tipo = dados.tipo
    ilustrativo = dados.venda_id is None
    dia = hoje()
    if ilustrativo:
        valores = (
            linha.valores_exemplo_notificacao(dia)
            if tipo == "notificacao"
            else docs.valores_exemplo(tipo, dia)
        )
    else:
        venda = obter_venda(db, dados.venda_id, usuario)
        if tipo in docs.SO_DA_CANCELADA and venda.status != StatusVenda.cancelada:
            raise HTTPException(
                status.HTTP_409_CONFLICT,
                "O termo de devolução é da venda cancelada: escolha uma venda cancelada.",
            )
        if tipo == "notificacao":
            if not pode(usuario, P.linha_pos_venda):
                raise HTTPException(
                    status.HTTP_403_FORBIDDEN, "Seu perfil não tem acesso a esta função."
                )
            valores = linha.valores_notificacao(venda, dia)
        else:
            valores = docs.valores(db, venda, dia)
    return schemas.PreviaModeloOut(
        tipo=tipo,
        titulo=biblioteca.TITULOS[tipo],
        modelo=dados.texto,
        provisorio=biblioteca.e_provisorio(dados.texto),
        ilustrativo=ilustrativo,
        venda_id=dados.venda_id,
        valores=valores,
        variaveis=biblioteca.variaveis(tipo),
        analise=_analise(tipo, dados.texto),
    )


@router.get("/vendas-para-previa", response_model=list[schemas.VendaParaPreviaOut])
def vendas_para_previa(
    tipo: TipoModelo = Query(...),
    usuario: Usuario = Depends(exigir(P.documentos_modelos)),
    db: Session = Depends(obter_db),
):
    """As vendas recentes para a prévia: canceladas no termo de devolução; ativas nos outros."""
    consulta = (
        select(Venda)
        .options(selectinload(Venda.cliente), selectinload(Venda.veiculo))
        .where(
            Venda.status
            == (StatusVenda.cancelada if tipo in docs.SO_DA_CANCELADA else StatusVenda.ativa),
            Venda.importada.is_(False),  # importada do Asaas não tem documentos
        )
        .order_by(Venda.data_venda.desc(), Venda.id.desc())
        .limit(20)
    )
    if not pode(usuario, P.vendas_ver_todas):
        consulta = consulta.where(
            Venda.vendedor_id == usuario.id if acompanha_proprias(usuario) else false()
        )
    return [
        schemas.VendaParaPreviaOut(
            id=v.id,
            data_venda=v.data_venda,
            comprador=v.cliente.nome,
            veiculo=v.veiculo.descricao,
            cancelada=v.status == StatusVenda.cancelada,
        )
        for v in db.scalars(consulta)
    ]


@router.post("", response_model=schemas.ModeloOut, status_code=status.HTTP_201_CREATED)
def criar(
    dados: schemas.ModeloCriar,
    usuario: Usuario = Depends(exigir(P.documentos_modelos)),
    db: Session = Depends(obter_db),
):
    """Novo modelo (escrito, colado ou vindo da importação). Com `padrao`, já passa a valer."""
    modelo = biblioteca.criar(
        db,
        usuario,
        tipo=dados.tipo,
        nome=dados.nome,
        texto=dados.texto,
        origem=dados.origem,
        arquivo_nome=dados.arquivo_nome,
        tornar_padrao=dados.padrao,
    )
    return _recarregar(db, modelo)


@router.get("/{modelo_id}", response_model=schemas.ModeloOut)
def ver(
    modelo_id: int,
    _: Usuario = Depends(exigir(P.documentos_modelos)),
    db: Session = Depends(obter_db),
):
    return _um(db, biblioteca.obter(db, modelo_id))


@router.put("/{modelo_id}", response_model=schemas.ModeloOut)
def editar(
    modelo_id: int,
    dados: schemas.ModeloEditar,
    _: Usuario = Depends(exigir(P.documentos_modelos)),
    db: Session = Depends(obter_db),
):
    """Edita nome e/ou texto. Se for o padrão, os documentos emitidos daqui em diante já saem
    com o texto novo (para guardar a versão anterior, duplique antes)."""
    modelo = biblioteca.obter(db, modelo_id, travar=True)
    biblioteca.editar(db, modelo, nome=dados.nome, texto=dados.texto)
    return _recarregar(db, modelo)


@router.post(
    "/{modelo_id}/duplicar", response_model=schemas.ModeloOut, status_code=status.HTTP_201_CREATED
)
def duplicar(
    modelo_id: int,
    dados: schemas.ModeloDuplicar | None = None,
    usuario: Usuario = Depends(exigir(P.documentos_modelos)),
    db: Session = Depends(obter_db),
):
    """Nova versão a partir de uma existente: cópia fora do padrão, para editar à vontade."""
    origem = biblioteca.obter(db, modelo_id)
    copia = biblioteca.duplicar(db, usuario, origem, dados.nome if dados else None)
    return _recarregar(db, copia)


@router.post("/{modelo_id}/padrao", response_model=schemas.ModeloOut)
def definir_padrao(
    modelo_id: int,
    _: Usuario = Depends(exigir(P.documentos_modelos)),
    db: Session = Depends(obter_db),
):
    """Passa a ser o modelo que sai nos documentos deste tipo (o anterior continua na
    biblioteca, para voltar quando quiser)."""
    modelo = biblioteca.obter(db, modelo_id, travar=True)
    biblioteca.definir_padrao(db, modelo)
    return _recarregar(db, modelo)


@router.post("/{modelo_id}/arquivar", response_model=schemas.ModeloOut)
def arquivar(
    modelo_id: int,
    _: Usuario = Depends(exigir(P.documentos_modelos)),
    db: Session = Depends(obter_db),
):
    modelo = biblioteca.obter(db, modelo_id, travar=True)
    biblioteca.arquivar(db, modelo)
    return _recarregar(db, modelo)


@router.post("/{modelo_id}/restaurar", response_model=schemas.ModeloOut)
def restaurar(
    modelo_id: int,
    _: Usuario = Depends(exigir(P.documentos_modelos)),
    db: Session = Depends(obter_db),
):
    modelo = biblioteca.obter(db, modelo_id, travar=True)
    biblioteca.restaurar(db, modelo)
    return _recarregar(db, modelo)


@router.delete("/{modelo_id}", status_code=status.HTTP_204_NO_CONTENT)
def excluir(
    modelo_id: int,
    _: Usuario = Depends(exigir(P.documentos_modelos)),
    db: Session = Depends(obter_db),
):
    """Só o que nunca foi padrão (rascunho, importação errada). O resto se arquiva."""
    biblioteca.excluir(db, biblioteca.obter(db, modelo_id, travar=True))
    db.commit()
