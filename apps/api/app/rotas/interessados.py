"""Interessados (CRM simples): cadastro, atendimento, retornos e avisos de "chegou o que procurava".

Quem vê o quê (`app/permissoes.py`):
- interessados.ver: os próprios e os sem responsável (vendedor); pode assumir um sem responsável.
- interessados.gerir (dono e gerente): todos, atribuir a qualquer vendedor e excluir.
Interessado de outro vendedor responde 404 para quem não o vê (nem a existência vaza).
"""

from datetime import UTC, datetime

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import Select, Text, cast, func, or_, select
from sqlalchemy.orm import Session, selectinload

from app import audit, fotos, interessados, schemas
from app.db import obter_db
from app.models import (
    INTERESSADO_ATIVO,
    AvisoInteressado,
    Cliente,
    Interessado,
    InteresseVeiculo,
    Situacao,
    SituacaoInteressado,
    Usuario,
    Veiculo,
)
from app.permissoes import MATRIZ, P, exigir
from app.tempo import hoje

router = APIRouter(tags=["interessados"])

ROTULO_SITUACAO = {
    SituacaoInteressado.novo: "novo",
    SituacaoInteressado.em_contato: "em contato",
    SituacaoInteressado.negociando: "negociando",
    SituacaoInteressado.comprou: "comprou",
    SituacaoInteressado.desistiu: "desistiu",
}

_CARGA = (
    selectinload(Interessado.responsavel),
    selectinload(Interessado.cliente),
    selectinload(Interessado.anotacoes),
    selectinload(Interessado.veiculos)
    .selectinload(InteresseVeiculo.veiculo)
    .selectinload(Veiculo.fotos),
    selectinload(Interessado.avisos)
    .selectinload(AvisoInteressado.veiculo)
    .selectinload(Veiculo.fotos),
)


def _ref(usuario: Usuario | None) -> schemas.PessoaRef | None:
    return schemas.PessoaRef(id=usuario.id, nome=usuario.nome) if usuario is not None else None


def _veiculo(v: Veiculo) -> schemas.VeiculoInteresse:
    return schemas.VeiculoInteresse(
        id=v.id,
        descricao=v.descricao,
        tipo=v.tipo,
        situacao=v.situacao,
        preco_venda=v.preco_venda,
        foto_capa=fotos.url(v.fotos[0].miniatura) if v.fotos else None,
    )


def _aviso(a: AvisoInteressado, i: Interessado) -> schemas.AvisoInteressadoOut:
    return schemas.AvisoInteressadoOut(
        id=a.id,
        interessado_id=i.id,
        interessado_nome=i.nome,
        telefone=i.telefone,
        responsavel=_ref(i.responsavel),
        veiculo=_veiculo(a.veiculo),
        mensagem=a.mensagem,
        link_whatsapp=interessados.link_whatsapp(i.telefone, a.mensagem),
        status=a.status,
        criado_em=a.criado_em,
        resolvido_em=a.resolvido_em,
    )


def _resumo(i: Interessado, pendentes: int | None = None) -> dict:
    dia = hoje()
    atraso = None
    if i.proximo_contato is not None and i.ativo and i.proximo_contato <= dia:
        atraso = (dia - i.proximo_contato).days
    if pendentes is None:
        pendentes = sum(1 for a in i.avisos if a.status == "pendente")
    return {
        "id": i.id,
        "nome": i.nome,
        "telefone": i.telefone,
        "tipo": i.tipo,
        "marcas": list(i.marcas or []),
        "modelos": list(i.modelos or []),
        "ano_min": i.ano_min,
        "ano_max": i.ano_max,
        "preco_min": i.preco_min,
        "preco_max": i.preco_max,
        "observacao": i.observacao,
        "resumo": interessados.resumo_interesse(i),
        "origem": i.origem,
        "situacao": i.situacao,
        "responsavel": _ref(i.responsavel),
        "proximo_contato": i.proximo_contato,
        "dias_atraso": atraso,
        "ultimo_contato_em": i.ultimo_contato_em,
        "criado_em": i.criado_em,
        "avisos_pendentes": pendentes if i.ativo else 0,
        "link_whatsapp": interessados.link_whatsapp(i.telefone),
    }


