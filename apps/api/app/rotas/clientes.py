from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import exists, false, or_, select
from sqlalchemy.orm import Session, selectinload

from app import audit, schemas
from app.db import obter_db
from app.importacao_bndv import busca_por_placa
from app.interessados import filtro_visiveis, resumo_interesse
from app.models import Cliente, CompraAnterior, Interessado, Usuario, Venda
from app.permissoes import P, acompanha_proprias, exigir, filtro_importadas, pode
from app.validacao import so_digitos

router = APIRouter(prefix="/clientes", tags=["clientes"])


def _cpf_livre(db: Session, cpf_cnpj: str | None, ignorar_id: int | None = None) -> None:
    if not cpf_cnpj:
        return
    outro = db.scalar(select(Cliente).where(Cliente.cpf_cnpj == cpf_cnpj))
    if outro is not None and outro.id != ignorar_id:
        raise HTTPException(
            status.HTTP_409_CONFLICT, f"Este CPF/CNPJ já está cadastrado: {outro.nome}."
        )


def _cliente_visivel(usuario: Usuario):
    """Cliente que só existe por vendas importadas do Asaas fica escondido de quem não as vê
    (antes da liberação para a equipe). Quem também veio do BNDV (compra anterior) aparece:
    o histórico do BNDV é da equipe."""
    if pode(usuario, P.asaas_importadas):
        return Cliente.id.is_not(None)
    so_importadas = exists().where(Venda.cliente_id == Cliente.id, Venda.importada.is_(True))
    outras = exists().where(Venda.cliente_id == Cliente.id, Venda.importada.is_(False))
    do_bndv = exists().where(CompraAnterior.cliente_id == Cliente.id)
    return ~so_importadas | outras | do_bndv


@router.get("", response_model=list[schemas.ClienteOut])
def listar(
    busca: str | None = None,
    todos: bool = False,
    usuario: Usuario = Depends(exigir(P.clientes_ver)),
    db: Session = Depends(obter_db),
):
    consulta = select(Cliente).where(_cliente_visivel(usuario))
    if busca and busca.strip():
        termo = busca.strip()
        filtros = [Cliente.nome.ilike(f"%{termo}%")]
        digitos = so_digitos(termo)
        if len(digitos) >= 3:
            filtros += [
                Cliente.cpf_cnpj.like(f"%{digitos}%"),
                Cliente.telefone.like(f"%{digitos}%"),
                Cliente.telefone2.like(f"%{digitos}%"),
            ]
        placa = busca_por_placa(termo)
        if placa:  # quem comprou esta placa no sistema anterior (BNDV)
            filtros.append(
                exists().where(
                    CompraAnterior.cliente_id == Cliente.id, CompraAnterior.placa == placa
                )
            )
        consulta = consulta.where(or_(*filtros))
    # a lista de A a Z pede todos (`todos=true`); a busca da venda nova fica nos 30 primeiros
    consulta = consulta.order_by(Cliente.nome)
    if not todos:
        consulta = consulta.limit(30)
    return db.scalars(consulta).all()


@router.post("", response_model=schemas.ClienteOut, status_code=status.HTTP_201_CREATED)
def criar(
    dados: schemas.ClienteCriar,
    _: Usuario = Depends(exigir(P.vendas_registrar)),
    db: Session = Depends(obter_db),
):
    _cpf_livre(db, dados.cpf_cnpj)
    cliente = Cliente(**dados.model_dump())
    db.add(cliente)
    db.commit()
    return cliente


@router.patch("/{cliente_id}", response_model=schemas.ClienteOut)
def atualizar(
    cliente_id: int,
    dados: schemas.ClienteAtualizar,
    _: Usuario = Depends(exigir(P.vendas_ver_todas)),
    db: Session = Depends(obter_db),
):
    cliente = db.get(Cliente, cliente_id)
    if cliente is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Cliente não encontrado.")
    campos = dados.model_dump(exclude_unset=True)
    if campos.get("nome", cliente.nome) is None:
        raise HTTPException(422, "O nome é obrigatório.")
    _cpf_livre(db, campos.get("cpf_cnpj"), ignorar_id=cliente.id)
    if "cpf_cnpj" in campos and campos["cpf_cnpj"] != cliente.cpf_cnpj:
        cliente.asaas_id = None  # outro documento: o cadastro no Asaas é procurado de novo
    for campo, valor in campos.items():
        setattr(cliente, campo, valor)
    db.commit()
    return cliente


# ---------- Ficha do cliente: dados, compras e interessados ligados (os documentos têm rota
# própria, com permissão própria: app/rotas/documentos.py)


@router.get("/{cliente_id}/ficha", response_model=schemas.ClienteFicha)
def ficha(
    cliente_id: int,
    usuario: Usuario = Depends(exigir(P.clientes_ver)),
    db: Session = Depends(obter_db),
):
    cliente = db.scalar(select(Cliente).where(Cliente.id == cliente_id, _cliente_visivel(usuario)))
    if cliente is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Cliente não encontrado.")
    consulta = (
        select(Venda)
        .where(Venda.cliente_id == cliente.id, filtro_importadas(usuario))
        .options(selectinload(Venda.veiculo))
        .order_by(Venda.data_venda.desc(), Venda.id.desc())
    )
    if not pode(usuario, P.vendas_ver_todas):
        # quem acompanha as próprias vê só as dele; quem não acompanha (vendedor) não vê compras
        consulta = consulta.where(
            Venda.vendedor_id == usuario.id if acompanha_proprias(usuario) else false()
        )
    compras = [
        schemas.CompraDoCliente(
            venda_id=v.id,
            data_venda=v.data_venda,
            valor=v.valor,
            status=v.status,
            veiculo=schemas.VeiculoRef(
                id=v.veiculo.id,
                descricao=v.veiculo.descricao,
                tipo=v.veiculo.tipo,
                placa=v.veiculo.placa,
            ),
        )
        for v in db.scalars(consulta)
    ]
    ligados = []
    if pode(usuario, P.interessados_ver):
        ligados = [
            schemas.InteressadoDoCliente(
                id=i.id, nome=i.nome, situacao=i.situacao, resumo=resumo_interesse(i)
            )
            for i in db.scalars(
                select(Interessado)
                .where(Interessado.cliente_id == cliente.id, filtro_visiveis(usuario))
                .order_by(Interessado.id.desc())
            )
        ]
    visiveis = {c.venda_id for c in compras}
    # histórico do sistema anterior: sem valores, visível a quem vê a ficha (decisão da loja)
    anteriores = db.scalars(
        select(CompraAnterior)
        .where(CompraAnterior.cliente_id == cliente.id)
        .order_by(CompraAnterior.data_venda.desc(), CompraAnterior.id.desc())
    ).all()
    ficha = schemas.ClienteFicha(
        cliente=schemas.ClienteOut.model_validate(cliente),
        compras=compras,
        interessados=ligados,
        compras_anteriores=[
            schemas.CompraAnteriorOut.model_validate(c).model_copy(
                # o carnê do Asaas só aparece para quem vê essa venda na lista de compras
                update={"venda_id": c.venda_id if c.venda_id in visiveis else None}
            )
            for c in anteriores
        ],
    )
    audit.registrar_consulta(
        db, usuario, "abriu", f"Abriu a ficha do cliente {cliente.nome}", entidade_id=cliente.id
    )
    return ficha
