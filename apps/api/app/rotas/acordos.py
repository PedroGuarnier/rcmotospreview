"""Cobrança: juros, multa e desconto (configuração do dono) e renegociação (acordos)."""

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from app import acordos, schemas
from app.acordos import ErroAcordo
from app.db import obter_db
from app.models import ACORDO_EM_NEGOCIACAO, Acordo, StatusAcordo, Usuario, Venda
from app.permissoes import P, conferir_importada, exigir, filtro_importadas
from app.tempo import hoje

router = APIRouter(prefix="/cobranca", tags=["cobrança: acordos"])


def _falha(erro: ErroAcordo) -> HTTPException:
    return HTTPException(erro.status, erro.mensagem)


# ---------- juros, multa e desconto


def _encargos_out(db: Session) -> schemas.EncargosConfig:
    cfg = acordos.configuracao(db)
    return schemas.EncargosConfig.model_construct(
        multa_percentual=cfg.cobranca_multa_percentual,
        juros_mes_percentual=cfg.cobranca_juros_mes_percentual,
        desconto_tipo=cfg.cobranca_desconto_tipo,
        desconto_valor=cfg.cobranca_desconto_valor,
        desconto_dias=cfg.cobranca_desconto_dias,
    )


@router.get("/encargos", response_model=schemas.EncargosConfig)
def ver_encargos(_: Usuario = Depends(exigir(P.cobranca_ver)), db: Session = Depends(obter_db)):
    return _encargos_out(db)


@router.put("/encargos", response_model=schemas.EncargosConfig)
def editar_encargos(
    dados: schemas.EncargosConfig,
    _: Usuario = Depends(exigir(P.configuracoes_editar)),
    db: Session = Depends(obter_db),
):
    """Vale para os carnês criados daqui em diante: cada carnê guarda os valores do dia."""
    cfg = acordos.configuracao(db)
    cfg.cobranca_multa_percentual = dados.multa_percentual
    cfg.cobranca_juros_mes_percentual = dados.juros_mes_percentual
    cfg.cobranca_desconto_tipo = dados.desconto_tipo
    cfg.cobranca_desconto_valor = dados.desconto_valor
    cfg.cobranca_desconto_dias = dados.desconto_dias
    db.commit()
    return _encargos_out(db)


# ---------- política de renegociação


@router.get("/politica-acordo", response_model=schemas.PoliticaAcordo)
def ver_politica(_: Usuario = Depends(exigir(P.cobranca_ver)), db: Session = Depends(obter_db)):
    return acordos.politica(db)


@router.put("/politica-acordo", response_model=schemas.PoliticaAcordo)
def editar_politica(
    dados: schemas.PoliticaAcordo,
    _: Usuario = Depends(exigir(P.configuracoes_editar)),
    db: Session = Depends(obter_db),
):
    """Vale para as propostas feitas daqui em diante (cada acordo guarda a política usada)."""
    cfg = acordos.configuracao(db)
    cfg.acordo_max_parcelas = dados.max_parcelas
    cfg.acordo_divisao = dados.divisao
    cfg.acordo_desconto_max_encargos = dados.desconto_max_encargos
    cfg.acordo_entrada_minima = dados.entrada_minima
    cfg.acordo_intervalo_meses = dados.intervalo_meses
    cfg.acordo_dias_quebra = dados.dias_quebra
    db.commit()
    return acordos.politica(db)


# ---------- simular e propor


@router.post("/vendas/{venda_id}/acordos/simular", response_model=schemas.SimulacaoAcordo)
def simular(
    venda_id: int,
    proposta: schemas.PropostaAcordo,
    _: Usuario = Depends(exigir(P.cobranca_negociar)),
    db: Session = Depends(obter_db),
):
    """Calcula o acordo e diz se está dentro da alçada. Não grava nada."""
    try:
        cobranca = acordos.carregar_cobranca(db, venda_id)
        return acordos.simular_acordo(db, cobranca, proposta, hoje())
    except ErroAcordo as erro:
        raise _falha(erro) from erro
    finally:
        db.rollback()


@router.post("/vendas/{venda_id}/acordos", response_model=schemas.AcordoOut, status_code=201)
def propor(
    venda_id: int,
    dados: schemas.NovaPropostaAcordo,
    usuario: Usuario = Depends(exigir(P.cobranca_negociar)),
    db: Session = Depends(obter_db),
):
    """Dentro da alçada (ou feito pelo dono): aguardando o aceite do cliente. Com
    `enviar_ao_dono`: vira card para o dono aprovar, contrapropor ou recusar."""
    proposta = schemas.PropostaAcordo(**dados.model_dump(exclude={"obs", "enviar_ao_dono"}))
    try:
        if dados.enviar_ao_dono:
            acordo = acordos.propor_ao_responsavel(
                db, venda_id, proposta, usuario, obs=dados.obs, dia=hoje()
            )
        else:
            acordo = acordos.criar_acordo(
                db, venda_id, proposta, usuario, obs=dados.obs, dia=hoje()
            )
    except ErroAcordo as erro:
        db.rollback()
        raise _falha(erro) from erro
    return _out(db, acordo.id)


# ---------- leitura


def _out(db: Session, acordo_id: int) -> schemas.AcordoOut:
    db.expire_all()
    return acordos.acordo_out(acordos.carregar(db, acordo_id))


SITUACOES = {
    "pendentes": [StatusAcordo.aguardando_aprovacao],
    "andamento": list(ACORDO_EM_NEGOCIACAO),
    "ativos": [StatusAcordo.ativo],
    "quebrados": [StatusAcordo.quebrado],
    "quitados": [StatusAcordo.quitado],
    "encerrados": [StatusAcordo.recusado, StatusAcordo.contraproposta, StatusAcordo.cancelado],
}


