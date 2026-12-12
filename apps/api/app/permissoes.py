"""Hierarquia de acesso (CLAUDE.md, "Perfis e permissões").

A matriz fica só aqui: a API valida com `exigir(...)` e a interface recebe a lista
pronta em /auth/eu, sem duplicar a regra.
"""

import enum

from fastapi import Depends, HTTPException, Request, status
from sqlalchemy import select, true
from sqlalchemy.orm import Session, object_session

from app import sessoes
from app.db import obter_db
from app.dois_fatores import perfis_exigidos
from app.models import Configuracao, Perfil, SessaoLogin, Usuario, Venda


class P(enum.StrEnum):
    estoque_ver = "estoque.ver"
    estoque_editar = "estoque.editar"
    custos_ver = "custos.ver"  # valor de compra, custos e lucro
    procedencia_consultar = "procedencia.consultar"
    vendas_registrar = "vendas.registrar"
    vendas_ver_todas = "vendas.ver_todas"
    vendas_cancelar = "vendas.cancelar"
    clientes_ver = "clientes.ver"
    # Trazer clientes, histórico e estoque das planilhas do BNDV (sistema anterior): só o dono
    bndv_importar = "bndv.importar"
    comissoes_ver_todas = "comissoes.ver_todas"
    comissoes_pagar = "comissoes.pagar"
    # Vendedor e comissão da venda: definir a % (ou valor) na venda, trocar o vendedor de uma
    # venda registrada e lançar comissão em venda que ficou sem. Dono e gerente.
    comissoes_definir = "comissoes.definir"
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
    # ---------- Venda nova
    # Receber veículo na troca: ele entra no estoque com valor de compra = avaliação
    # (estoque + custos). Dono e gerente; o vendedor pede a um deles.
    vendas_troca = "vendas.troca"
    # ---------- Despesas, resultado do mês, relatório do contador e metas ----------
    despesas_ver = "despesas.ver"  # despesas da loja (não inclui aportes nem custo de veículo)
    despesas_editar = "despesas.editar"  # lançar, editar, pagar, comprovante e recorrentes
    despesas_categorias = "despesas.categorias"  # criar, renomear e desativar categorias
    relatorio_contador = "relatorio.contador"  # exportar o mês para o contador (.xlsx/.csv)
    metas_ver_todas = "metas.ver_todas"  # o vendedor vê só a própria meta
    metas_definir = "metas.definir"
    # ---- Interessados e documentos
    # Interessados: os próprios e os sem responsável (vendedor); com `gerir`, todos, atribuir a
    # qualquer vendedor e excluir (pedido de exclusão, LGPD)
    interessados_ver = "interessados.ver"
    interessados_gerir = "interessados.gerir"
    # Documentos do veículo (CRLV, nota/recibo de compra com o valor pago, vistoria)
    documentos_veiculo = "documentos.veiculo"
    # Documentos do cliente (CNH/RG, comprovante de residência, contrato assinado)
    documentos_cliente_ver = "documentos.cliente_ver"
    documentos_cliente_editar = "documentos.cliente_editar"
    # ---- Biblioteca de modelos de documentos (contrato, recibo, garantia, termos, notificação):
    # criar, importar do Word, editar, duplicar, definir o padrão, arquivar. Dono e gerente.
    # Emitir o documento continua com quem vê a venda.
    documentos_modelos = "documentos.modelos"
    # ---- Minha área: a área pessoal da própria pessoa (contas, receitas e veículos dela, sem
    # relação com a loja). Não vem do perfil: o dono libera pessoa a pessoa
    # (`Usuario.acesso_area_pessoal`), inclusive para si. Ninguém vê a área de outra pessoa.
    area_pessoal = "area_pessoal"
    # ---- Quadro da linha do veículo (etapas, pendências, mover). O vendedor não vê (07/12/2026).
    quadro_ver = "quadro.ver"
    # ---- Acompanhar depois as PRÓPRIAS vendas (lista, ficha, documentos), comissões e meta.
    # Quem vê todas (vendas/comissões/metas.ver_todas) não precisa. O vendedor NÃO tem (decisão
    # da loja, 07/12/2026): registra a venda (valor, forma, parcelas) e não acompanha mais nada;
    # dos valores, só vê o preço de vitrine do veículo.
    vendas_acompanhar = "vendas.acompanhar"
    # ---- Histórico do Asaas e vendas importadas (08/12/2026). Por enquanto só a conta de TI
    # (chave `Usuario.acesso_historico_asaas`): vê o histórico, importa os carnês antigos e vê
    # as vendas importadas. Quando a TI libera para a equipe (`importadas_liberadas`), o
    # histórico passa a dono, gerente e financeiro, o dono também importa e as vendas
    # importadas aparecem para todos (cada tela continua com a sua permissão).
    asaas_historico = "asaas.historico"
    asaas_importar = "asaas.importar"
    asaas_importadas = "asaas.importadas"


# Permissões que não vêm do perfil (nem do perfil dono): dependem de uma chave no usuário.
POR_CHAVE: frozenset[P] = frozenset(
    {P.area_pessoal, P.asaas_historico, P.asaas_importar, P.asaas_importadas}
)
CHAVE_ASAAS = frozenset({P.asaas_historico, P.asaas_importar, P.asaas_importadas})
# Depois da liberação para a equipe:
HISTORICO_LIBERADO = frozenset({Perfil.dono, Perfil.gerente, Perfil.financeiro})
IMPORTAR_LIBERADO = frozenset({Perfil.dono})


