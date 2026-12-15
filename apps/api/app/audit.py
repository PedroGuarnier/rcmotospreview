"""Audit log automático.

Toda criação, alteração e exclusão feita pelo ORM vira uma linha em `audit_log`,
na mesma transação — não depende de cada rota lembrar de registrar.
Quem está agindo vem de `session.info["usuario"]` (preenchido em `usuario_atual`).
"""

import enum
import re
from datetime import UTC, date, datetime, time, timedelta
from decimal import Decimal
from typing import Any

from sqlalchemy import event, insert, select
from sqlalchemy import inspect as sa_inspect
from sqlalchemy.orm import Session

from app.models import (
    Acordo,
    AnotacaoInteressado,
    Aporte,
    AuditLog,
    AvisoInteressado,
    CategoriaDespesa,
    CategoriaPessoal,
    Cliente,
    Cobranca,
    Comissao,
    CompraAnterior,
    Configuracao,
    ConfiguracaoLinha,
    ConfiguracaoSeguranca,
    ConfiguracaoVenda,
    CustoVeiculo,
    DebitoVeiculo,
    Despesa,
    DespesaRecorrente,
    DevolucaoVenda,
    Documento,
    DocumentoEmitido,
    EstoqueBndv,
    EtapaRegua,
    EtapaTransferencia,
    FotoVeiculo,
    HistoricoPessoal,
    Interessado,
    InteresseVeiculo,
    LancamentoPessoal,
    LaudoProcedencia,
    MetaVendedor,
    ModeloDocumento,
    Parcela,
    PosVenda,
    RecorrentePessoal,
    Usuario,
    Veiculo,
    VeiculoPessoal,
    Venda,
    VendaPagamento,
)

# Só estas tabelas entram no histórico. `ContagemSite` (visitas e cliques do site) fica de fora
# de propósito: é contagem anônima, não alteração de negócio, e encheria o histórico.
ENTIDADES: dict[type, str] = {
    Usuario: "usuario",
    Veiculo: "veiculo",
    CustoVeiculo: "custo",
    FotoVeiculo: "foto",
    Cliente: "cliente",
    Venda: "venda",
    Comissao: "comissao",
    Aporte: "aporte",
    LaudoProcedencia: "laudo",
    Configuracao: "configuracao",
    # Cobrança: o detalhe de cada passo fica também em `eventos_cobranca` (e os disparos da
    # régua em `regua_disparos`), que são registros só de inserção e não entram aqui.
    Cobranca: "cobranca",
    Parcela: "parcela",
    EtapaRegua: "etapa_regua",
    # Linha do veículo. As entradas em cada etapa (`veiculo_etapas`) e os avisos já dados
    # (`avisos_linha`) são registros só de inserção e não entram aqui.
    DebitoVeiculo: "debito",
    PosVenda: "pos_venda",
    EtapaTransferencia: "etapa_transferencia",
    ConfiguracaoLinha: "configuracao_linha",
    Acordo: "acordo",
    # Venda nova
    VendaPagamento: "pagamento_venda",
    ConfiguracaoVenda: "configuracao_venda",
    # ---------- Despesas da loja e metas por vendedor ----------
    CategoriaDespesa: "categoria_despesa",
    Despesa: "despesa",
    DespesaRecorrente: "despesa_recorrente",
    MetaVendedor: "meta",
    # Interessados e documentos. O cache da FIPE (`fipe_cache`) fica de fora: é cache técnico.
    Interessado: "interessado",
    AnotacaoInteressado: "anotacao_interessado",
    InteresseVeiculo: "interesse_veiculo",
    AvisoInteressado: "aviso_interessado",
    Documento: "documento",
    # --- Segurança: exigência das duas etapas por perfil. As sessões (`sessoes`) e os segredos
    # das duas etapas não entram: ativar, desligar e redefinir viram eventos próprios
    # (entidade "seguranca"), sem segredo nenhum no histórico.
    ConfiguracaoSeguranca: "configuracao_seguranca",
    # Biblioteca de modelos de documentos (o texto inteiro entra: é o histórico das versões)
    # e devolução da venda cancelada
    ModeloDocumento: "modelo_documento",
    DevolucaoVenda: "devolucao_venda",
    # Com que modelo cada documento da venda saiu (o texto do modelo fica na própria linha e
    # no histórico do modelo; aqui entra só qual modelo foi usado)
    DocumentoEmitido: "documento_emitido",
    # BNDV (sistema anterior): o histórico de compras importado e a conferência do estoque
    CompraAnterior: "compra_anterior",
    EstoqueBndv: "estoque_bndv",
}