@router.get("/acordos", response_model=list[schemas.AcordoOut])
def listar(
    situacao: str | None = Query(None, description=", ".join(SITUACOES)),
    venda_id: int | None = None,
    usuario: Usuario = Depends(exigir(P.cobranca_ver)),
    db: Session = Depends(obter_db),
):
    consulta = (
        select(Acordo)
        .join(Acordo.venda)
        .where(filtro_importadas(usuario))
        .options(
            selectinload(Acordo.venda).selectinload(Venda.cliente),
            selectinload(Acordo.venda).selectinload(Venda.veiculo),
            selectinload(Acordo.parcelas),
            selectinload(Acordo.criado_por),
            selectinload(Acordo.decidido_por),
        )
        .order_by(Acordo.id.desc())
        .limit(300)
    )
    if situacao:
        if situacao not in SITUACOES:
            raise HTTPException(422, "Situação desconhecida.")
        consulta = consulta.where(Acordo.status.in_(SITUACOES[situacao]))
    if venda_id is not None:
        consulta = consulta.where(Acordo.venda_id == venda_id)
    return [acordos.acordo_out(a) for a in db.scalars(consulta)]


@router.get("/acordos/{acordo_id}", response_model=schemas.AcordoOut)
def ver(
    acordo_id: int,
    usuario: Usuario = Depends(exigir(P.cobranca_ver)),
    db: Session = Depends(obter_db),
):
    try:
        acordo = acordos.carregar(db, acordo_id)
        conferir_importada(usuario, acordo.venda)
        return acordos.acordo_out(acordo)
    except ErroAcordo as erro:
        raise _falha(erro) from erro


# ---------- card do dono


@router.post("/acordos/{acordo_id}/aprovar", response_model=schemas.AcordoOut)
def aprovar(
    acordo_id: int,
    dados: schemas.DecisaoAcordo,
    dono: Usuario = Depends(exigir(P.cobranca_aprovar_acordo)),
    db: Session = Depends(obter_db),
):
    try:
        acordos.aprovar(db, acordo_id, dono, dados.obs)
    except ErroAcordo as erro:
        db.rollback()
        raise _falha(erro) from erro
    return _out(db, acordo_id)


@router.post("/acordos/{acordo_id}/recusar", response_model=schemas.AcordoOut)
def recusar(
    acordo_id: int,
    dados: schemas.DecisaoAcordo,
    dono: Usuario = Depends(exigir(P.cobranca_aprovar_acordo)),
    db: Session = Depends(obter_db),
):
    try:
        acordos.recusar(db, acordo_id, dono, dados.obs)
    except ErroAcordo as erro:
        db.rollback()
        raise _falha(erro) from erro
    return _out(db, acordo_id)


@router.post("/acordos/{acordo_id}/contrapropor", response_model=schemas.AcordoOut, status_code=201)
def contrapropor(
    acordo_id: int,
    dados: schemas.ContrapropostaAcordo,
    dono: Usuario = Depends(exigir(P.cobranca_aprovar_acordo)),
    db: Session = Depends(obter_db),
):
    """Devolve a nova proposta (aguardando o aceite do cliente)."""
    proposta = schemas.PropostaAcordo(**dados.model_dump(exclude={"obs"}))
    try:
        novo = acordos.contrapropor(db, acordo_id, proposta, dono, obs=dados.obs, dia=hoje())
    except ErroAcordo as erro:
        db.rollback()
        raise _falha(erro) from erro
    return _out(db, novo.id)


# ---------- aceite, efetivação e cancelamento


@router.post("/acordos/{acordo_id}/aceite", response_model=schemas.AcordoOut)
def aceite(
    acordo_id: int,
    dados: schemas.AceiteAcordo,
    usuario: Usuario = Depends(exigir(P.cobranca_negociar)),
    db: Session = Depends(obter_db),
):
    """Registra que o cliente respondeu ACEITO e efetiva o acordo no Asaas. Falha do Asaas
    não perde o aceite: o acordo fica com erro e "tentar de novo"."""
    try:
        acordos.registrar_acordo(db, dados, usuario, acordo_id=acordo_id, dia=hoje())
    except ErroAcordo as erro:
        db.rollback()
        raise _falha(erro) from erro
    return _out(db, acordo_id)


@router.post("/acordos/{acordo_id}/efetivar", response_model=schemas.AcordoOut)
def efetivar(
    acordo_id: int,
    usuario: Usuario = Depends(exigir(P.cobranca_negociar)),
    db: Session = Depends(obter_db),
):
    """Tenta de novo a troca das cobranças no Asaas. Repetir não duplica."""
    try:
        acordos.carregar(db, acordo_id)
    except ErroAcordo as erro:
        raise _falha(erro) from erro
    db.rollback()
    acordos.efetivar(db, acordo_id, usuario=usuario, origem="equipe")
    return _out(db, acordo_id)


@router.post("/acordos/{acordo_id}/cancelar", response_model=schemas.AcordoOut)
def cancelar(
    acordo_id: int,
    dados: schemas.MotivoOpcional,
    usuario: Usuario = Depends(exigir(P.cobranca_negociar)),
    db: Session = Depends(obter_db),
):
    """Desiste da proposta antes do aceite; com erro no Asaas, desfaz o que chegou a ser feito
    lá (as cobranças originais voltam a valer)."""
    try:
        atual = acordos.carregar(db, acordo_id)
        if atual.status == StatusAcordo.erro:
            db.rollback()
            acordos.desfazer(db, acordo_id, usuario, dados.motivo)
        else:
            db.rollback()
            acordos.cancelar(db, acordo_id, usuario, dados.motivo)
    except ErroAcordo as erro:
        db.rollback()
        raise _falha(erro) from erro
    return _out(db, acordo_id)