def _a_venda_que_combinam(db: Session, i: Interessado) -> list[Veiculo]:
    if not i.ativo:
        return []
    consulta = (
        select(Veiculo)
        .where(Veiculo.situacao == Situacao.a_venda)
        .options(selectinload(Veiculo.fotos))
        .order_by(Veiculo.situacao_desde.desc())
    )
    if i.tipo is not None:
        consulta = consulta.where(Veiculo.tipo == i.tipo)
    marcados = {iv.veiculo_id for iv in i.veiculos}
    return [v for v in db.scalars(consulta) if interessados.combina(i, v, marcados)][:12]


def _detalhe(db: Session, i: Interessado) -> schemas.InteressadoDetalhe:
    return schemas.InteressadoDetalhe(
        **_resumo(i),
        cliente=schemas.PessoaRef(id=i.cliente.id, nome=i.cliente.nome) if i.cliente else None,
        consentimento_em=i.consentimento_em,
        consentimento_texto=i.consentimento_texto,
        anotacoes=[schemas.AnotacaoOut.model_validate(a) for a in i.anotacoes],
        veiculos=[_veiculo(iv.veiculo) for iv in i.veiculos],
        avisos=[_aviso(a, i) for a in i.avisos],
        combinam_agora=[_veiculo(v) for v in _a_venda_que_combinam(db, i)],
        sem_criterio=not interessados.tem_criterio(i) and not i.veiculos,
    )


def _obter(db: Session, interessado_id: int, usuario: Usuario) -> Interessado:
    i = db.scalar(select(Interessado).where(Interessado.id == interessado_id).options(*_CARGA))
    if i is None or not interessados.pode_ver(usuario, i):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Interessado não encontrado.")
    return i


def _recarregar(db: Session, interessado_id: int, usuario: Usuario) -> schemas.InteressadoDetalhe:
    db.expire_all()
    return _detalhe(db, _obter(db, interessado_id, usuario))


def pode_atender(usuario: Usuario) -> bool:
    """Pode ser responsável por interessado: usuário ativo com acesso aos interessados."""
    return usuario.ativo and P.interessados_ver in MATRIZ[usuario.perfil]


def _conferir_responsavel(
    db: Session, usuario: Usuario, responsavel_id: int | None, atual: int | None = None
) -> None:
    """Vendedor: ele mesmo ou ninguém (e só larga o que é dele). Gerir: qualquer um que atenda."""
    if not interessados.ve_todos(usuario):
        if responsavel_id not in (None, usuario.id):
            raise HTTPException(
                status.HTTP_403_FORBIDDEN, "Você só pode assumir interessados para você mesmo."
            )
        if atual not in (None, usuario.id):
            raise HTTPException(status.HTTP_403_FORBIDDEN, "Este interessado é de outro vendedor.")
    if responsavel_id is not None:
        responsavel = db.get(Usuario, responsavel_id)
        if responsavel is None or not pode_atender(responsavel):
            raise HTTPException(422, "Responsável inválido: escolha alguém da equipe de vendas.")


def _veiculo_existente(db: Session, veiculo_id: int) -> Veiculo:
    veiculo = db.get(Veiculo, veiculo_id)
    if veiculo is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Veículo não encontrado.")
    return veiculo


# ---------- listagem e retornos