# Minha área (área pessoal de cada usuário): o histórico vai para `pessoal_historico`, que só a
# própria pessoa vê — nunca para `audit_log`, que o dono vê no Histórico.
PESSOAIS: dict[type, str] = {
    CategoriaPessoal: "categoria",
    VeiculoPessoal: "veiculo",
    RecorrentePessoal: "recorrente",
    LancamentoPessoal: "lancamento",
}

# Dados pessoais de quem pediu aviso (o cadastro pode ser apagado a pedido, LGPD; o histórico
# não é alterado): o histórico guarda só o final do telefone.
MASCARADOS: dict[type, set[str]] = {Interessado: {"telefone"}}


def _mascarar(obj: Any, chave: str, valor: Any) -> Any:
    if valor is None or chave not in MASCARADOS.get(type(obj), ()):
        return valor
    texto = str(valor)
    return f"•••{texto[-4:]}" if len(texto) > 4 else "•••"


# Campos de controle que não interessam ao histórico.
IGNORAR = {
    "criado_em",
    "atualizado_em",
    "tentativas_login",
    "bloqueado_ate",
    "versao_sessao",
    "situacao_desde",
    "dados",  # corpo do laudo de procedência (grande; o laudo em si fica guardado)
    "pix_copia_cola",  # cache do Pix da parcela (o Asaas gera de novo quando precisa)
    "pix_atualizado_em",
    "tentou_em",
    "calculo",  # cálculo do acordo (pagamentos e política): fica no próprio acordo
    "valor_encargos",  # juros e multa do Asaas: mudam todo dia na parcela vencida
    "gerada_ate",  # controle da despesa recorrente (a despesa gerada já entra no histórico)
}
SECRETOS = {"senha_hash"}
# Por entidade: campos que não entram no histórico dela.
IGNORAR_EM: dict[type, set[str]] = {
    DocumentoEmitido: {"texto"},
    # a hora da última consulta à B3 (cada consulta já fica em `gravame_b3_operacoes`)
    PosVenda: {"gravame_b3_consultado_em"},
    # na área pessoal o dono do registro é sempre a própria pessoa (já está na linha)
    **{tipo: {"usuario_id", "comprovante_arquivo"} for tipo in PESSOAIS},
}


def _ignorar(obj: Any, chave: str) -> bool:
    return chave in IGNORAR or chave in IGNORAR_EM.get(type(obj), ())


def _json(valor: Any) -> Any:
    if isinstance(valor, Decimal):
        return str(valor.quantize(Decimal("0.01")))  # todo Decimal do sistema é dinheiro
    if isinstance(valor, datetime | date | time):
        return valor.isoformat()
    if isinstance(valor, enum.Enum):
        return valor.value
    return valor


# O tipo do modelo de documento como a loja fala (o resumo aparece no Histórico).
_TIPO_MODELO = {
    "contrato": "contrato",
    "recibo": "recibo",
    "garantia": "termo de garantia",
    "responsabilidade": "termo de responsabilidade",
    "devolucao": "termo de devolução",
    "notificacao": "notificação extrajudicial",
}