MATRIZ: dict[Perfil, frozenset[P]] = {
    Perfil.dono: frozenset(P) - POR_CHAVE,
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
            P.comissoes_definir,
            P.painel_ver,
            P.quadro_ver,
            P.historico_veiculo_ver,
            P.cobranca_ver,
            P.cobranca_gerir,
            P.linha_pos_venda,
            P.cobranca_negociar,
            # Venda nova
            P.vendas_troca,
            # interessados e documentos
            P.interessados_ver,
            P.interessados_gerir,
            P.documentos_veiculo,
            P.documentos_cliente_ver,
            P.documentos_cliente_editar,
            # modelos de documentos (o texto do advogado)
            P.documentos_modelos,
        }
    ),
    Perfil.financeiro: frozenset(
        {
            P.estoque_ver,
            P.vendas_ver_todas,
            P.clientes_ver,
            P.comissoes_ver_todas,
            P.comissoes_pagar,
            P.quadro_ver,
            P.cobranca_ver,
            P.cobranca_gerir,
            P.linha_pos_venda,
            P.cobranca_negociar,
            # documentos do cliente (contrato assinado, comprovantes para a cobrança)
            P.documentos_cliente_ver,
            P.documentos_cliente_editar,
        }
    ),
    Perfil.vendedor: frozenset(
        {
            P.estoque_ver,
            P.vendas_registrar,
            P.clientes_ver,
            # interessados: os próprios e os sem responsável
            P.interessados_ver,
        }
    ),
}


# ---------- Despesas, resultado do mês, relatório do contador e metas ----------
# O dono já tem tudo (frozenset(P)). Resultado do mês = custos.ver + despesas.ver.
_GESTAO: dict[Perfil, set[P]] = {
    Perfil.gerente: {P.despesas_ver, P.metas_ver_todas},
    Perfil.financeiro: {P.despesas_ver, P.despesas_editar, P.relatorio_contador},
}
MATRIZ = {perfil: base | _GESTAO.get(perfil, set()) for perfil, base in MATRIZ.items()}


def importadas_liberadas(db: Session | None) -> bool:
    """A TI já liberou as vendas importadas do Asaas para a equipe? Lido uma vez por sessão."""
    if db is None:
        return False
    if "asaas_importadas_liberadas" not in db.info:
        quando = db.scalar(
            select(Configuracao.asaas_importadas_liberadas_em).where(Configuracao.id == 1)
        )
        db.info["asaas_importadas_liberadas"] = quando is not None
    return db.info["asaas_importadas_liberadas"]


def permissoes_de(usuario: Usuario) -> frozenset[P]:
    base = MATRIZ[usuario.perfil]
    if usuario.acesso_aportes:
        base = base | {P.aportes_ver}
    if usuario.acesso_area_pessoal:
        base = base | {P.area_pessoal}
    if usuario.acesso_historico_asaas:
        base = base | CHAVE_ASAAS
    elif importadas_liberadas(object_session(usuario)):
        base = base | {P.asaas_importadas}
        if usuario.perfil in HISTORICO_LIBERADO:
            base = base | {P.asaas_historico}
        if usuario.perfil in IMPORTAR_LIBERADO:
            base = base | {P.asaas_importar}
    return base


def filtro_importadas(usuario: Usuario):
    """Condição sobre `Venda` para as consultas: quem não vê as vendas importadas do Asaas
    (antes da liberação, todos menos a TI) não as recebe."""
    return true() if pode(usuario, P.asaas_importadas) else Venda.importada.is_(False)


def conferir_importada(usuario: Usuario, venda: Venda | None) -> None:
    """Venda importada do Asaas antes da liberação: para quem não a vê, não existe (404)."""
    if venda is not None and venda.importada and not pode(usuario, P.asaas_importadas):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Venda não encontrada.")


def pode(usuario: Usuario, permissao: P) -> bool:
    return permissao in permissoes_de(usuario)


def ve_a_venda(usuario: Usuario, vendedor_id: int) -> bool:
    """Vê uma venda depois de registrada: quem vê todas, ou o próprio vendedor se acompanha."""
    return pode(usuario, P.vendas_ver_todas) or (
        vendedor_id == usuario.id and pode(usuario, P.vendas_acompanhar)
    )


def acompanha_proprias(usuario: Usuario) -> bool:
    return pode(usuario, P.vendas_acompanhar)


# Quem vê valores além do preço de vitrine (FIPE, por exemplo). O vendedor não (07/12/2026).
VALORES_ALEM_DA_VITRINE = (P.custos_ver, P.vendas_ver_todas, P.estoque_editar, P.vendas_troca)


def ve_valores(usuario: Usuario) -> bool:
    return any(pode(usuario, p) for p in VALORES_ALEM_DA_VITRINE)


# Perfis cujas consultas (fichas abertas, perguntas ao assistente) vão para o Histórico, além
# das alterações (que vão para todos). Pedido da loja, 07/12/2026.
RASTREAR_CONSULTAS: frozenset[Perfil] = frozenset({Perfil.vendedor})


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


def exigir_alguma(*permissoes: P):
    """Dependência: basta ter uma das permissões informadas."""

    def _dep(usuario: Usuario = Depends(usuario_atual)) -> Usuario:
        if not any(pode(usuario, p) for p in permissoes):
            raise HTTPException(
                status.HTTP_403_FORBIDDEN, "Seu perfil não tem acesso a esta função."
            )
        return usuario

    return _dep