def _consulta_lista(
    usuario: Usuario,
    situacao: str,
    responsavel: str | None,
    busca: str | None,
    retorno: bool,
) -> Select:
    consulta = select(Interessado).where(interessados.filtro_visiveis(usuario))
    if situacao == "ativos":
        consulta = consulta.where(Interessado.situacao.in_(INTERESSADO_ATIVO))
    elif situacao != "todos":
        try:
            consulta = consulta.where(Interessado.situacao == SituacaoInteressado(situacao))
        except ValueError as exc:
            raise HTTPException(422, "Situação inválida.") from exc
    if responsavel == "meus":
        consulta = consulta.where(Interessado.responsavel_id == usuario.id)
    elif responsavel == "sem":
        consulta = consulta.where(Interessado.responsavel_id.is_(None))
    elif responsavel and responsavel.isdigit():
        consulta = consulta.where(Interessado.responsavel_id == int(responsavel))
    if retorno:
        consulta = consulta.where(
            Interessado.situacao.in_(INTERESSADO_ATIVO), Interessado.proximo_contato <= hoje()
        )
    if busca and busca.strip():
        for termo in busca.split()[:5]:
            padrao = f"%{termo}%"
            filtros = [
                Interessado.nome.ilike(padrao),
                Interessado.observacao.ilike(padrao),
                cast(Interessado.marcas, Text).ilike(padrao),
                cast(Interessado.modelos, Text).ilike(padrao),
            ]
            digitos = "".join(c for c in termo if c.isdigit())
            if len(digitos) >= 3:
                filtros.append(Interessado.telefone.like(f"%{digitos}%"))
            consulta = consulta.where(or_(*filtros))
    return consulta


def _pendentes(db: Session, ids: list[int]) -> dict[int, int]:
    if not ids:
        return {}
    return dict(
        db.execute(
            select(AvisoInteressado.interessado_id, func.count(AvisoInteressado.id))
            .where(AvisoInteressado.interessado_id.in_(ids), AvisoInteressado.status == "pendente")
            .group_by(AvisoInteressado.interessado_id)
        ).all()
    )


@router.get("/interessados", response_model=schemas.InteressadosLista)
def listar(
    situacao: str = "ativos",  # ativos | todos | novo | em_contato | negociando | comprou | ...
    responsavel: str | None = None,  # meus | sem | <id>
    busca: str | None = Query(None, max_length=100),
    retorno: bool = False,  # só retorno marcado para hoje ou antes
    limite: int = Query(200, ge=1, le=500),
    usuario: Usuario = Depends(exigir(P.interessados_ver)),
    db: Session = Depends(obter_db),
):
    busca = schemas.sem_controle(busca)  # NUL na busca derrubaria a consulta (500)
    consulta = _consulta_lista(usuario, situacao, responsavel, busca, retorno)
    total = db.scalar(select(func.count()).select_from(consulta.subquery()))
    # Retorno mais antigo primeiro (atrasados no topo); sem retorno marcado, os mais novos.
    lista = db.scalars(
        consulta.options(selectinload(Interessado.responsavel))
        .order_by(
            Interessado.proximo_contato.asc().nulls_last(),
            Interessado.criado_em.desc(),
            Interessado.id.desc(),
        )
        .limit(limite)
    ).all()
    pendentes = _pendentes(db, [i.id for i in lista])
    return schemas.InteressadosLista(
        interessados=[
            schemas.InteressadoResumo(**_resumo(i, pendentes.get(i.id, 0))) for i in lista
        ],
        total=total or 0,
    )


@router.get("/interessados/retornos", response_model=schemas.RetornosOut)
def retornos(
    usuario: Usuario = Depends(exigir(P.interessados_ver)),
    db: Session = Depends(obter_db),
):
    """Para o painel e a tela inicial do vendedor: retornos de hoje e atrasados, e os avisos
    de "chegou o que procurava" que ainda não foram mandados."""
    dia = hoje()
    lista = db.scalars(
        select(Interessado)
        .where(
            interessados.filtro_visiveis(usuario),
            Interessado.situacao.in_(INTERESSADO_ATIVO),
            Interessado.proximo_contato <= dia,
        )
        .options(selectinload(Interessado.responsavel))
        .order_by(Interessado.proximo_contato, Interessado.id)
        .limit(50)
    ).all()
    pendentes = _pendentes(db, [i.id for i in lista])
    avisos = db.execute(
        select(AvisoInteressado, Interessado)
        .join(Interessado, AvisoInteressado.interessado_id == Interessado.id)
        .where(
            interessados.filtro_visiveis(usuario),
            Interessado.situacao.in_(INTERESSADO_ATIVO),
            AvisoInteressado.status == "pendente",
        )
        .options(
            selectinload(AvisoInteressado.veiculo).selectinload(Veiculo.fotos),
            selectinload(Interessado.responsavel),
        )
        .order_by(AvisoInteressado.id.desc())
        .limit(50)
    ).all()
    return schemas.RetornosOut(
        hoje=dia,
        retornos=[schemas.InteressadoResumo(**_resumo(i, pendentes.get(i.id, 0))) for i in lista],
        avisos=[_aviso(a, i) for a, i in avisos],
    )