def _rotulo(obj: Any) -> str:
    if isinstance(obj, Veiculo):
        return obj.descricao
    if isinstance(obj, Usuario | Cliente):
        return obj.nome
    if isinstance(obj, CustoVeiculo | Aporte):
        return obj.descricao
    if isinstance(obj, LaudoProcedencia):
        return f"da placa {obj.placa}"
    if isinstance(obj, Configuracao):
        return "da loja"
    if isinstance(obj, Cobranca):
        return f"carnê da venda nº {obj.venda_id}"
    if isinstance(obj, Parcela):
        return f"parcela {obj.numero} da venda nº {obj.venda_id}"
    if isinstance(obj, EtapaRegua):
        return f"etapa da régua: {obj.nome}"
    if isinstance(obj, DebitoVeiculo):
        return f"débito: {obj.descricao}"
    if isinstance(obj, PosVenda):
        return f"pós-venda da venda nº {obj.venda_id}"
    if isinstance(obj, EtapaTransferencia):
        return f"lembrete da transferência: {obj.nome}"
    if isinstance(obj, ConfiguracaoLinha):
        return "da linha do veículo"
    if isinstance(obj, Acordo):
        return f"acordo nº {obj.id} da venda nº {obj.venda_id}"
    # Venda nova
    if isinstance(obj, VendaPagamento):
        return f"{obj.tipo.value.replace('_', ' ')} da venda nº {obj.venda_id}"
    if isinstance(obj, ConfiguracaoVenda):
        return "da venda (crediário, garantia e documentos)"
    # ---------- Despesas da loja e metas por vendedor
    if isinstance(obj, CategoriaDespesa):
        return f"categoria de despesa: {obj.nome}"
    if isinstance(obj, Despesa):
        return f"despesa: {obj.descricao} ({obj.competencia:%m/%Y})"
    if isinstance(obj, DespesaRecorrente):
        return f"despesa recorrente: {obj.descricao}"
    if isinstance(obj, MetaVendedor):
        return f"meta de {obj.mes:%m/%Y} do vendedor nº {obj.vendedor_id}"
    if isinstance(obj, Interessado):
        return f"interessado: {obj.nome}"
    if isinstance(obj, AnotacaoInteressado):
        return f"anotação do interessado nº {obj.interessado_id}: {obj.texto}"
    if isinstance(obj, InteresseVeiculo):
        return f"veículo de interesse do interessado nº {obj.interessado_id}"
    if isinstance(obj, AvisoInteressado):
        return f"aviso de chegada para o interessado nº {obj.interessado_id} ({obj.status})"
    if isinstance(obj, Documento):
        dono = f"veículo nº {obj.veiculo_id}" if obj.veiculo_id else f"cliente nº {obj.cliente_id}"
        return f"documento ({obj.tipo}) do {dono}: {obj.nome_original}"
    if isinstance(obj, ConfiguracaoSeguranca):
        return "de segurança"
    if isinstance(obj, ModeloDocumento):
        tipo = getattr(obj.tipo, "value", obj.tipo)
        return f"modelo de documento ({_TIPO_MODELO.get(tipo, tipo)}): {obj.nome}"
    if isinstance(obj, DevolucaoVenda):
        return f"devolução da venda nº {obj.venda_id}"
    if isinstance(obj, DocumentoEmitido):
        tipo = getattr(obj.tipo, "value", obj.tipo)
        return f"{_TIPO_MODELO.get(tipo, tipo)} da venda nº {obj.venda_id}"
    if isinstance(obj, LancamentoPessoal):
        tipo = "receita" if obj.tipo == "receita" else "despesa"
        return f"{tipo}: {obj.descricao} ({obj.competencia:%m/%Y})"
    if isinstance(obj, RecorrentePessoal):
        return f"recorrente: {obj.descricao}"
    if isinstance(obj, VeiculoPessoal):
        return f"veículo: {obj.descricao}"
    if isinstance(obj, CategoriaPessoal):
        return f"categoria: {obj.nome}"
    return f"nº {obj.id}"


def _veiculo_id(obj: Any) -> int | None:
    if isinstance(obj, Veiculo):
        return obj.id
    return getattr(obj, "veiculo_id", None)


def _colunas(obj: Any) -> list[str]:
    return [a.key for a in sa_inspect(obj).mapper.column_attrs]


def _retrato(obj: Any) -> dict:
    dados = {}
    for chave in _colunas(obj):
        if _ignorar(obj, chave) or chave in SECRETOS or chave == "id":
            continue
        valor = _mascarar(obj, chave, getattr(obj, chave))
        if valor is not None:
            dados[chave] = _json(valor)
    return dados


def _diferencas(obj: Any) -> dict:
    estado = sa_inspect(obj)
    dif = {}
    for chave in _colunas(obj):
        if _ignorar(obj, chave):
            continue
        hist = estado.attrs[chave].history
        if not hist.has_changes():
            continue
        if chave in SECRETOS:
            dif["senha"] = {"de": "•••", "para": "(alterada)"}
            continue
        antes = hist.deleted[0] if hist.deleted else None
        depois = hist.added[0] if hist.added else None
        if antes != depois:
            antes, depois = _mascarar(obj, chave, antes), _mascarar(obj, chave, depois)
            dif[chave] = {"de": _json(antes), "para": _json(depois)}
    return dif


def _linha(session: Session, acao: str, obj: Any, alteracoes: dict | None) -> dict:
    usuario: Usuario | None = session.info.get("usuario")
    return {
        "usuario_id": usuario.id if usuario else None,
        "usuario_nome": usuario.nome if usuario else None,
        "acao": acao,
        "entidade": ENTIDADES[type(obj)],
        "entidade_id": obj.id,
        "veiculo_id": _veiculo_id(obj),
        "resumo": _rotulo(obj)[:300],
        "alteracoes": alteracoes or None,
    }


