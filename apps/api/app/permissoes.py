"""Hierarquia de acesso (CLAUDE.md, "Perfis e permissões").

A matriz fica só aqui: a API valida com `exigir(...)` e a interface recebe a lista
pronta em /auth/eu, sem duplicar a regra.
"""

import enum

from fastapi import Depends, HTTPException, Request, status
from sqlalchemy.orm import Session

from app import sessoes
from app.db import obter_db
from app.dois_fatores import perfis_exigidos
from app.models import Perfil, SessaoLogin, Usuario


class P(enum.StrEnum):
    estoque_ver = "estoque.ver"
    estoque_editar = "estoque.editar"
    custos_ver = "custos.ver"  # valor de compra, custos e lucro
    procedencia_consultar = "procedencia.consultar"
    vendas_registrar = "vendas.registrar"
    vendas_ver_todas = "vendas.ver_todas"
    vendas_cancelar = "vendas.cancelar"
    clientes_ver = "clientes.ver"
    comissoes_ver_todas = "comissoes.ver_todas"
    comissoes_pagar = "comissoes.pagar"
    painel_ver = "painel.ver"
    usuarios_gerir = "usuarios.gerir"
    aportes_ver = "aportes.ver"
    historico_ver = "historico.ver"
    historico_veiculo_ver = "historico.veiculo_ver"
    configuracoes_editar = "configuracoes.editar"  # alíquota de imposto e régua (só o dono)
    # Parcelas, inadimplência, recebimentos e histórico da cobrança
    cobranca_ver = "cobranca.ver"
    # Promessa, pausa da régua, contestação, opt-out, reenvio, tentar de novo no Asaas
    cobranca_gerir = "cobranca.gerir"
    # Pós-venda: transferência pelo comprador (e a notificação extrajudicial) e gravame
    linha_pos_venda = "linha.pos_venda"
    # Renegociação: simular, registrar acordo dentro da alçada, enviar ao dono, aceite
    cobranca_negociar = "cobranca.negociar"
    # Aprovar, contrapropor ou recusar acordo fora da alçada (só o dono)
    cobranca_aprovar_acordo = "cobranca.aprovar_acordo"


MATRIZ: dict[Perfil, frozenset[P]] = {
    Perfil.dono: frozenset(P),
    Perfil.gerente: frozenset(
        {
            P.estoque_ver,
            P.estoque_editar,
            P.custos_ver,
            P.procedencia_consultar,
            P.vendas_registrar,
            P.vendas_ver_todas,
            P.vendas_cancelar,
            P.clientes_ver,
            P.comissoes_ver_todas,
            P.painel_ver,
            P.historico_veiculo_ver,
            P.cobranca_ver,
            P.cobranca_gerir,
            P.linha_pos_venda,
            P.cobranca_negociar,
        }
    ),
    Perfil.financeiro: frozenset(
        {
            P.estoque_ver,
            P.vendas_ver_todas,
            P.clientes_ver,
            P.comissoes_ver_todas,
            P.comissoes_pagar,
            P.cobranca_ver,
            P.cobranca_gerir,
            P.linha_pos_venda,
            P.cobranca_negociar,
        }
    ),
    Perfil.vendedor: frozenset({P.estoque_ver, P.vendas_registrar, P.clientes_ver}),
}


def permissoes_de(usuario: Usuario) -> frozenset[P]:
    base = MATRIZ[usuario.perfil]
    if usuario.acesso_aportes:
        base = base | {P.aportes_ver}
    return base


def pode(usuario: Usuario, permissao: P) -> bool:
    return permissao in permissoes_de(usuario)


def usuario_e_sessao(
    request: Request, db: Session = Depends(obter_db)
) -> tuple[Usuario, SessaoLogin]:
    """Usuário e sessão do cookie, sem a exigência das duas etapas (só para as rotas de
    /auth que a pessoa usa justamente para ativar: eu, sair, sessões, duas etapas, senha)."""
    lido = sessoes.autenticar(request, db)
    if lido is None:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Faça login para continuar.")
    usuario, sessao = lido
    # O audit log lê quem está agindo a partir da sessão do banco.
    db.info["usuario"] = usuario
    request.state.sessao = sessao
    return usuario, sessao


def usuario_atual(
    lido: tuple[Usuario, SessaoLogin] = Depends(usuario_e_sessao),
    db: Session = Depends(obter_db),
) -> Usuario:
    usuario, sessao = lido
    # --- Segurança: perfil com as duas etapas exigidas pelo dono ---
    if not sessoes.passou_duas_etapas(usuario, sessao) and usuario.perfil.value in perfis_exigidos(
        db
    ):
        raise HTTPException(status.HTTP_403_FORBIDDEN, MENSAGEM_EXIGE_DOIS_FATORES)
    return usuario


MENSAGEM_EXIGE_DOIS_FATORES = (
    "O seu perfil exige a verificação em duas etapas. Ative em Minha conta para continuar."
)


def exigir(*permissoes: P):
    """Dependência: o usuário logado precisa ter todas as permissões informadas."""

    def _dep(usuario: Usuario = Depends(usuario_atual)) -> Usuario:
        faltando = [p for p in permissoes if not pode(usuario, p)]
        if faltando:
            raise HTTPException(
                status.HTTP_403_FORBIDDEN, "Seu perfil não tem acesso a esta função."
            )
        return usuario

    return _dep