@router.get("/interessados/responsaveis", response_model=list[schemas.PessoaRef])
def responsaveis(
    usuario: Usuario = Depends(exigir(P.interessados_ver)),
    db: Session = Depends(obter_db),
):
    """Quem pode atender interessados (para escolher o responsável)."""
    if not interessados.ve_todos(usuario):
        return [schemas.PessoaRef(id=usuario.id, nome=usuario.nome)]
    equipe = db.scalars(select(Usuario).where(Usuario.ativo).order_by(Usuario.nome)).all()
    return [schemas.PessoaRef(id=u.id, nome=u.nome) for u in equipe if pode_atender(u)]


# ---------- cadastro e atendimento


@router.post(
    "/interessados",
    response_model=schemas.InteressadoDetalhe,
    status_code=status.HTTP_201_CREATED,
)
def criar(
    dados: schemas.InteressadoCriar,
    usuario: Usuario = Depends(exigir(P.interessados_ver)),
    db: Session = Depends(obter_db),
):
    responsavel_id = (
        dados.responsavel_id if "responsavel_id" in dados.model_fields_set else usuario.id
    )
    _conferir_responsavel(db, usuario, responsavel_id)
    if dados.situacao == SituacaoInteressado.comprou:
        raise HTTPException(422, "Interessado novo não pode começar como “comprou”.")
    campos = dados.model_dump(exclude={"responsavel_id", "veiculo_ids", "anotacao"})
    interessado = Interessado(**campos, responsavel_id=responsavel_id, criado_por_id=usuario.id)
    db.add(interessado)
    for veiculo_id in dict.fromkeys(dados.veiculo_ids):
        _veiculo_existente(db, veiculo_id)
        interessado.veiculos.append(InteresseVeiculo(veiculo_id=veiculo_id))
    if dados.anotacao:
        interessados.anotar(db, interessado, dados.anotacao, usuario)
        interessado.ultimo_contato_em = datetime.now(UTC)
    db.commit()
    return _recarregar(db, interessado.id, usuario)


@router.get("/interessados/{interessado_id}", response_model=schemas.InteressadoDetalhe)
def detalhar(
    interessado_id: int,
    usuario: Usuario = Depends(exigir(P.interessados_ver)),
    db: Session = Depends(obter_db),
):
    interessado = _obter(db, interessado_id, usuario)
    detalhe = _detalhe(db, interessado)
    audit.registrar_consulta(
        db,
        usuario,
        "abriu",
        f"Abriu a ficha do interessado {interessado.nome}",
        entidade_id=interessado.id,
    )
    return detalhe