def _linha_pessoal(acao: str, obj: Any, alteracoes: dict | None) -> dict:
    return {
        "usuario_id": obj.usuario_id,  # a dona do registro (só ela vê este histórico)
        "acao": acao,
        "entidade": PESSOAIS[type(obj)],
        "entidade_id": obj.id,
        "resumo": _rotulo(obj)[:300],
        "alteracoes": alteracoes or None,
    }


def _apos_flush(session: Session, _contexto: Any) -> None:
    linhas: list[dict] = []
    pessoais: list[dict] = []

    # As categorias padrão que o sistema cria na primeira visita não enchem o histórico pessoal.
    silencio = session.info.get("historico_pessoal_silencioso", False)

    def anotar(acao: str, obj: Any, alteracoes: dict | None) -> None:
        if type(obj) in ENTIDADES:
            linhas.append(_linha(session, acao, obj, alteracoes))
        elif type(obj) in PESSOAIS and not silencio:
            pessoais.append(_linha_pessoal(acao, obj, alteracoes))

    for obj in session.new:
        if type(obj) in ENTIDADES or type(obj) in PESSOAIS:
            anotar("criou", obj, _retrato(obj))
    for obj in session.dirty:
        if (type(obj) in ENTIDADES or type(obj) in PESSOAIS) and session.is_modified(obj):
            dif = _diferencas(obj)
            if dif:
                anotar("alterou", obj, dif)
    for obj in session.deleted:
        if type(obj) in ENTIDADES or type(obj) in PESSOAIS:
            anotar("excluiu", obj, _retrato(obj))
    if linhas:
        session.connection().execute(insert(AuditLog.__table__), linhas)
    if pessoais:
        session.connection().execute(insert(HistoricoPessoal.__table__), pessoais)


def registrar_evento(
    session: Session,
    acao: str,
    entidade: str,
    *,
    usuario: Usuario | None = None,
    entidade_id: int | None = None,
    veiculo_id: int | None = None,
    resumo: str | None = None,
    alteracoes: dict | None = None,
) -> None:
    """Registra um evento que não é mudança de tabela (login, saída, tentativa bloqueada)."""
    usuario = usuario or session.info.get("usuario")
    session.connection().execute(
        insert(AuditLog.__table__),
        [
            {
                "usuario_id": usuario.id if usuario else None,
                "usuario_nome": usuario.nome if usuario else None,
                "acao": acao,
                "entidade": entidade,
                "entidade_id": entidade_id,
                "veiculo_id": veiculo_id,
                "resumo": resumo[:300] if resumo else None,
                "alteracoes": alteracoes,
            }
        ],
    )


def instalar(fabrica_sessao: Any) -> None:
    if not event.contains(fabrica_sessao, "after_flush", _apos_flush):
        event.listen(fabrica_sessao, "after_flush", _apos_flush)


# ---------- Consultas (fichas abertas e mensagens ao assistente) ----------
# Só dos perfis em `permissoes.RASTREAR_CONSULTAS` (o vendedor; pedido da loja, 07/12/2026).
# Vão para o Histórico como entidade "consulta"; o resumo já diz o que foi.

_INTERVALO_CONSULTA = timedelta(minutes=10)
_CPF_CNPJ = re.compile(r"\d{3}\.?\d{3}\.?\d{3}-?\d{2}|\d{2}\.?\d{3}\.?\d{3}/?\d{4}-?\d{2}")


def rastreia_consultas(usuario: Usuario) -> bool:
    from app.permissoes import RASTREAR_CONSULTAS

    return usuario.perfil in RASTREAR_CONSULTAS


def registrar_consulta(
    session: Session,
    usuario: Usuario,
    acao: str,
    resumo: str,
    *,
    entidade_id: int | None = None,
    repetir: bool = False,
) -> None:
    """Registra e grava (commit) uma consulta de quem é rastreado. A mesma ficha aberta de
    novo em menos de 10 minutos (a tela recarrega sozinha) não repete o registro."""
    if not rastreia_consultas(usuario):
        return
    resumo = _CPF_CNPJ.sub("•••", resumo)[:300]
    if not repetir:
        recente = session.scalar(
            select(AuditLog.id)
            .where(
                AuditLog.usuario_id == usuario.id,
                AuditLog.entidade == "consulta",
                AuditLog.acao == acao,
                AuditLog.resumo == resumo,
                AuditLog.criado_em >= datetime.now(UTC) - _INTERVALO_CONSULTA,
            )
            .limit(1)
        )
        if recente is not None:
            return
    registrar_evento(
        session, acao, "consulta", usuario=usuario, entidade_id=entidade_id, resumo=resumo
    )
    session.commit()