@router.patch("/interessados/{interessado_id}", response_model=schemas.InteressadoDetalhe)
def editar(
    interessado_id: int,
    dados: schemas.InteressadoEditar,
    usuario: Usuario = Depends(exigir(P.interessados_ver)),
    db: Session = Depends(obter_db),
):
    db.info["usuario"] = usuario
    i = _obter(db, interessado_id, usuario)
    campos = dados.model_dump(exclude_unset=True)
    for obrigatorio in ("nome", "telefone", "origem", "situacao"):
        if obrigatorio in campos and campos[obrigatorio] is None:
            raise HTTPException(422, f"O campo {obrigatorio} é obrigatório.")
    for lista in ("marcas", "modelos"):
        if lista in campos and campos[lista] is None:
            campos[lista] = []
    if "responsavel_id" in campos and campos["responsavel_id"] != i.responsavel_id:
        _conferir_responsavel(db, usuario, campos["responsavel_id"], i.responsavel_id)
    if "cliente_id" in campos and campos["cliente_id"] is not None:
        if db.get(Cliente, campos["cliente_id"]) is None:
            raise HTTPException(status.HTTP_404_NOT_FOUND, "Cliente não encontrado.")
    ano_min = campos.get("ano_min", i.ano_min)
    ano_max = campos.get("ano_max", i.ano_max)
    if ano_min and ano_max and ano_min > ano_max:
        raise HTTPException(422, "O ano inicial não pode ser maior que o ano final.")
    preco_min = campos.get("preco_min", i.preco_min)
    preco_max = campos.get("preco_max", i.preco_max)
    if preco_min is not None and preco_max is not None and preco_min > preco_max:
        raise HTTPException(422, "O preço mínimo não pode ser maior que o máximo.")
    nova = campos.get("situacao")
    if nova is not None and nova != i.situacao:
        interessados.anotar(
            db,
            i,
            f"Situação: {ROTULO_SITUACAO[i.situacao]} → {ROTULO_SITUACAO[nova]}.",
            usuario,
        )
        if nova not in INTERESSADO_ATIVO:
            campos.setdefault("proximo_contato", None)  # encerrado: sem retorno marcado
    for campo, valor in campos.items():
        setattr(i, campo, valor)
    db.commit()
    return _recarregar(db, i.id, usuario)


@router.delete("/interessados/{interessado_id}", status_code=status.HTTP_204_NO_CONTENT)
def excluir(
    interessado_id: int,
    usuario: Usuario = Depends(exigir(P.interessados_gerir)),
    db: Session = Depends(obter_db),
):
    """Exclusão a pedido (LGPD) ou cadastro errado. O histórico registra quem excluiu."""
    i = _obter(db, interessado_id, usuario)
    db.delete(i)
    db.commit()


@router.post(
    "/interessados/{interessado_id}/anotacoes",
    response_model=schemas.InteressadoDetalhe,
    status_code=status.HTTP_201_CREATED,
)
def anotar(
    interessado_id: int,
    dados: schemas.AnotacaoCriar,
    usuario: Usuario = Depends(exigir(P.interessados_ver)),
    db: Session = Depends(obter_db),
):
    i = _obter(db, interessado_id, usuario)
    interessados.anotar(db, i, dados.texto, usuario)
    i.ultimo_contato_em = datetime.now(UTC)
    if dados.situacao is not None and dados.situacao != i.situacao:
        interessados.anotar(
            db,
            i,
            f"Situação: {ROTULO_SITUACAO[i.situacao]} → {ROTULO_SITUACAO[dados.situacao]}.",
            usuario,
        )
        i.situacao = dados.situacao
    elif i.situacao == SituacaoInteressado.novo:
        i.situacao = SituacaoInteressado.em_contato  # primeiro contato registrado
    if "proximo_contato" in dados.model_fields_set:
        i.proximo_contato = dados.proximo_contato
    if not i.ativo:
        i.proximo_contato = None
    db.commit()
    return _recarregar(db, i.id, usuario)


@router.post(
    "/interessados/{interessado_id}/veiculos",
    response_model=schemas.InteressadoDetalhe,
    status_code=status.HTTP_201_CREATED,
)
def marcar_veiculo(
    interessado_id: int,
    dados: schemas.InteresseVeiculoCriar,
    usuario: Usuario = Depends(exigir(P.interessados_ver)),
    db: Session = Depends(obter_db),
):
    i = _obter(db, interessado_id, usuario)
    _veiculo_existente(db, dados.veiculo_id)
    if any(iv.veiculo_id == dados.veiculo_id for iv in i.veiculos):
        raise HTTPException(status.HTTP_409_CONFLICT, "Este veículo já está na lista.")
    if len(i.veiculos) >= 20:
        raise HTTPException(status.HTTP_409_CONFLICT, "Limite de 20 veículos por interessado.")
    i.veiculos.append(InteresseVeiculo(veiculo_id=dados.veiculo_id))
    db.commit()
    return _recarregar(db, i.id, usuario)


@router.delete(
    "/interessados/{interessado_id}/veiculos/{veiculo_id}",
    response_model=schemas.InteressadoDetalhe,
)
def desmarcar_veiculo(
    interessado_id: int,
    veiculo_id: int,
    usuario: Usuario = Depends(exigir(P.interessados_ver)),
    db: Session = Depends(obter_db),
):
    i = _obter(db, interessado_id, usuario)
    marcado = next((iv for iv in i.veiculos if iv.veiculo_id == veiculo_id), None)
    if marcado is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Este veículo não está na lista.")
    i.veiculos.remove(marcado)
    db.commit()
    return _recarregar(db, i.id, usuario)


@router.post("/interessados/avisos/{aviso_id}", response_model=schemas.AvisoInteressadoOut)
def resolver_aviso(
    aviso_id: int,
    dados: schemas.AvisoResolver,
    usuario: Usuario = Depends(exigir(P.interessados_ver)),
    db: Session = Depends(obter_db),
):
    """O vendedor mandou a mensagem pelo WhatsApp dele (enviado) ou o aviso não servia
    (descartado). Enviado conta como contato e vai para o histórico do atendimento."""
    aviso = db.get(AvisoInteressado, aviso_id)
    if aviso is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Aviso não encontrado.")
    i = _obter(db, aviso.interessado_id, usuario)
    if aviso.status != "pendente":
        raise HTTPException(status.HTTP_409_CONFLICT, "Este aviso já foi resolvido.")
    aviso.status = dados.status
    aviso.resolvido_em = datetime.now(UTC)
    aviso.resolvido_por_id = usuario.id
    if dados.status == "enviado":
        interessados.anotar(
            db, i, f"Avisado pelo WhatsApp: chegou {aviso.veiculo.descricao}.", usuario
        )
        i.ultimo_contato_em = datetime.now(UTC)
        if i.situacao == SituacaoInteressado.novo:
            i.situacao = SituacaoInteressado.em_contato
    db.commit()
    db.refresh(aviso)
    return _aviso(aviso, i)


# ---------- no veículo: quem tem interesse


@router.get(
    "/veiculos/{veiculo_id}/interessados", response_model=list[schemas.InteressadoDoVeiculo]
)
def do_veiculo(
    veiculo_id: int,
    usuario: Usuario = Depends(exigir(P.interessados_ver)),
    db: Session = Depends(obter_db),
):
    """Interessados ativos (que o perfil vê) que marcaram o veículo ou cujo interesse combina."""
    veiculo = db.scalar(
        select(Veiculo).where(Veiculo.id == veiculo_id).options(selectinload(Veiculo.fotos))
    )
    if veiculo is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Veículo não encontrado.")
    ativos = db.scalars(
        select(Interessado)
        .where(interessados.filtro_visiveis(usuario), Interessado.situacao.in_(INTERESSADO_ATIVO))
        .options(selectinload(Interessado.responsavel), selectinload(Interessado.veiculos))
        .order_by(Interessado.id)
    ).all()
    avisos = {
        a.interessado_id: a
        for a in db.scalars(
            select(AvisoInteressado).where(AvisoInteressado.veiculo_id == veiculo_id)
        )
    }
    # "combina" vale também antes de o veículo ir à venda: a equipe já vê quem vai querer.
    saida = []
    for i in ativos:
        marcou = any(iv.veiculo_id == veiculo_id for iv in i.veiculos)
        if not marcou and not interessados.combina(i, veiculo, set(), exigir_a_venda=False):
            continue
        aviso = avisos.get(i.id)
        saida.append(
            schemas.InteressadoDoVeiculo(
                id=i.id,
                nome=i.nome,
                situacao=i.situacao,
                responsavel=_ref(i.responsavel),
                resumo=interessados.resumo_interesse(i),
                motivo="marcou" if marcou else "combina",
                aviso_id=aviso.id if aviso else None,
                aviso_status=aviso.status if aviso else None,
            )
        )
    return saida
