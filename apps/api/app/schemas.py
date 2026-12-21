import enum
import re
import unicodedata
from datetime import date, datetime, time
from decimal import Decimal
from typing import Annotated, Any, Literal, Self

from pydantic import (
    AfterValidator,
    BaseModel,
    BeforeValidator,
    ConfigDict,
    EmailStr,
    Field,
    StrictBool,
    StringConstraints,
    model_validator,
)

from app import validacao
from app.models import (
    AcaoEtapa,
    DecisaoEstoqueBndv,
    FormaDespesa,
    FormaDevolucao,
    FormaPagamento,
    ItemVeiculoPessoal,
    MeioPagamento,
    OrigemInteressado,
    OrigemModelo,
    Perfil,
    RegraComissao,
    Semaforo,
    Situacao,
    SituacaoDebito,
    SituacaoGravame,
    SituacaoInteressado,
    SituacaoParcela,
    StatusAcordo,
    StatusCobranca,
    StatusComissao,
    StatusVenda,
    TipoCusto,
    TipoDebito,
    TipoDocumento,
    TipoPagamento,
    TipoPessoal,
    TipoVeiculo,
    TipoVeiculoPessoal,
)


def _vazio_para_none(fn):
    def _aplicar(valor: str | None) -> str | None:
        if valor is None or not valor.strip():
            return None
        return fn(valor)

    return _aplicar


Texto = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]
Valor = Annotated[Decimal, Field(ge=0, max_digits=12, decimal_places=2)]
ValorPositivo = Annotated[Decimal, Field(gt=0, max_digits=12, decimal_places=2)]
Placa = Annotated[str | None, AfterValidator(_vazio_para_none(validacao.normalizar_placa))]
Chassi = Annotated[str | None, AfterValidator(_vazio_para_none(validacao.normalizar_chassi))]
Renavam = Annotated[str | None, AfterValidator(_vazio_para_none(validacao.normalizar_renavam))]
Telefone = Annotated[str | None, AfterValidator(_vazio_para_none(validacao.normalizar_telefone))]
CpfCnpj = Annotated[str | None, AfterValidator(_vazio_para_none(validacao.normalizar_cpf_cnpj))]
Cep = Annotated[str | None, AfterValidator(_vazio_para_none(validacao.normalizar_cep))]
Uf = Annotated[str | None, AfterValidator(_vazio_para_none(validacao.normalizar_uf))]
TextoOpcional = Annotated[str | None, AfterValidator(_vazio_para_none(str.strip))]
Senha = Annotated[str, StringConstraints(min_length=8, max_length=128)]


class Modelo(BaseModel):
    model_config = ConfigDict(from_attributes=True)


# ---------- Auth / usuários ----------


class Credenciais(BaseModel):
    email: str
    senha: str


class TrocaSenha(BaseModel):
    senha_atual: str
    nova_senha: Senha


class UsuarioOut(Modelo):
    id: int
    nome: str
    email: str
    perfil: Perfil
    ativo: bool
    acesso_aportes: bool
    acesso_area_pessoal: bool = False  # Minha área liberada pelo dono
    # Histórico do Asaas e vendas importadas (por enquanto só a conta de TI)
    acesso_historico_asaas: bool = False
    comissao_regra: RegraComissao | None
    comissao_valor: Decimal | None
    # --- Segurança ---
    dois_fatores_ativo: bool = False


class EuOut(UsuarioOut):
    permissoes: list[str]
    dados_demo: bool
    ia_ligada: bool  # o assistente responde perguntas sobre vendas, estoque e financeiro
    voz_ligada: bool = False  # dá para falar com o assistente (transcrição no Groq)
    # --- Segurança: duas etapas ---
    dois_fatores_exigido: bool = False  # o dono exige para o perfil desta pessoa
    # exigido e esta sessão não passou pelas duas etapas: só "Minha conta" funciona
    dois_fatores_pendente: bool = False
    codigos_recuperacao_restantes: int | None = None  # None = duas etapas desligadas


class _RegraComissaoMixin(BaseModel):
    @model_validator(mode="after")
    def _conferir_comissao(self) -> Self:
        regra = getattr(self, "comissao_regra", None)
        valor = getattr(self, "comissao_valor", None)
        if regra is not None:
            if valor is None:
                raise ValueError("Informe o valor da regra de comissão.")
            if regra != RegraComissao.valor_fixo and valor > 100:
                raise ValueError("O percentual de comissão não pode passar de 100%.")
        return self


class ComissaoDefinir(BaseModel):
    """Comissão de uma venda: a regra e o valor (percentual ou R$) valem só para ela."""

    regra: RegraComissao
    valor: Valor

    @model_validator(mode="after")
    def _conferir(self) -> Self:
        if self.regra != RegraComissao.valor_fixo and self.valor > 100:
            raise ValueError("O percentual de comissão não pode passar de 100%.")
        return self


class VendedorDaVenda(BaseModel):
    """Trocar o vendedor e/ou a comissão de uma venda registrada. `comissao` nula = sem
    comissão nesta venda."""

    vendedor_id: int
    comissao: ComissaoDefinir | None


class ComissaoPagar(BaseModel):
    data: date | None = None  # padrão: hoje


AcertoForma = Literal["devolvida", "descontada", "mantida"]


class ComissaoAcerto(BaseModel):
    """Comissão paga de venda cancelada: o que se fez com o dinheiro."""

    forma: AcertoForma
    obs: str | None = Field(None, max_length=300)

    @model_validator(mode="after")
    def _limpar(self) -> Self:
        self.obs = (self.obs or "").strip() or None
        return self


class VendedorOpcao(BaseModel):
    """Para escolher o vendedor. A regra de comissão dele só vem para quem define comissão."""

    id: int
    nome: str
    comissao_regra: RegraComissao | None = None
    comissao_valor: Decimal | None = None


class UsuarioCriar(_RegraComissaoMixin):
    nome: Texto
    email: EmailStr
    senha: Senha
    perfil: Perfil
    acesso_aportes: bool = False
    acesso_area_pessoal: bool | None = None  # vazio: liberada para dono, fechada para os outros
    acesso_historico_asaas: bool = False
    comissao_regra: RegraComissao | None = None
    comissao_valor: Valor | None = None


class UsuarioAtualizar(_RegraComissaoMixin):
    nome: Texto | None = None
    email: EmailStr | None = None
    perfil: Perfil | None = None
    ativo: bool | None = None
    acesso_aportes: bool | None = None
    acesso_area_pessoal: bool | None = None
    acesso_historico_asaas: bool | None = None
    comissao_regra: RegraComissao | None = None
    comissao_valor: Valor | None = None


class NovaSenha(BaseModel):
    nova_senha: Senha


class PessoaRef(Modelo):
    id: int
    nome: str


# ---------- Estoque ----------

# ---- FIPE no veículo: código "811080-8", chave da consulta "moto:80:11239:2025-1"
FipeCodigo = Annotated[str | None, StringConstraints(strip_whitespace=True, pattern=r"^\d{6}-\d$")]
FipeChave = Annotated[
    str | None,
    StringConstraints(
        strip_whitespace=True, pattern=r"^(moto|carro):\d{1,7}:\d{1,7}:\d{4,5}-\d{1,2}$"
    ),
]
TextoFipe = Annotated[str | None, StringConstraints(strip_whitespace=True, max_length=200)]

SITUACOES_MANUAIS_ESTOQUE = {
    Situacao.compra,
    Situacao.documentacao,
    Situacao.preparacao,
    Situacao.a_venda,
}


# Sem foto, o que aparece: as silhuetas são as mesmas da web (`components/site/ilustracao/arte.ts`).
IlustracaoEscolha = Literal[
    "automatica",
    "nenhuma",
    "moto-street",
    "moto-cub",
    "moto-scooter",
    "moto-trail",
    "moto-esportiva",
    "moto-custom",
    "carro-hatch",
    "carro-sedan",
    "carro-suv",
    "carro-picape",
]


class VeiculoCriar(BaseModel):
    tipo: TipoVeiculo
    marca: Texto
    modelo: Texto
    ano_fabricacao: int | None = Field(None, ge=1950, le=2100)
    ano_modelo: int | None = Field(None, ge=1950, le=2100)
    cor: TextoOpcional = None
    km: int | None = Field(None, ge=0, le=9_999_999)
    placa: Placa = None
    chassi: Chassi = None
    renavam: Renavam = None
    # vazio = a informar: o veículo pode ir "à venda" (site sem preço), mas não é vendido sem ele
    valor_compra: Valor | None = None
    data_compra: date | None = None
    preco_venda: ValorPositivo | None = None
    mostrar_preco: bool = False
    ilustracao_escolha: IlustracaoEscolha = "automatica"
    situacao: Situacao = Situacao.compra
    observacoes: TextoOpcional = None
    # ---- Avaliação FIPE (opcional; ver FipeDoVeiculo)
    fipe_codigo: FipeCodigo = None
    fipe_valor: ValorPositivo | None = None
    fipe_referencia: TextoFipe = None
    fipe_descricao: TextoFipe = None
    fipe_chave: FipeChave = None


class VeiculoAtualizar(BaseModel):
    tipo: TipoVeiculo | None = None
    marca: Texto | None = None
    modelo: Texto | None = None
    ano_fabricacao: int | None = Field(None, ge=1950, le=2100)
    ano_modelo: int | None = Field(None, ge=1950, le=2100)
    cor: TextoOpcional = None
    km: int | None = Field(None, ge=0, le=9_999_999)
    placa: Placa = None
    chassi: Chassi = None
    renavam: Renavam = None
    valor_compra: Valor | None = None
    data_compra: date | None = None
    preco_venda: ValorPositivo | None = None
    mostrar_preco: bool | None = None
    ilustracao_escolha: IlustracaoEscolha | None = None
    situacao: Situacao | None = None
    observacoes: TextoOpcional = None
    # ---- Avaliação FIPE (todos nulos = tira a avaliação)
    fipe_codigo: FipeCodigo = None
    fipe_valor: ValorPositivo | None = None
    fipe_referencia: TextoFipe = None
    fipe_descricao: TextoFipe = None
    fipe_chave: FipeChave = None


class CustoCriar(BaseModel):
    tipo: TipoCusto
    descricao: Texto = Field(max_length=200)
    valor: ValorPositivo
    data: date | None = None


class CustoOut(Modelo):
    id: int
    tipo: TipoCusto
    descricao: str
    valor: Decimal
    data: date


class FotoOut(BaseModel):
    id: int
    url: str
    miniatura_url: str


class VendaDoVeiculo(BaseModel):
    id: int
    data_venda: date
    valor: Decimal
    forma: FormaPagamento
    cliente: PessoaRef
    vendedor: PessoaRef
    lucro: Decimal | None = None
    imposto: Decimal | None = None
    lucro_liquido: Decimal | None = None
    # comissoes.ver_todas ou a própria venda; `comissao_visivel` falso = não pode ver (não é
    # "sem comissão")
    comissao: "ComissaoResumo | None" = None
    comissao_visivel: bool = False
    importada: bool = False  # carnê de antes do sistema, importado do Asaas


class VeiculoOut(BaseModel):
    id: int
    tipo: TipoVeiculo
    marca: str
    modelo: str
    descricao: str
    ano_fabricacao: int | None
    ano_modelo: int | None
    cor: str | None
    km: int | None
    placa: str | None
    preco_venda: Decimal | None
    situacao: Situacao
    situacao_desde: datetime
    dias_na_situacao: int
    foto_capa: str | None
    # desenho do veículo (aparece enquanto não há foto)
    ilustracao_url: str | None = None
    ilustracao_escolha: str = "automatica"
    # Tem laudo de procedência que vale (a mesma regra do site). Sem ele, o veículo à venda
    # aparece no site sem laudo: a tela avisa, mas não impede.
    laudo_valido: bool
    # O site mostra o preço deste veículo (escolha por veículo; padrão: não)
    mostrar_preco: bool = False
    # Valor de compra ainda não informado (todos os perfis veem o aviso, não o valor)
    falta_valor_compra: bool = False
    # Só para quem tem a permissão custos.ver
    valor_compra: Decimal | None = None
    total_custos: Decimal | None = None
    custo_total: Decimal | None = None
    lucro_previsto: Decimal | None = None
    # Veículo de venda importada do Asaas (fora do estoque; existe só para a venda)
    importado: bool = False


class VeiculoDetalhe(VeiculoOut):
    # custos.ver: imposto estimado se vender pelo preço anunciado, com a alíquota de hoje
    imposto_previsto: Decimal | None = None
    chassi: str | None
    renavam: str | None
    data_compra: date | None
    observacoes: str | None
    fotos: list[FotoOut]
    custos: list[CustoOut] | None = None
    venda: VendaDoVeiculo | None = None
    # Venda nova: o veículo entrou no estoque na troca desta venda
    troca_da_venda: int | None = None
    # Só para quem exclui veículo (dono): vendas canceladas que sairiam junto na exclusão e o
    # motivo de não poder excluir (carnê no Asaas, comissão paga, venda ativa)
    vendas_canceladas: int = 0
    exclusao_bloqueada: str | None = None
    # ---- Avaliação FIPE guardada no veículo (referência pública: vê quem vê o estoque)
    fipe_codigo: str | None = None
    fipe_valor: Decimal | None = None
    fipe_referencia: str | None = None
    fipe_descricao: str | None = None
    fipe_chave: str | None = None


# ---------- Clientes ----------


class _EnderecoCliente(BaseModel):
    """Venda nova: endereço do comprador em campos (contrato, Asaas, notificação)."""

    cep: Cep = None
    logradouro: TextoOpcional = Field(None, max_length=160)
    numero: TextoOpcional = Field(None, max_length=20)
    complemento: TextoOpcional = Field(None, max_length=80)
    bairro: TextoOpcional = Field(None, max_length=80)
    cidade: TextoOpcional = Field(None, max_length=80)
    uf: Uf = None


class ClienteCriar(_EnderecoCliente):
    nome: Texto = Field(max_length=160)
    cpf_cnpj: CpfCnpj = None
    telefone: Telefone = None
    email: EmailStr | None = None
    endereco: TextoOpcional = Field(None, max_length=255)


class ClienteAtualizar(_EnderecoCliente):
    nome: Texto | None = Field(None, max_length=160)
    cpf_cnpj: CpfCnpj = None
    telefone: Telefone = None
    email: EmailStr | None = None
    endereco: TextoOpcional = Field(None, max_length=255)
    rg: TextoOpcional = Field(None, max_length=20)
    data_nascimento: date | None = None
    telefone2: Telefone = None
    como_conheceu: TextoOpcional = Field(None, max_length=60)


class ClienteOut(Modelo):
    id: int
    nome: str
    cpf_cnpj: str | None
    telefone: str | None
    email: str | None
    endereco: str | None
    # Venda nova: endereço em campos e o texto pronto ("Rua X, 120 — Centro, Teresina/PI")
    cep: str | None = None
    logradouro: str | None = None
    numero: str | None = None
    complemento: str | None = None
    bairro: str | None = None
    cidade: str | None = None
    uf: str | None = None
    endereco_completo: str | None = None
    cobranca_optout: bool  # pediu para não receber cobrança automática
    # do cadastro do BNDV (ou digitados na tela)
    rg: str | None = None
    data_nascimento: date | None = None
    telefone2: str | None = None
    como_conheceu: str | None = None


# ---------- Vendas / comissões ----------


# ---------- Venda nova: partes do pagamento (regras em app/venda_pagamentos.py)


class TrocaCriar(BaseModel):
    """Veículo que o cliente deu na troca. Vira veículo no estoque (etapa Compra)."""

    tipo: TipoVeiculo
    marca: Texto = Field(max_length=60)
    modelo: Texto = Field(max_length=120)
    ano_fabricacao: int | None = Field(None, ge=1950, le=2100)
    ano_modelo: int | None = Field(None, ge=1950, le=2100)
    cor: TextoOpcional = Field(None, max_length=40)
    km: int | None = Field(None, ge=0, le=9_999_999)
    placa: Placa = None
    chassi: Chassi = None
    renavam: Renavam = None
    # Avaliação pela tabela FIPE (opcional): vai para o veículo que entra no estoque
    fipe_codigo: FipeCodigo = None
    fipe_valor: ValorPositivo | None = None
    fipe_referencia: TextoFipe = None
    fipe_descricao: TextoFipe = None
    fipe_chave: FipeChave = None


class PagamentoCriar(BaseModel):
    """Uma parte do pagamento. `valor` é quanto ela cobre do valor da venda."""

    tipo: TipoPagamento
    valor: ValorPositivo
    # entrada
    meio: MeioPagamento | None = None
    recebido_em: date | None = None  # padrão: a data da venda
    # troca
    troca: TrocaCriar | None = None
    # financiamento (banco) e parcelado na loja
    banco: TextoOpcional = Field(None, max_length=80)
    contrato: TextoOpcional = Field(None, max_length=60)
    numero_parcelas: int | None = Field(None, ge=1, le=120)
    valor_parcela: ValorPositivo | None = None  # parcelado: vazio = calculado (Tabela Price)
    primeiro_vencimento: date | None = None  # parcelado: vazio = data da venda + 30 dias
    observacao: TextoOpcional = Field(None, max_length=300)

    @model_validator(mode="after")
    def _conferir(self) -> Self:
        t = self.tipo
        if t != TipoPagamento.entrada and (self.meio or self.recebido_em):
            raise ValueError("Meio de pagamento e data de recebimento são só da entrada.")
        if (t == TipoPagamento.troca) != (self.troca is not None):
            raise ValueError("Na troca, informe o veículo recebido (e só na troca).")
        if t in (TipoPagamento.entrada, TipoPagamento.troca) and (
            self.banco or self.contrato or self.numero_parcelas or self.valor_parcela
        ):
            raise ValueError("Banco, contrato e parcelas são do financiamento ou do parcelado.")
        if t == TipoPagamento.financiamento and not self.banco:
            raise ValueError("No financiamento, informe o banco ou a financeira.")
        if t == TipoPagamento.parcelado_loja:
            if not self.numero_parcelas:
                raise ValueError("No parcelado na loja, informe o número de parcelas.")
            if self.banco or self.contrato:
                raise ValueError("Banco e contrato são do financiamento pelo banco.")
        elif self.primeiro_vencimento and t != TipoPagamento.financiamento:
            raise ValueError("Vencimento é só do parcelado ou do financiamento.")
        return self


class VendaCriar(BaseModel):
    veiculo_id: int
    cliente_id: int | None = None
    cliente_novo: ClienteCriar | None = None
    # Cliente escolhido: completa o que faltava no cadastro (CPF, endereço…), sem trocar o resto
    cliente_completar: ClienteAtualizar | None = None
    vendedor_id: int | None = None  # padrão: quem está registrando
    # Comissão desta venda (só quem tem `comissoes.definir`). Sem o campo, vale a regra do
    # vendedor; com o campo nulo, a venda fica sem comissão.
    comissao: ComissaoDefinir | None = None
    valor: ValorPositivo
    data_venda: date | None = None  # padrão: hoje
    observacoes: TextoOpcional = None
    # Venda nova: as partes que somam o valor. Sem elas (assistente e chamadas antigas), as
    # partes saem da forma abaixo (`venda_pagamentos.partes_da_forma`).
    pagamentos: list[PagamentoCriar] | None = Field(None, min_length=1, max_length=12)
    # Forma antiga (um campo por forma); com `pagamentos`, fica vazia (a forma é calculada).
    forma: FormaPagamento | None = None
    banco: TextoOpcional = None
    entrada: Valor | None = None
    numero_parcelas: int | None = Field(None, ge=1, le=120)
    valor_parcela: ValorPositivo | None = None
    primeiro_vencimento: date | None = None

    @model_validator(mode="after")
    def _conferir(self) -> Self:
        if (self.cliente_id is None) == (self.cliente_novo is None):
            raise ValueError("Informe o comprador: escolha um cliente ou cadastre um novo.")
        legados = (
            self.banco,
            self.entrada,
            self.numero_parcelas,
            self.valor_parcela,
            self.primeiro_vencimento,
        )
        if self.pagamentos is not None:
            if self.forma is not None or any(c is not None for c in legados):
                raise ValueError(
                    "Informe as partes do pagamento ou a forma de pagamento, não os dois."
                )
            return self
        if self.forma is None:
            raise ValueError("Informe a forma de pagamento.")
        if self.entrada is not None and self.entrada > self.valor:
            raise ValueError("A entrada não pode ser maior que o valor da venda.")
        if self.forma == FormaPagamento.parcelado_loja:
            if not (self.numero_parcelas and self.valor_parcela and self.primeiro_vencimento):
                raise ValueError(
                    "No parcelado na loja, informe número de parcelas, valor da parcela "
                    "e primeiro vencimento."
                )
        else:
            if self.numero_parcelas or self.valor_parcela or self.primeiro_vencimento:
                raise ValueError("Parcelas só se aplicam ao parcelado na loja.")
        if self.forma == FormaPagamento.a_vista and self.entrada:
            raise ValueError("Venda à vista não tem entrada.")
        if self.forma == FormaPagamento.financiado_banco and self.entrada == self.valor:
            raise ValueError("No financiamento, a entrada precisa ser menor que o valor.")
        return self


class PagamentoPrevia(BaseModel):
    tipo: TipoPagamento
    valor: Decimal
    descricao: str
    numero_parcelas: int | None
    valor_parcela: Decimal | None  # parcelado: a calculada (Tabela Price) ou a digitada
    total_parcelado: Decimal | None
    primeiro_vencimento: date | None
    taxa_mes: Decimal | None


class VendaPrevia(BaseModel):
    """Resumo antes de confirmar (nada gravado)."""

    comprador: str
    veiculo: str
    vendedor: str
    data_venda: date
    valor: Decimal
    preco_anunciado: Decimal | None
    forma: FormaPagamento
    pagamentos: list[PagamentoPrevia]
    # custos.ver
    lucro: Decimal | None = None
    imposto: Decimal | None = None
    lucro_liquido: Decimal | None = None
    # comissões de todos ou a própria
    comissao: Decimal | None = None
    acontece: list[str]  # o que a confirmação vai fazer (carnê, estoque, prazos, documentos)
    avisos: list[str]


class DevolucaoEditar(BaseModel):
    """Dados da devolução (termo de devolução). Todos opcionais: o que faltar sai no termo
    como linha para preencher à mão. No PUT, o corpo inteiro substitui o que estava."""

    data_devolucao: date | None = None
    hora_devolucao: time | None = None  # horário da loja
    km_devolucao: int | None = Field(None, ge=0, le=2_000_000)
    valor_devolvido: Valor | None = None
    forma_devolucao: FormaDevolucao | None = None
    valor_retido: Valor | None = None
    motivo_retencao: TextoOpcional = Field(None, max_length=300)
    observacoes: TextoOpcional = Field(None, max_length=2000)
    # venda financiada: como fica o financiamento (quem quita com o banco, baixa do gravame)
    financiamento_situacao: TextoOpcional = Field(None, max_length=300)
    # devolvido + retido diferente do que o comprador pagou: só grava com a confirmação de
    # quem preenche (a tela mostra a conta). Não é guardado.
    confirmar_diferenca: bool = False

    @model_validator(mode="after")
    def _conferir(self) -> Self:
        if self.valor_retido and not self.motivo_retencao:
            raise ValueError("Informe o motivo da retenção do valor retido.")
        return self


class DevolucaoOut(BaseModel):
    data_devolucao: date | None
    hora_devolucao: time | None = None
    km_devolucao: int | None
    valor_devolvido: Decimal | None
    forma_devolucao: FormaDevolucao | None
    valor_retido: Decimal | None
    motivo_retencao: str | None
    observacoes: str | None
    financiamento_situacao: str | None = None
    atualizado_em: datetime


class VendaCancelar(BaseModel):
    motivo: Texto = Field(max_length=300)
    # Opcional: dados da devolução já no ato (dá para preencher ou corrigir depois)
    devolucao: DevolucaoEditar | None = None


class EntregaEditar(BaseModel):
    """Entrega do veículo (termo de responsabilidade). `entregue_em` com fuso (ISO 8601); sem
    fuso, vale o horário da loja."""

    entregue_em: datetime | None = None
    km_entrega: int | None = Field(None, ge=0, le=2_000_000)


class ComissaoResumo(BaseModel):
    id: int
    valor: Decimal
    status: StatusComissao
    regra: RegraComissao
    regra_valor: Decimal
    paga_em: datetime | None = None


class VeiculoRef(BaseModel):
    id: int
    descricao: str
    tipo: TipoVeiculo
    placa: str | None


class TrocaOut(BaseModel):
    tipo: TipoVeiculo
    marca: str
    modelo: str
    ano_fabricacao: int | None = None
    ano_modelo: int | None = None
    cor: str | None = None
    km: int | None = None
    placa: str | None = None
    chassi: str | None = None
    renavam: str | None = None
    fipe_valor: Decimal | None = None
    fipe_referencia: str | None = None
    descricao: str  # "Honda Biz 125 2019/2019, prata, placa ABC-1D23, 25.000 km"


class PagamentoOut(BaseModel):
    id: int
    tipo: TipoPagamento
    valor: Decimal
    meio: MeioPagamento | None
    recebido_em: date | None
    troca: TrocaOut | None
    veiculo_troca_id: int | None  # o veículo que entrou no estoque (None se já saiu)
    banco: str | None
    contrato: str | None
    numero_parcelas: int | None
    valor_parcela: Decimal | None
    primeiro_vencimento: date | None
    taxa_mes: Decimal | None
    total_parcelado: Decimal | None  # nº de parcelas × valor da parcela
    observacao: str | None
    descricao: str  # "Entrada (Pix)", "Troca: Honda Biz 125…", "Parcelado na loja: 10× …"


class VendaOut(BaseModel):
    id: int
    # Venda importada do Asaas (carnê de antes do sistema): só cobrança; sem lucro, comissão,
    # documentos nem cancelamento pelo sistema
    importada: bool = False
    data_venda: date
    valor: Decimal
    preco_anunciado: Decimal | None = None
    pagamentos: list[PagamentoOut] = Field(default_factory=list)
    forma: FormaPagamento
    status: StatusVenda
    veiculo: VeiculoRef
    cliente: ClienteOut
    vendedor: PessoaRef
    banco: str | None
    entrada: Decimal | None
    numero_parcelas: int | None
    valor_parcela: Decimal | None
    primeiro_vencimento: date | None
    observacoes: str | None
    motivo_cancelamento: str | None
    cancelada_em: datetime | None
    # custos.ver
    valor_compra: Decimal | None = None
    total_custos: Decimal | None = None
    lucro: Decimal | None = None
    imposto_aliquota: Decimal | None = None
    imposto: Decimal | None = None
    lucro_liquido: Decimal | None = None
    # comissoes.ver_todas ou a própria
    comissao: ComissaoResumo | None = None
    # parcelado na loja: situação do carnê no Asaas
    cobranca: "CobrancaResumo | None" = None
    # entrega do veículo (termo de responsabilidade)
    entregue_em: datetime | None = None
    km_entrega: int | None = None
    # venda cancelada: dados da devolução (termo de devolução), se já informados
    devolucao: DevolucaoOut | None = None
    # quanto o comprador pagou à loja em dinheiro (entradas e parcelas pagas): a referência
    # para preencher a devolução
    valor_pago: Decimal | None = None
    # a loja dá garantia contratual (Configurações → Venda)? Sem ela, não há termo de garantia
    tem_garantia: bool = True
    # aviso para a tela depois da ação (ex.: cobranças que ficaram no Asaas no cancelamento)
    aviso: str | None = None


class ComissaoOut(BaseModel):
    id: int
    valor: Decimal
    status: StatusComissao
    regra: RegraComissao
    regra_valor: Decimal
    paga_em: datetime | None
    vendedor: PessoaRef
    venda_id: int
    data_venda: date
    valor_venda: Decimal
    veiculo: str
    veiculo_id: int
    lucro: Decimal | None = None  # custos.ver (para a prévia ao ajustar a comissão)
    # Venda cancelada: a comissão a pagar vira "cancelada"; a já paga continua paga e pede o
    # acerto (devolvida, descontada ou mantida), registrado em POST /comissoes/{id}/acerto.
    venda_cancelada: bool = False
    cancelada_em: datetime | None = None
    motivo_cancelamento: str | None = None
    precisa_acerto: bool = False
    acerto_em: datetime | None = None
    acerto_forma: AcertoForma | None = None
    acerto_obs: str | None = None
    acerto_por: PessoaRef | None = None


class VendaSemComissao(BaseModel):
    """Venda ativa do mês sem comissão: em Comissões, quem define comissão pode lançar."""

    venda_id: int
    data_venda: date
    valor_venda: Decimal
    lucro: Decimal | None = None
    veiculo: str
    veiculo_id: int
    vendedor: PessoaRef


class ComissaoPorVendedor(BaseModel):
    vendedor: PessoaRef
    vendas: int
    total: Decimal
    pago: Decimal
    pendente: Decimal


class RelatorioComissoes(BaseModel):
    mes: str
    itens: list[ComissaoOut]
    por_vendedor: list[ComissaoPorVendedor]
    total: Decimal
    pendente: Decimal
    vendas_sem_comissao: list[VendaSemComissao] = Field(default_factory=list)
    # Comissões pagas de vendas canceladas sem acerto registrado, de qualquer mês (aviso no topo).
    pendentes_acerto: list[ComissaoOut] = Field(default_factory=list)


# ---------- Aportes ----------


class AporteCriar(BaseModel):
    data: date | None = None
    valor: ValorPositivo
    descricao: Texto = Field(max_length=200)


class AporteOut(BaseModel):
    id: int
    data: date
    valor: Decimal
    descricao: str
    registrado_por: str | None


class AportesOut(BaseModel):
    itens: list[AporteOut]
    total: Decimal


# ---------- Histórico ----------


class EventoOut(Modelo):
    id: int
    usuario_id: int | None
    usuario_nome: str | None
    acao: str
    entidade: str
    entidade_id: int | None
    veiculo_id: int | None
    resumo: str | None
    alteracoes: dict | None
    criado_em: datetime


# ---------- Painel ----------


class NumerosPeriodo(BaseModel):
    vendas: int
    faturamento: Decimal
    lucro: Decimal
    imposto: Decimal  # estimado, sobre a margem de cada venda
    lucro_liquido: Decimal
    ticket_medio: Decimal | None


class MesPainel(BaseModel):
    mes: str  # AAAA-MM
    total: NumerosPeriodo
    moto: NumerosPeriodo
    carro: NumerosPeriodo


class EstoquePainel(BaseModel):
    por_situacao: dict[str, int]
    em_estoque: int
    capital_investido: Decimal
    potencial_venda: Decimal


class VeiculoParado(BaseModel):
    id: int
    descricao: str
    situacao: Situacao
    dias: int


class PainelOut(BaseModel):
    hoje: date
    mes_atual: MesPainel
    meses: list[MesPainel]
    estoque: EstoquePainel
    parados: list[VeiculoParado]
    dias_parado_alerta: int
    comissoes_mes: list[ComissaoPorVendedor]


class MesVendasHistorico(BaseModel):
    mes: str  # AAAA-MM
    bndv: int  # vendidos no BNDV (sistema anterior), pela data da venda
    sistema: int  # vendas ativas registradas no sistema (sem as importadas do Asaas)


class PainelHistorico(BaseModel):
    """Antes do sistema, no painel: só quantidades (o BNDV não trouxe valores). Fica separado do
    faturamento e do lucro, que continuam só com as vendas do sistema."""

    bndv_total: int
    bndv_primeira: date | None
    bndv_ultima: date | None
    bndv_12_meses: int
    sistema_total: int = 0  # vendas registradas no sistema (ativas)
    clientes: int  # cadastrados no sistema (inclusive os que vieram do BNDV)
    meses: list[MesVendasHistorico]  # os 12 meses até o atual


# ---------- Configurações da loja ----------


class ConfiguracaoOut(BaseModel):
    imposto_margem_aliquota: Decimal


class ConfiguracaoEditar(BaseModel):
    imposto_margem_aliquota: Annotated[Decimal, Field(ge=0, le=100, decimal_places=2)]


# ---------- Procedência ----------


class ConsultaPlaca(BaseModel):
    placa: Annotated[str, AfterValidator(validacao.normalizar_placa)]


class ItemLaudo(BaseModel):
    chave: str
    titulo: str
    situacao: str  # ok | atencao | alerta
    detalhe: str


class MarcoHistorico(BaseModel):
    """Um ponto da linha do tempo do veículo."""

    quando: str  # "2021" ou "10/11/2026"
    titulo: str
    detalhe: str | None = None


class LaudoOut(BaseModel):
    id: int
    placa: str
    semaforo: Semaforo
    ilustrativo: bool
    provedor: str
    criado_em: datetime
    consultado_por: str | None
    veiculo_id: int | None
    veiculo_descricao: str | None
    dados_veiculo: dict
    itens: list[ItemLaudo]
    historico: list[MarcoHistorico]


class SituacaoProcedencia(BaseModel):
    disponivel: bool
    ilustrativo: bool


# ---------- Site público ----------


class VeiculoPublico(BaseModel):
    id: int
    tipo: TipoVeiculo
    marca: str
    modelo: str
    ano_fabricacao: int | None
    ano_modelo: int | None
    cor: str | None
    km: int | None
    # Preço só quando a loja escolheu mostrar neste veículo (`mostrar_preco`); sem isso, None e
    # o site diz "Quer saber mais?" (decisão da loja, 03/12/2026).
    preco: Decimal | None = None
    # A placa completa não é publicada (evita clonagem): só o início e o final.
    placa_mascarada: str | None
    fotos: list[FotoOut]
    # desenho do veículo, para quando ainda não há foto (a foto passa na frente); só vem com a
    # escolha "automatica"
    ilustracao_url: str | None = None
    # "automatica" (desenho enviado ou silhueta pelo modelo), uma silhueta, ou "nenhuma"
    ilustracao_escolha: str = "automatica"
    dias_na_loja: int
    semaforo: Semaforo | None
    # Última mudança no anúncio (sitemap e versão da imagem de compartilhamento)
    atualizado_em: datetime


class CatalogoPublico(BaseModel):
    veiculos: list[VeiculoPublico]
    ilustrativo: bool


class ProcedenciaPublica(BaseModel):
    placa: str  # completa quando o visitante digitou; mascarada quando veio do anúncio
    veiculo: VeiculoPublico
    semaforo: Semaforo | None
    consultado_em: datetime | None
    ilustrativo: bool
    itens: list[ItemLaudo]
    historico: list[MarcoHistorico]


class TipoEventoSite(enum.StrEnum):
    """O que o site conta: visita à página do veículo e clique no WhatsApp, pela origem."""

    visualizacao = "visualizacao"
    whatsapp_cartao = "whatsapp_cartao"  # "Quero essa" no cartão da vitrine
    whatsapp_pagina = "whatsapp_pagina"  # "Quero essa" e botão flutuante na página do veículo
    whatsapp_proposta = "whatsapp_proposta"  # "Monte sua proposta" com o veículo escolhido


class EventoSite(BaseModel):
    """Corpo de POST /publico/eventos: só o tipo e o veículo. Qualquer outro campo é recusado."""

    model_config = ConfigDict(extra="forbid")

    tipo: TipoEventoSite
    veiculo_id: int = Field(ge=1, le=2_147_483_647)


# ---------- Procura no site (área da equipe) ----------


class NumerosProcura(BaseModel):
    visualizacoes: int
    cliques: int  # todos os cliques no WhatsApp
    cliques_cartao: int
    cliques_pagina: int
    cliques_proposta: int


class ProcuraVeiculo(BaseModel):
    dias: int  # tamanho da janela de `recente`
    recente: NumerosProcura
    total: NumerosProcura


class VeiculoProcurado(BaseModel):
    id: int
    descricao: str
    situacao: Situacao
    foto_capa: str | None
    visualizacoes: int
    cliques: int


class MaisProcurados(BaseModel):
    dias: int
    veiculos: list[VeiculoProcurado]


# ---------- Assistente (cadastro de veículo por mensagem) ----------


def _so_texto(valor: Any) -> Any:
    """Tira o que o banco recusa dentro de um texto (NUL, outros caracteres de controle e
    metade de emoji) e os espaços das pontas. A mensagem e o estado vêm do navegador e viram
    dado do veículo."""
    if not isinstance(valor, str):
        return valor
    limpo = (c for c in valor if c in "\n\t" or unicodedata.category(c) not in ("Cc", "Cs"))
    return "".join(limpo).strip()


TextoDoAssistente = Annotated[
    str | None, BeforeValidator(_so_texto), AfterValidator(_vazio_para_none(str.strip))
]


class AssistenteRascunho(BaseModel):
    """O que o assistente já entendeu: os campos do cadastro, com os mesmos limites, todos
    opcionais. Volta do navegador a cada mensagem, então os textos têm o tamanho das colunas."""

    tipo: TipoVeiculo | None = None
    marca: TextoDoAssistente = Field(None, max_length=60)
    modelo: TextoDoAssistente = Field(None, max_length=120)
    ano_fabricacao: int | None = Field(None, ge=1950, le=2100)
    ano_modelo: int | None = Field(None, ge=1950, le=2100)
    cor: TextoDoAssistente = Field(None, max_length=40)
    km: int | None = Field(None, ge=0, le=9_999_999)
    placa: Placa = None
    chassi: Chassi = None
    renavam: Renavam = None
    valor_compra: Valor | None = None
    preco_venda: ValorPositivo | None = None
    situacao: Situacao | None = None
    observacoes: TextoDoAssistente = Field(None, max_length=1000)  # cabe numa mensagem
    data_compra: date | None = None


class AssistenteVeiculoTroca(BaseModel):
    """Venda nova: veículo que o cliente deu na troca, lido da mensagem ("pegou uma Biz 125
    2019 placa ABC1D23 na troca avaliada em 8 mil")."""

    tipo: TipoVeiculo
    marca: TextoDoAssistente = Field(None, max_length=60)
    modelo: TextoDoAssistente = Field(None, max_length=120)
    ano_fabricacao: int | None = Field(None, ge=1950, le=2100)
    ano_modelo: int | None = Field(None, ge=1950, le=2100)
    cor: TextoDoAssistente = Field(None, max_length=40)
    km: int | None = Field(None, ge=0, le=9_999_999)
    placa: Placa = None
    chassi: Chassi = None
    valor: ValorPositivo


class AssistenteVendaRascunho(BaseModel):
    """Venda por mensagem: os campos da baixa de venda (`VendaCriar`), todos opcionais até a
    confirmação. Volta do navegador a cada mensagem e é conferida de novo antes de gravar."""

    veiculo_id: int | None = None
    comprador: TextoDoAssistente = Field(None, max_length=160)
    telefone: Telefone = None
    cpf_cnpj: CpfCnpj = None
    valor: ValorPositivo | None = None
    forma: FormaPagamento | None = None
    banco: TextoDoAssistente = Field(None, max_length=120)
    entrada: Valor | None = None
    numero_parcelas: int | None = Field(None, ge=1, le=120)
    valor_parcela: ValorPositivo | None = None
    primeiro_vencimento: date | None = None
    vendedor_id: int | None = None
    data_venda: date | None = None
    troca: AssistenteVeiculoTroca | None = None  # venda nova: veículo recebido na troca


CampoRemovivel = Literal[
    "preco_venda",
    "placa",
    "chassi",
    "renavam",
    "cor",
    "km",
    "ano_fabricacao",
    "ano_modelo",
    "observacoes",
    "data_compra",
]


class AssistenteEdicaoRascunho(BaseModel):
    """Alteração de um veículo do estoque por mensagem: o que muda e o que é apagado."""

    veiculo_id: int | None = None
    mudancas: AssistenteRascunho = Field(default_factory=AssistenteRascunho)
    remover: list[CampoRemovivel] = Field(default_factory=list, max_length=10)


# Perguntas e respostas da IA guardadas no estado, para perguntas de seguimento ("e em
# setembro?"). Só texto: os resultados das consultas ao banco não vão e voltam.
MAX_TROCAS_IA = 6
MAX_RESPOSTA_IA = 2000


class AssistenteTroca(BaseModel):
    pergunta: Annotated[str, BeforeValidator(_so_texto), Field(min_length=1, max_length=1000)]
    resposta: Annotated[
        str, BeforeValidator(_so_texto), Field(min_length=1, max_length=MAX_RESPOSTA_IA)
    ]


class AssistenteEstado(BaseModel):
    """Vai e volta a cada mensagem: o servidor não guarda a conversa."""

    rascunho: AssistenteRascunho = Field(default_factory=AssistenteRascunho)
    historico: list[AssistenteTroca] = Field(default_factory=list, max_length=MAX_TROCAS_IA)
    # campo que o assistente acabou de perguntar, ou "confirmacao"
    aguardando: (
        Literal[
            "tipo",
            "marca",
            "modelo",
            "valor_compra",
            "preco_venda",
            "placa",
            "chassi",
            "confirmacao",
            "data_compra",
            # venda e alteração por mensagem
            "veiculo",
            "comprador",
            "valor_venda",
            "forma",
            "vendedor",
            "numero_parcelas",
            "valor_parcela",
            "primeiro_vencimento",
            "data_venda",
            "mudanca",
            # venda nova: CPF/CNPJ do comprador (parcelado na loja)
            "cpf_cnpj",
        ]
        | None
    ) = None
    # o que está em andamento: cadastro (padrão), venda ou alteração de um veículo
    modo: Literal["cadastro", "venda", "edicao"] | None = None
    venda: AssistenteVendaRascunho | None = None
    edicao: AssistenteEdicaoRascunho | None = None
    # veículos (ou vendedores) que o assistente listou para a pessoa escolher
    candidatos: list[int] = Field(default_factory=list, max_length=10)


class AssistenteMensagem(BaseModel):
    mensagem: Annotated[str, BeforeValidator(_so_texto), Field(min_length=1, max_length=1000)]
    estado: AssistenteEstado | None = None


class AssistenteItemFicha(BaseModel):
    campo: str
    rotulo: str
    valor: str  # já formatado para a tela: "R$ 11.500,00", "18.500 km", "ABC-1D23"
    calculado: bool = False  # lucro previsto e imposto estimado (só com custos.ver)
    antes: str | None = None  # na alteração de um veículo: o valor que está gravado hoje


class AssistenteOpcao(BaseModel):
    """Resposta pronta que a tela mostra como botão (ex.: um dos veículos listados)."""

    rotulo: str
    mensagem: str


class AssistenteAudio(BaseModel):
    texto: str  # o que a pessoa falou; a tela manda como mensagem


class AssistenteVendaRegistrada(BaseModel):
    id: int
    veiculo_id: int
    descricao: str
    comprador: str
    valor: Decimal


class AssistenteCampo(BaseModel):
    campo: str
    rotulo: str


class AssistenteVeiculo(BaseModel):
    id: int
    descricao: str
    placa: str | None


class AssistenteDuplicado(BaseModel):
    """Veículo que já usa a placa ou o chassi do rascunho."""

    id: int
    descricao: str
    campo: Literal["placa", "chassi"]


class AssistenteRelatorio(BaseModel):
    """Tabela completa de um relatório pedido à IA (em atraso, quitados, a receber, estoque).

    Sai direto da consulta ao banco, não do texto do modelo: os números são os da tela."""

    titulo: str
    colunas: list[str]
    linhas: list[list[str]]  # já formatadas (R$ 1.234,56, DD/MM/AAAA); "" = vazio
    rodape: str | None = None  # totais ("12 clientes · R$ 8.400,00 em atraso")
    tela: str | None = None  # endereço da tela com os mesmos dados ("/cobranca")
    tela_nome: str | None = None  # "Em atraso"


class AssistenteResposta(BaseModel):
    resposta: str  # texto simples, com quebras de linha
    estado: AssistenteEstado
    ficha: list[AssistenteItemFicha]
    faltando: list[AssistenteCampo]  # obrigatórios que faltam
    sugeridos: list[AssistenteCampo]  # opcionais importantes que faltam
    pronto: bool  # obrigatórios preenchidos e válidos
    acao: Literal["nenhuma", "confirmar", "cancelado", "criado", "atualizado", "registrado"]
    veiculo: AssistenteVeiculo | None = None  # quando acao == "criado" ou "atualizado"
    duplicado: AssistenteDuplicado | None = None
    avisos: list[str]  # suposições feitas ("Considerei 2022 como ano de fabricação e do modelo.")
    origem: Literal["regras", "ia"] = "regras"  # "ia": resposta de pergunta sobre o negócio
    venda: AssistenteVendaRegistrada | None = None  # quando acao == "registrado"
    opcoes: list[AssistenteOpcao] = Field(default_factory=list)
    # resposta da IA a um pedido de relatório: uma tabela por consulta ("este mês e o passado")
    relatorios: list[AssistenteRelatorio] = Field(default_factory=list)


# ---------- Cobrança (parcelado na loja, Asaas, régua)


class CobrancaResumo(BaseModel):
    status: StatusCobranca
    ilustrativa: bool
    parcelas: int
    pagas: int
    em_atraso: int
    ultimo_erro: str | None
    regua_pausada: bool


class VendaAnterior(BaseModel):
    """Venda de antes do sistema na lista de Vendas (`GET /vendas/anteriores`): compra do
    histórico do BNDV (sem valores) e/ou carnê trazido do Asaas. Fora dos totais."""

    chave: str  # "bndv-<id>" ou "asaas-<id da venda>"
    origem: Literal["bndv", "asaas"]
    data_venda: date
    data_aproximada: bool = False  # carnê do Asaas sem a compra do BNDV: data do carnê
    veiculo: str
    placa: str | None
    comprador: str
    cliente_id: int | None
    # o carnê do Asaas (venda importada): só para quem vê as importadas
    venda_id: int | None = None
    carne: CobrancaResumo | None = None
    carne_valor: Decimal | None = None


class ParcelaOut(BaseModel):
    id: int
    numero: int
    vencimento: date
    valor: Decimal
    situacao: SituacaoParcela
    dias_atraso: int  # 0 se em dia ou paga
    asaas_id: str | None
    asaas_status: str | None
    asaas_status_texto: str | None
    valor_pago: Decimal | None
    pago_em: date | None
    link_fatura: str | None
    link_boleto: str | None
    tem_pix: bool
    promessa_ate: date | None
    promessa_obs: str | None
    contestada: bool
    contestacao_motivo: str | None
    ligacao_pendente: bool
    rotulo: str = ""  # "2/10" ou "1/4 do acordo"
    # Juros e multa como o Asaas calculou (None se o Asaas não informou)
    valor_encargos: Decimal | None = None
    valor_atualizado: Decimal | None = None
    acordo_id: int | None = None  # parcela criada por este acordo
    renegociada_acordo_id: int | None = None  # parcela original que entrou neste acordo


class DisparoOut(BaseModel):
    id: int
    dia: date
    parcela_numero: int
    parcela_rotulo: str = ""  # "2/10" ou "1/4 do acordo"
    etapa: str
    etapa_dias: int
    acao: AcaoEtapa
    canal: str
    status: str
    texto: str
    detalhe: str | None
    criado_em: datetime


class EventoCobrancaOut(Modelo):
    id: int
    criado_em: datetime
    tipo: str
    origem: str
    resumo: str
    usuario_nome: str | None
    parcela_id: int | None


class ClienteCobranca(BaseModel):
    id: int
    nome: str
    telefone: str | None
    cpf_cnpj: str | None
    cobranca_optout: bool


class CobrancaDetalhe(BaseModel):
    venda_id: int
    veiculo: VeiculoRef
    cliente: ClienteCobranca
    status: StatusCobranca
    ilustrativa: bool
    ultimo_erro: str | None
    tentativas: int
    asaas_parcelamento_id: str | None
    regua_pausada: bool
    regua_pausada_motivo: str | None
    total: Decimal
    pago: Decimal
    em_aberto: Decimal
    em_atraso: Decimal
    parcelas: list[ParcelaOut]
    disparos: list[DisparoOut]
    eventos: list[EventoCobrancaOut]
    encargos: "EncargosCarne | None" = None
    acordos: "list[AcordoOut]" = Field(default_factory=list)
    # Há parcela em atraso que pode entrar num acordo e nenhum acordo em andamento
    pode_negociar: bool = False


class UltimaMensagem(BaseModel):
    dia: date
    etapa: str
    status: str


class Devedor(BaseModel):
    venda_id: int
    veiculo_id: int
    veiculo: str
    cliente: ClienteCobranca
    parcelas_atrasadas: int
    valor_atrasado: Decimal
    dias_atraso: int  # da parcela mais antiga
    primeira_vencida: date
    promessa_ate: date | None
    regua_pausada: bool
    contestada: bool
    ligacao_pendente: bool
    ultima_mensagem: UltimaMensagem | None
    ilustrativa: bool
    acordo_id: int | None = None  # acordo em negociação, ativo ou quebrado
    acordo_status: StatusAcordo | None = None
    importada: bool = False  # venda importada do Asaas (carnê de antes do sistema)


class Inadimplencia(BaseModel):
    hoje: date
    devedores: list[Devedor]
    total_atrasado: Decimal
    ilustrativo: bool  # há dados de demonstração na lista


class CarneQuitado(BaseModel):
    """Carnê da loja com todas as parcelas pagas (nenhuma em aberto)."""

    venda_id: int
    veiculo_id: int
    veiculo: str
    cliente: ClienteCobranca
    data_venda: date
    parcelas_pagas: int
    valor_pago: Decimal  # o que o Asaas confirmou (ou o valor da parcela, sem o pago)
    quitado_em: date  # pagamento da última parcela
    ilustrativa: bool
    importada: bool = False


class Quitados(BaseModel):
    ano: int | None  # None: todos os anos
    anos: list[int]  # anos com alguma quitação, do mais novo ao mais antigo
    quantidade: int
    total_pago: Decimal
    itens: list[CarneQuitado]  # o mais recente primeiro
    ilustrativo: bool


class ParcelaDoDia(BaseModel):
    parcela_id: int
    venda_id: int
    veiculo_id: int
    cliente: str
    numero: int
    total_parcelas: int
    valor: Decimal
    ilustrativa: bool


class AlertaCobranca(BaseModel):
    tipo: Literal["alerta_interno", "ligacao", "carne", "acordo"]
    venda_id: int
    veiculo_id: int
    cliente: str
    texto: str


class ResumoCobranca(BaseModel):
    hoje: date
    vencem_hoje: list[ParcelaDoDia]
    valor_vence_hoje: Decimal
    em_atraso_valor: Decimal
    em_atraso_clientes: int
    alertas: list[AlertaCobranca]
    ilustrativo: bool


class LinhaFinanceiro(BaseModel):
    venda_id: int
    veiculo_id: int
    veiculo: str
    cliente: str
    parcelas: int
    valor: Decimal
    # recebido: todas as parcelas da linha estão confirmadas pelo Asaas (webhook/conciliação)
    conciliado: bool = True
    ilustrativa: bool = False


class Financeiro(BaseModel):
    hoje: date
    ate: date  # último dia do mês que vem
    a_receber_total: Decimal  # vencendo de hoje até `ate`
    a_receber_mes_atual: Decimal
    a_receber_mes_que_vem: Decimal
    em_atraso_total: Decimal
    a_receber: list[LinhaFinanceiro]
    mes: str  # AAAA-MM do "recebido"
    recebido_total: Decimal
    recebido: list[LinhaFinanceiro]
    ilustrativo: bool


class EtapaOut(Modelo):
    id: int
    dias: int
    nome: str
    acao: AcaoEtapa
    texto: str
    ativa: bool
    disparos: int = 0


TextoEtapa = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=1500)]


class EtapaCriar(BaseModel):
    dias: int = Field(ge=-30, le=90)
    nome: Texto = Field(max_length=60)
    acao: AcaoEtapa
    texto: TextoEtapa
    ativa: bool = True


class EtapaEditar(BaseModel):
    dias: int | None = Field(None, ge=-30, le=90)
    nome: Texto | None = Field(None, max_length=60)
    acao: AcaoEtapa | None = None
    texto: TextoEtapa | None = None
    ativa: bool | None = None


class HorarioCobranca(BaseModel):
    dias_semana: list[int] = Field(min_length=1, max_length=7)  # 0 = segunda … 6 = domingo
    hora_inicio: int = Field(ge=0, le=23)
    hora_fim: int = Field(ge=1, le=24)
    feriados: list[date] = Field(default_factory=list, max_length=60)

    @model_validator(mode="after")
    def _conferir(self) -> Self:
        if any(d < 0 or d > 6 for d in self.dias_semana):
            raise ValueError("Dia da semana inválido.")
        self.dias_semana = sorted(set(self.dias_semana))
        if self.hora_fim <= self.hora_inicio:
            raise ValueError("O fim do horário tem de ser depois do início.")
        self.feriados = sorted(set(self.feriados))
        return self


class ReguaOut(BaseModel):
    etapas: list[EtapaOut]
    horario: HorarioCobranca
    variaveis: dict[str, str]
    canal: str
    asaas_configurado: bool
    simulacao_permitida: bool


class SimularRegua(BaseModel):
    desde: date | None = None  # padrão: hoje
    ate: date


class DisparoSimulado(BaseModel):
    dia: date
    venda_id: int
    parcela: str
    cliente: str
    etapa: str
    etapa_dias: int
    acao: AcaoEtapa
    status: str
    texto: str
    detalhe: str | None


class PromessaCriar(BaseModel):
    ate: date
    obs: TextoOpcional = Field(None, max_length=300)


class MotivoOpcional(BaseModel):
    motivo: TextoOpcional = Field(None, max_length=200)


class OptOut(BaseModel):
    ativo: bool


class CompletarDados(BaseModel):
    cpf_cnpj: Annotated[str, AfterValidator(validacao.normalizar_cpf_cnpj)]
    email: EmailStr | None = None


class PixOut(BaseModel):
    copia_e_cola: str
    ilustrativo: bool


class ConciliacaoOut(BaseModel):
    carnes: int
    corrigidas: int
    erros: list[str]


class ReenvioOut(BaseModel):
    status: str
    detalhe: str | None
    texto: str


# ---------- Cobrança: juros, multa, desconto e renegociação (acordos)

# Limites da configuração (explicados na tela)
MULTA_MAXIMA = Decimal("2")  # CDC, art. 52, § 1º
JUROS_MES_MAXIMO = Decimal("1")  # juros de mora: teto usual com consumidor (STJ, Súmula 379)
DESCONTO_PERCENTUAL_MAXIMO = Decimal("20")
DESCONTO_FIXO_MAXIMO = Decimal("2000")
DESCONTO_DIAS_MAXIMO = 30


class EncargosConfig(BaseModel):
    """Multa, juros e desconto enviados ao Asaas nos carnês novos. Vazio = não envia."""

    multa_percentual: Annotated[Decimal, Field(gt=0, decimal_places=2)] | None = None
    juros_mes_percentual: Annotated[Decimal, Field(gt=0, decimal_places=2)] | None = None
    desconto_tipo: Literal["percentual", "fixo"] | None = None
    desconto_valor: Annotated[Decimal, Field(gt=0, max_digits=12, decimal_places=2)] | None = None
    desconto_dias: int | None = Field(None, ge=0, le=DESCONTO_DIAS_MAXIMO)

    @model_validator(mode="after")
    def _conferir(self) -> Self:
        if self.multa_percentual is not None and self.multa_percentual > MULTA_MAXIMA:
            raise ValueError("A multa por atraso é de no máximo 2% (CDC, art. 52, § 1º).")
        if self.juros_mes_percentual is not None and self.juros_mes_percentual > JUROS_MES_MAXIMO:
            raise ValueError("Os juros de mora são de no máximo 1% ao mês.")
        if (self.desconto_tipo is None) != (self.desconto_valor is None):
            raise ValueError("Informe o tipo e o valor do desconto (ou deixe os dois vazios).")
        if self.desconto_tipo is None:
            self.desconto_dias = None
        else:
            if self.desconto_dias is None:
                self.desconto_dias = 0
            assert self.desconto_valor is not None
            if (
                self.desconto_tipo == "percentual"
                and self.desconto_valor > DESCONTO_PERCENTUAL_MAXIMO
            ):
                raise ValueError("Desconto de no máximo 20% por pagamento antecipado.")
            if self.desconto_tipo == "fixo" and self.desconto_valor > DESCONTO_FIXO_MAXIMO:
                raise ValueError("Desconto fixo de no máximo R$ 2.000,00 por parcela.")
        return self


class EncargosCarne(BaseModel):
    """Fotografia guardada no carnê (o que foi ao Asaas)."""

    multa_percentual: Decimal | None
    juros_mes_percentual: Decimal | None
    desconto_tipo: str | None
    desconto_valor: Decimal | None
    desconto_dias: int | None
    descricao: str | None  # "multa de 2% e juros de 1% ao mês"


class PoliticaAcordo(BaseModel):
    """Alçada da equipe na renegociação. Fora dela, a proposta vai ao dono."""

    max_parcelas: int = Field(ge=1, le=36)
    divisao: Literal["mensal", "fim_do_carne"]
    desconto_max_encargos: Annotated[Decimal, Field(ge=0, le=100, decimal_places=2)]
    entrada_minima: Annotated[Decimal, Field(ge=0, le=100, decimal_places=2)]
    intervalo_meses: int = Field(ge=1, le=24)
    dias_quebra: int = Field(ge=1, le=30)


class PropostaAcordo(BaseModel):
    """Proposta de acordo. Sem `parcela_ids`, entram as parcelas em atraso."""

    parcela_ids: list[int] | None = Field(None, max_length=120)
    entrada: Valor = Decimal("0")
    parcelas: int = Field(ge=0, le=36)  # sem contar a entrada; 0 = à vista
    desconto: Valor = Decimal("0")  # só sobre juros e multa
    vencimento_entrada: date | None = None
    primeiro_vencimento: date | None = None


class NovaPropostaAcordo(PropostaAcordo):
    obs: TextoOpcional = Field(None, max_length=500)
    # Fora da alçada, a proposta só vai ao dono se pedido explicitamente.
    enviar_ao_dono: bool = False


class ContrapropostaAcordo(PropostaAcordo):
    obs: TextoOpcional = Field(None, max_length=500)


class DecisaoAcordo(BaseModel):
    obs: TextoOpcional = Field(None, max_length=500)


class AceiteAcordo(BaseModel):
    """Aceite do cliente. Sem WhatsApp ligado, a equipe registra: quando, por onde e o quê."""

    em: datetime | None = None  # padrão: agora
    canal: Literal["whatsapp", "telefone", "presencial", "outro"]
    resposta: Annotated[str, StringConstraints(strip_whitespace=True, max_length=200)] = "ACEITO"
    obs: TextoOpcional = Field(None, max_length=1000)


class ParcelaNoAcordo(BaseModel):
    id: int
    rotulo: str  # "Parcela 2/10"
    vencimento: date
    valor: Decimal
    dias_atraso: int
    encargos: Decimal
    encargos_origem: str  # asaas | estimado | sem


class PagamentoAcordo(BaseModel):
    numero: int
    vencimento: date
    valor: Decimal
    entrada: bool


class LimitesAcordo(BaseModel):
    desconto_maximo: Decimal  # pela política
    entrada_minima: Decimal  # pela política
    max_parcelas: int
    primeiro_vencimento_padrao: date


class SimulacaoAcordo(BaseModel):
    parcelas: list[ParcelaNoAcordo]
    principal: Decimal
    encargos: Decimal
    encargos_origem: str
    desconto: Decimal
    total: Decimal
    entrada: Decimal
    vencimento_entrada: date | None
    numero_parcelas: int
    primeiro_vencimento: date | None
    pagamentos: list[PagamentoAcordo]
    dentro_alcada: bool
    motivos: list[str]  # por que está fora da alçada
    limites: LimitesAcordo
    politica: PoliticaAcordo


class AcordoOut(BaseModel):
    id: int
    venda_id: int
    veiculo_id: int
    veiculo: str
    cliente: str
    status: StatusAcordo
    ilustrativo: bool
    principal: Decimal
    encargos: Decimal
    encargos_origem: str
    desconto: Decimal
    total: Decimal
    entrada: Decimal
    vencimento_entrada: date | None
    numero_parcelas: int
    primeiro_vencimento: date | None
    pagamentos: list[PagamentoAcordo]
    parcelas_originais: list[ParcelaNoAcordo]
    dentro_alcada: bool
    motivos_fora: list[str]
    observacao: str | None
    origem_id: int | None
    criado_por: str | None
    criado_em: datetime
    decidido_por: str | None
    decidido_em: datetime | None
    decisao_obs: str | None
    aceite_em: datetime | None
    aceite_canal: str | None
    aceite_texto: str | None
    tentativas: int
    ultimo_erro: str | None
    efetivado_em: datetime | None
    encerrado_em: datetime | None
    motivo_encerramento: str | None
    pagos: int  # pagamentos do acordo já pagos
    em_aberto: Decimal  # valor do acordo ainda em aberto


VendaOut.model_rebuild()


# ---------- Linha do veículo ----------

Gravidade = Literal["vermelho", "laranja", "amarelo", "cinza"]


class PendenciaOut(BaseModel):
    # debito | debito_a_venda | sem_laudo | transferencia | gravame | renave_entrada |
    # renave_saida
    tipo: str
    gravidade: Gravidade
    titulo: str
    detalhe: str | None
    veiculo_id: int
    veiculo: str
    venda_id: int | None
    prazo: date | None


class AvisoLinhaOut(Modelo):
    id: int
    tipo: str  # debito | transferencia | gravame
    para: str  # equipe | comprador
    veiculo_id: int | None
    venda_id: int | None
    dia: date
    canal: str
    status: str
    texto: str
    detalhe: str | None
    criado_em: datetime


class PendenciasOut(BaseModel):
    hoje: date
    pendencias: list[PendenciaOut]
    avisos: list[AvisoLinhaOut]  # últimos dias


class CartaoQuadro(BaseModel):
    id: int
    tipo: TipoVeiculo
    descricao: str
    marca: str
    modelo: str
    ano_modelo: int | None
    placa: str | None
    cor: str | None = None
    foto_capa: str | None
    # desenho do veículo: aparece na miniatura enquanto não há foto
    ilustracao_url: str | None = None
    ilustracao_escolha: str = "automatica"
    preco_venda: Decimal | None
    situacao: Situacao
    situacao_desde: datetime
    dias_na_etapa: int
    parado: bool
    # Por que não pode ir "à venda" agora (sem preço, débito em aberto); None = pode.
    bloqueio_a_venda: str | None
    vendido: bool
    pendencias: list[PendenciaOut]


class ColunaQuadro(BaseModel):
    situacao: Situacao
    total: int
    cartoes: list[CartaoQuadro]  # concluído: só os recentes e os com pendência


class QuadroOut(BaseModel):
    hoje: date
    dias_parado_alerta: int
    colunas: list[ColunaQuadro]


class EtapaDoVeiculo(BaseModel):
    situacao: Situacao
    entrou_em: datetime
    usuario_nome: str | None
    dias: int  # quanto tempo ficou (ou está) nesta etapa


class DebitoOut(BaseModel):
    id: int
    tipo: TipoDebito
    descricao: str
    valor: Decimal | None  # só com custos.ver
    prazo: date
    situacao: SituacaoDebito
    pago_em: date | None
    custo_id: int | None
    custo_automatico: bool
    dias_para_o_prazo: int  # negativo: venceu


class DebitoCriar(BaseModel):
    tipo: TipoDebito
    descricao: Texto = Field(max_length=200)
    valor: ValorPositivo
    prazo: date


class DebitoEditar(BaseModel):
    tipo: TipoDebito | None = None
    descricao: Texto | None = Field(None, max_length=200)
    valor: ValorPositivo | None = None
    prazo: date | None = None


class DebitoPagar(BaseModel):
    pago_em: date | None = None  # padrão: hoje
    # Custo (tipo débito) já lançado à mão para este débito: liga em vez de criar outro.
    custo_id: int | None = None


class RenaveOut(BaseModel):
    entrada_em: date | None
    entrada_protocolo: str | None
    saida_em: date | None
    saida_protocolo: str | None
    tem_venda: bool  # a saída só existe com venda ativa


class RenaveEditar(BaseModel):
    feita_em: date | None  # vazio = pendente
    protocolo: TextoOpcional = Field(None, max_length=40)


class PosVendaOut(BaseModel):
    venda_id: int
    data_venda: date
    forma: FormaPagamento
    comprador: PessoaRef
    comprador_telefone: str | None
    # Transferência
    prazo_transferencia: date
    dias_para_o_prazo: int  # negativo: venceu
    transferido_em: date | None
    transferencia_obs: str | None
    # Gravame
    tem_gravame: bool  # financiado pelo banco ou parcelado na loja
    tem_carne: bool  # parcelado na loja: o sistema avisa a baixa quando quitar
    carne_quitado: bool
    gravame_situacao: SituacaoGravame
    gravame_plataforma: str | None
    gravame_credor: str | None
    gravame_contrato: str | None
    gravame_registrado_em: date | None
    gravame_baixado_em: date | None
    gravame_obs: str | None
    gravame_baixa_avisada_em: datetime | None
    # B3 (app/gravame_b3.py): só na venda parcelada na loja
    gravame_b3_se_aplica: bool = False
    gravame_b3_apontamento: int | None = None
    gravame_b3_situacao: str | None = None
    gravame_b3_detalhe: str | None = None
    gravame_b3_consultado_em: datetime | None = None


class GravameB3Escolhas(BaseModel):
    """O que a equipe confere ou completa antes de registrar o gravame na B3."""

    numero_contrato: TextoOpcional = Field(None, max_length=20)
    municipio_tom: int | None = Field(None, ge=1, le=9999)  # da cidade do comprador
    uf_placa: TextoOpcional = Field(None, max_length=2)
    veiculo_novo: bool = False
    remarcado: bool = False


class GravameB3Item(BaseModel):
    rotulo: str
    valor: str


class GravameB3Grupo(BaseModel):
    titulo: str
    itens: list[GravameB3Item]


class GravameB3Previa(BaseModel):
    grupos: list[GravameB3Grupo]
    faltando: list[str]
    avisos: list[str]
    pronta: bool


class GravameB3Operacao(BaseModel):
    id: int
    tipo: str  # inclusao | baixa | cancelamento | consulta
    sucesso: bool
    codigo: int | None
    mensagem: str | None
    apontamento: int | None
    homologacao: bool
    por: str | None
    criado_em: datetime


class GravameB3Out(BaseModel):
    venda_id: int
    venda_cancelada: bool
    configurado: bool
    homologacao: bool
    falta_configurar: list[str]  # nomes das variáveis do servidor (nunca valores)
    apontamento: int | None
    situacao: SituacaoGravame
    situacao_b3: str | None
    detalhe_b3: str | None
    consultado_em: datetime | None
    registrado_em: date | None
    carne_quitado: bool
    pode_registrar: bool
    pode_baixar: bool
    pode_cancelar: bool
    sugestoes: GravameB3Escolhas
    previa: GravameB3Previa | None  # só enquanto não há gravame (nem anotado à mão)
    operacoes: list[GravameB3Operacao]
    mensagem: str | None = None  # resultado da última ação (consulta)


class GravameB3Pendente(BaseModel):
    """Venda cancelada deste veículo com gravame ainda ativo na B3: falta cancelar ou baixar."""

    venda_id: int
    apontamento: int
    comprador: str
    data_venda: date


class TransferenciaEditar(BaseModel):
    transferido_em: date | None  # vazio = pendente
    observacao: TextoOpcional = Field(None, max_length=300)


class GravameEditar(BaseModel):
    situacao: SituacaoGravame
    plataforma: TextoOpcional = Field(None, max_length=40)
    credor: TextoOpcional = Field(None, max_length=120)
    contrato: TextoOpcional = Field(None, max_length=60)
    registrado_em: date | None = None
    baixado_em: date | None = None
    observacao: TextoOpcional = Field(None, max_length=300)


class LinhaVeiculoOut(BaseModel):
    veiculo_id: int
    hoje: date
    situacao: Situacao
    etapas: list[EtapaDoVeiculo]
    debitos: list[DebitoOut]
    bloqueio_a_venda: str | None
    renave: RenaveOut
    pos_venda: PosVendaOut | None  # só com linha.pos_venda e venda ativa
    gravame_b3_cancelada: GravameB3Pendente | None = None  # só com linha.pos_venda
    pendencias: list[PendenciaOut]
    avisos: list[AvisoLinhaOut]
    # Débito lançado com o veículo já à venda: a tela avisa (não bloqueia o lançamento).
    aviso: str | None = None


class EmissaoOut(BaseModel):
    """A última via emitida (impressa ou baixada em Word) deste documento da venda."""

    modelo_id: int | None  # None = provisório do sistema
    modelo_nome: str
    emitido_em: datetime
    emitido_por: str | None


class OpcaoModeloOut(BaseModel):
    """Um modelo que dá para escolher na emissão do documento."""

    id: int | None  # None = provisório do sistema
    nome: str
    padrao: bool  # é o que sai sem escolher (o provisório, quando não há padrão)
    provisorio: bool  # texto com a faixa "MODELO PROVISÓRIO"
    arquivado: bool = False  # só aparece quando é o da última via emitida


class NotificacaoOut(BaseModel):
    venda_id: int
    veiculo_id: int
    modelo: str
    provisorio: bool  # ainda é o modelo provisório (o do advogado não chegou)
    modelo_id: int | None  # o modelo usado (None = provisório do sistema)
    modelo_nome: str
    # padrão primeiro; o provisório sempre por último. Vazio para quem não escolhe modelo
    # (só dono e gerente escolhem; os outros perfis emitem com o modelo em uso)
    opcoes: list[OpcaoModeloOut]
    emitido: EmissaoOut | None = None  # a última via emitida
    usa_emitido: bool = False  # o texto é o da última via emitida (não o do modelo hoje)
    em_uso_nome: str = ""  # o modelo em uso hoje (ou o provisório)
    difere_do_em_uso: bool = False  # o texto mostrado não é o do modelo em uso hoje
    valores: dict[str, str | None]  # da venda; os da loja a página preenche (LOJA_*)
    variaveis: dict[str, str]
    prazo: date
    vencido: bool
    transferido_em: date | None


class EtapaTransferenciaOut(Modelo):
    id: int
    dias: int
    nome: str
    acao: AcaoEtapa
    texto: str
    ativa: bool
    avisos: int = 0  # quantos já saíram


class EtapaTransferenciaEditar(BaseModel):
    dias: int | None = Field(None, ge=1, le=120)
    nome: Texto | None = Field(None, max_length=60)
    texto: TextoEtapa | None = None
    ativa: bool | None = None


class ConfigLinhaOut(BaseModel):
    etapas: list[EtapaTransferenciaOut]
    variaveis_transferencia: dict[str, str]
    canal: str


# ---------- Despesas da loja, resultado do mês e metas por vendedor ----------

Mes = Annotated[str, StringConstraints(pattern=r"^\d{4}-(0[1-9]|1[0-2])$")]  # AAAA-MM
Quantidade = Annotated[int, Field(ge=0, le=9999)]
Texto60 = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=60)]
Texto200 = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)]


class CategoriaDespesaOut(BaseModel):
    id: int
    nome: str
    ativa: bool
    ordem: int
    despesas: int  # quantas despesas usam (com despesa não pode apagar)


class CategoriaDespesaCriar(BaseModel):
    nome: Texto = Field(max_length=60)


class CategoriaDespesaEditar(BaseModel):
    nome: Texto60 | None = None
    ativa: bool | None = None
    ordem: Annotated[int, Field(ge=0, le=999)] | None = None


class DespesaOut(BaseModel):
    id: int
    categoria: PessoaRef  # id e nome
    descricao: str
    valor: Decimal
    competencia: str  # AAAA-MM
    vencimento: date | None
    data_pagamento: date | None
    paga: bool
    vencida: bool  # a pagar com vencimento antes de hoje
    forma: FormaDespesa | None
    observacao: str | None
    comprovante: bool
    comprovante_nome: str | None
    recorrente_id: int | None
    registrado_por: str | None
    criado_em: datetime


class DespesaCriar(BaseModel):
    categoria_id: int
    descricao: Texto = Field(max_length=200)
    valor: ValorPositivo
    competencia: Mes | None = None  # padrão: mês da data de pagamento (ou do vencimento, ou hoje)
    vencimento: date | None = None
    data_pagamento: date | None = None  # vazia = a pagar
    forma: FormaDespesa | None = None
    observacao: TextoOpcional = Field(None, max_length=2000)


class DespesaEditar(BaseModel):
    """Só os campos enviados mudam (null em vencimento/data_pagamento/forma/observação limpa)."""

    categoria_id: int | None = None
    descricao: Texto200 | None = None
    valor: ValorPositivo | None = None
    competencia: Mes | None = None
    vencimento: date | None = None
    data_pagamento: date | None = None
    forma: FormaDespesa | None = None
    observacao: TextoOpcional = Field(None, max_length=2000)


class TotalCategoria(BaseModel):
    categoria: PessoaRef
    quantidade: int
    total: Decimal


class TotalMesDespesas(BaseModel):
    mes: str  # AAAA-MM
    total: Decimal
    por_categoria: dict[int, Decimal]  # categoria_id → total (só as que têm valor)


class DespesasOut(BaseModel):
    mes: str
    hoje: date
    itens: list[DespesaOut]  # do mês (e da categoria, se filtrada)
    total: Decimal
    pago: Decimal
    a_pagar: Decimal
    vencido: Decimal  # a pagar com vencimento antes de hoje
    por_categoria: list[TotalCategoria]  # do mês, todas as categorias (sem o filtro)
    por_mes: list[TotalMesDespesas]  # os 6 meses até o escolhido, todas as categorias


class RecorrenteOut(BaseModel):
    id: int
    categoria: PessoaRef
    descricao: str
    valor: Decimal
    dia: int
    forma: FormaDespesa | None
    observacao: str | None
    inicio: str  # AAAA-MM
    fim: str | None
    ativa: bool
    gerada_ate: str | None
    proxima: str | None  # próxima competência a gerar (None = encerrada ou pausada)


class RecorrenteCriar(BaseModel):
    categoria_id: int
    descricao: Texto = Field(max_length=200)
    valor: ValorPositivo
    dia: Annotated[int, Field(ge=1, le=31)]
    forma: FormaDespesa | None = None
    observacao: TextoOpcional = Field(None, max_length=2000)
    inicio: Mes | None = None  # padrão: mês atual
    fim: Mes | None = None

    @model_validator(mode="after")
    def _conferir_periodo(self) -> Self:
        if self.inicio and self.fim and self.fim < self.inicio:
            raise ValueError("O último mês não pode ser antes do primeiro.")
        return self


class RecorrenteEditar(BaseModel):
    categoria_id: int | None = None
    descricao: Texto200 | None = None
    valor: ValorPositivo | None = None
    dia: Annotated[int, Field(ge=1, le=31)] | None = None
    forma: FormaDespesa | None = None
    observacao: TextoOpcional = Field(None, max_length=2000)
    fim: Mes | None = None
    ativa: bool | None = None


class LinhaResultado(BaseModel):
    nome: str
    valor: Decimal


class ResultadoMes(BaseModel):
    mes: str  # AAAA-MM
    vendas: int
    faturamento: Decimal
    lucro_bruto: Decimal  # venda − compra − custos do veículo
    imposto: Decimal  # estimado sobre a margem
    comissoes: Decimal
    despesas: Decimal  # pela competência
    resultado: Decimal  # lucro_bruto − imposto − comissoes − despesas


class ResultadoOut(BaseModel):
    hoje: date
    atual: ResultadoMes
    anterior: ResultadoMes
    serie: list[ResultadoMes]  # os N meses até o escolhido (o último é o atual)
    despesas_por_categoria: list[LinhaResultado]
    despesas_a_pagar: Decimal  # do mês, ainda sem pagamento (já contadas em `despesas`)
    comissoes_por_vendedor: list[LinhaResultado]


class NumerosMeta(BaseModel):
    quantidade: int
    faturamento: Decimal


class _MetaCampos(BaseModel):
    quantidade: Quantidade | None = None
    faturamento: Valor | None = None
    quantidade_moto: Quantidade | None = None
    quantidade_carro: Quantidade | None = None
    faturamento_moto: Valor | None = None
    faturamento_carro: Valor | None = None


class MetaValores(_MetaCampos):
    @model_validator(mode="after")
    def _ao_menos_uma(self) -> Self:
        if not any(v for v in self.model_dump().values()):
            raise ValueError("Defina ao menos uma meta (quantidade ou faturamento).")
        return self


class MetaOut(_MetaCampos):
    vendedor: PessoaRef
    mes: str  # AAAA-MM
    realizado: NumerosMeta
    realizado_moto: NumerosMeta
    realizado_carro: NumerosMeta
    # % de cada meta definida (só as definidas aparecem): quantidade, faturamento, …_moto…
    percentuais: dict[str, Decimal]
    percentual: Decimal | None  # o menor entre as metas definidas (a mais atrasada)
    batida: bool  # todas as metas definidas foram alcançadas


class MetasDoMes(BaseModel):
    mes: str
    hoje: date
    dias_no_mes: int
    dias_passados: int  # dias do mês já transcorridos (inclui hoje); 0 = mês futuro
    metas: list[MetaOut]
    sem_meta: list[PessoaRef]  # vendedores ativos sem meta no mês
    outros_sem_meta: list[PessoaRef]  # dono/gerente (também vendem) sem meta no mês
    pode_copiar: bool  # há meta do mês anterior de vendedor ativo ainda sem meta neste mês


class MinhaMeta(BaseModel):
    mes: str
    hoje: date
    dias_no_mes: int
    dias_passados: int
    meta: MetaOut | None


class HistoricoMetas(BaseModel):
    vendedor: PessoaRef
    meses: list[MetaOut]  # do mais recente para o mais antigo, só meses com meta


class CopiarMetas(BaseModel):
    mes: Mes  # para onde copiar (a origem é o mês anterior)


# ---------- Interessados (CRM), "me avise quando chegar", documentos e FIPE ----------

# Caracteres de controle (NUL e companhia) saem antes de tudo: o Postgres recusa NUL em texto
# (seria erro 500, inclusive na rota pública do site). Quebra de linha e tabulação ficam.
_CONTROLE = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")


def sem_controle(valor: Any) -> Any:
    return _CONTROLE.sub("", valor) if isinstance(valor, str) else valor


SemControle = BeforeValidator(sem_controle)
TextoLimpo = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1), SemControle]
TelefoneObrigatorio = Annotated[str, AfterValidator(validacao.normalizar_telefone)]
TermoInteresse = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=1, max_length=60), SemControle
]
TextoLongo = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=1, max_length=2000), SemControle
]
ObservacaoInteresse = Annotated[
    str | None,
    StringConstraints(max_length=2000),
    SemControle,
    AfterValidator(_vazio_para_none(str.strip)),
]


def _data_de_retorno(dia: date | None) -> date | None:
    """Próximo contato: data plausível (um 01/01/1900 digitado errado viraria "atrasado 46 mil
    dias" no topo da lista de todo mundo)."""
    if dia is not None and not date(2000, 1, 1) <= dia <= date(2100, 12, 31):
        raise ValueError("Data do próximo contato fora do esperado.")
    return dia


DataRetorno = Annotated[date | None, AfterValidator(_data_de_retorno)]


def _sem_repetir(termos: list[str]) -> list[str]:
    vistos: set[str] = set()
    saida = []
    for termo in termos:
        chave = " ".join(termo.casefold().split())
        if chave and chave not in vistos:
            vistos.add(chave)
            saida.append(" ".join(termo.split()))
    return saida


class _Interesse(BaseModel):
    """O que a pessoa procura. Tudo opcional; o que estiver preenchido precisa bater."""

    tipo: TipoVeiculo | None = None
    marcas: Annotated[list[TermoInteresse], Field(max_length=10)] = []
    modelos: Annotated[list[TermoInteresse], Field(max_length=10)] = []
    ano_min: int | None = Field(None, ge=1950, le=2100)
    ano_max: int | None = Field(None, ge=1950, le=2100)
    preco_min: Valor | None = None
    preco_max: Valor | None = None
    observacao: ObservacaoInteresse = None

    @model_validator(mode="after")
    def _conferir_faixas(self) -> Self:
        self.marcas = _sem_repetir(self.marcas or [])
        self.modelos = _sem_repetir(self.modelos or [])
        if self.ano_min and self.ano_max and self.ano_min > self.ano_max:
            raise ValueError("O ano inicial não pode ser maior que o ano final.")
        if (
            self.preco_min is not None
            and self.preco_max is not None
            and self.preco_min > self.preco_max
        ):
            raise ValueError("O preço mínimo não pode ser maior que o máximo.")
        return self


class InteressadoCriar(_Interesse):
    nome: TextoLimpo = Field(max_length=160)
    telefone: TelefoneObrigatorio
    origem: OrigemInteressado = OrigemInteressado.loja
    situacao: SituacaoInteressado = SituacaoInteressado.novo
    # Ausente = quem está cadastrando; null = sem responsável (todos os vendedores veem)
    responsavel_id: int | None = None
    proximo_contato: DataRetorno = None
    veiculo_ids: Annotated[list[int], Field(max_length=20)] = []
    anotacao: ObservacaoInteresse = None  # primeira anotação do atendimento


class InteressadoEditar(BaseModel):
    """Só os campos enviados mudam (null limpa o que pode ficar vazio)."""

    nome: TextoLimpo | None = Field(None, max_length=160)
    telefone: Telefone = None
    tipo: TipoVeiculo | None = None
    marcas: Annotated[list[TermoInteresse], Field(max_length=10)] | None = None
    modelos: Annotated[list[TermoInteresse], Field(max_length=10)] | None = None
    ano_min: int | None = Field(None, ge=1950, le=2100)
    ano_max: int | None = Field(None, ge=1950, le=2100)
    preco_min: Valor | None = None
    preco_max: Valor | None = None
    observacao: ObservacaoInteresse = None
    origem: OrigemInteressado | None = None
    situacao: SituacaoInteressado | None = None
    responsavel_id: int | None = None
    proximo_contato: DataRetorno = None
    cliente_id: int | None = None  # comprou: liga ao cadastro do cliente

    @model_validator(mode="after")
    def _limpar_listas(self) -> Self:
        if self.marcas is not None:
            self.marcas = _sem_repetir(self.marcas)
        if self.modelos is not None:
            self.modelos = _sem_repetir(self.modelos)
        return self


class AnotacaoCriar(BaseModel):
    texto: TextoLongo
    # opcionais, para registrar o contato e marcar o próximo de uma vez
    proximo_contato: DataRetorno = None
    situacao: SituacaoInteressado | None = None


class AnotacaoOut(Modelo):
    id: int
    texto: str
    autor_nome: str | None  # vazio = registrado pelo sistema
    criado_em: datetime


class VeiculoInteresse(BaseModel):
    id: int
    descricao: str
    tipo: TipoVeiculo
    situacao: Situacao
    preco_venda: Decimal | None
    foto_capa: str | None


class AvisoInteressadoOut(BaseModel):
    id: int
    interessado_id: int
    interessado_nome: str
    telefone: str
    responsavel: PessoaRef | None
    veiculo: VeiculoInteresse
    mensagem: str
    link_whatsapp: str  # wa.me com a mensagem pronta
    status: Literal["pendente", "enviado", "descartado"]
    criado_em: datetime
    resolvido_em: datetime | None


class AvisoResolver(BaseModel):
    status: Literal["enviado", "descartado"]


class InteressadoResumo(BaseModel):
    id: int
    nome: str
    telefone: str
    tipo: TipoVeiculo | None
    marcas: list[str]
    modelos: list[str]
    ano_min: int | None
    ano_max: int | None
    preco_min: Decimal | None
    preco_max: Decimal | None
    observacao: str | None
    resumo: str  # "moto Honda Biz, até R$ 13.000" (vazio sem critério)
    origem: OrigemInteressado
    situacao: SituacaoInteressado
    responsavel: PessoaRef | None
    proximo_contato: date | None
    dias_atraso: int | None  # retorno vencido há N dias (0 = hoje)
    ultimo_contato_em: datetime | None
    criado_em: datetime
    avisos_pendentes: int
    link_whatsapp: str


class InteressadoDetalhe(InteressadoResumo):
    cliente: PessoaRef | None
    consentimento_em: datetime | None
    consentimento_texto: str | None
    anotacoes: list[AnotacaoOut]
    veiculos: list[VeiculoInteresse]
    avisos: list[AvisoInteressadoOut]
    # à venda agora e combinando (calculado na hora; não gera aviso)
    combinam_agora: list[VeiculoInteresse]
    sem_criterio: bool  # interesse sem nada além do tipo: não combina com nada


class InteressadosLista(BaseModel):
    interessados: list[InteressadoResumo]
    total: int  # sem o limite da página


class RetornosOut(BaseModel):
    hoje: date
    retornos: list[InteressadoResumo]  # retorno marcado para hoje ou antes
    avisos: list[AvisoInteressadoOut]  # chegou o que procuravam: falta avisar


class InteresseVeiculoCriar(BaseModel):
    veiculo_id: int


class InteressadoDoVeiculo(BaseModel):
    id: int
    nome: str
    situacao: SituacaoInteressado
    responsavel: PessoaRef | None
    resumo: str
    motivo: Literal["marcou", "combina"]  # marcou o veículo ou o interesse combina
    aviso_id: int | None
    aviso_status: str | None


class AviseMe(BaseModel):
    """Corpo de POST /publico/avise-me (site). Qualquer outro campo é recusado."""

    model_config = ConfigDict(extra="forbid")

    nome: TextoLimpo = Field(max_length=120)
    whatsapp: TelefoneObrigatorio
    procura: TextoLimpo = Field(max_length=500)
    # Explícito: só o booleano true vale ("true", 1 ou "sim" não contam como marcar a caixa)
    consentimento: StrictBool
    tipo: TipoVeiculo | None = None
    veiculo_id: int | None = Field(None, ge=1, le=2_147_483_647)  # "quero algo parecido"
    # Armadilha para robô: campo escondido no formulário. Gente não preenche.
    site: Annotated[str, StringConstraints(max_length=300), SemControle] = ""

    @model_validator(mode="after")
    def _exigir_consentimento(self) -> Self:
        if not self.consentimento:
            raise ValueError(
                "Para a loja avisar você, marque que concorda com o uso do seu nome e WhatsApp."
            )
        return self


class AviseMeOut(BaseModel):
    recebido: bool = True


class DocumentoOut(BaseModel):
    id: int
    tipo: TipoDocumento
    descricao: str | None
    nome_original: str
    formato: str
    tamanho: int
    criado_em: datetime
    enviado_por: str | None
    url: str  # /documentos/{id}/arquivo (com login e permissão)


class CompraDoCliente(BaseModel):
    venda_id: int
    data_venda: date
    valor: Decimal
    status: StatusVenda
    veiculo: VeiculoRef


class InteressadoDoCliente(BaseModel):
    id: int
    nome: str
    situacao: SituacaoInteressado
    resumo: str


class CompraAnteriorOut(BaseModel):
    """Veículo comprado antes do sistema (BNDV). Sem valores: não é venda do sistema."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    origem: str
    placa: str | None  # "Sem placa" no BNDV
    veiculo: str
    data_entrada: date | None
    data_venda: date
    # o carnê do Asaas desta compra (venda importada); só para quem vê essa venda
    venda_id: int | None = None


class ClienteFicha(BaseModel):
    cliente: ClienteOut
    compras: list[CompraDoCliente]  # só as que o perfil vê (vendedor: as dele)
    interessados: list[InteressadoDoCliente]  # só com interessados.ver (e os que ele vê)
    compras_anteriores: list[CompraAnteriorOut] = []  # histórico do BNDV, sem valores


# ---------- BNDV (sistema anterior): app/importacao_bndv.py


class BndvResumo(BaseModel):
    """O que a importação faz (prévia) ou fez (`gravado`). Só contagens: nada pessoal."""

    abas: list[str]  # abas reconhecidas, com o número de linhas
    clientes_novos: int
    clientes_completados: int  # já estavam no sistema (mesmo CPF/CNPJ) e ganham dados vazios
    clientes_iguais: int  # já estavam no sistema, nada a completar
    clientes_sem_documento: int  # CPF/CNPJ inválido no BNDV: entram sem o documento
    compras_novas: int
    compras_ja_importadas: int
    compras_sem_cliente: int  # comprador sem cadastro (ou com nome repetido): fica só o nome
    estoque_para_conferir: int
    estoque_ja_no_sistema: int  # a placa já está num veículo do sistema
    estoque_ja_importado: int
    # compras ligadas a carnês do Asaas (app/cruzamento.py); só para quem vê as importadas
    compras_ligadas_asaas: int = 0
    avisos: list[str]
    gravado: bool


class BndvPendentes(BaseModel):
    pendentes: int  # veículos do BNDV esperando conferência


class CandidatoBndv(BaseModel):
    id: int
    descricao: str
    situacao: Situacao


class ItemEstoqueBndv(BaseModel):
    id: int
    placa: str
    veiculo: str  # descrição do BNDV
    em_compra: bool
    data_entrada: date | None
    decisao: DecisaoEstoqueBndv
    veiculo_id: int | None
    veiculo_descricao: str | None
    sugestao_id: int | None  # veículo do sistema que parece ser o mesmo
    # como entra se for cadastrado como novo
    tipo: TipoVeiculo
    marca: str
    modelo: str


class EstoqueBndvOut(BaseModel):
    itens: list[ItemEstoqueBndv]
    candidatos: list[CandidatoBndv]  # veículos do estoque do sistema sem placa


class LigarBndv(BaseModel):
    veiculo_id: int


class ItemFipe(BaseModel):
    codigo: str
    nome: str


class ListaFipe(BaseModel):
    itens: list[ItemFipe]
    mes: str  # AAAA-MM em que a lista foi buscada
    desatualizado: bool  # a FIPE não respondeu: lista guardada de outro mês


class ValorFipe(BaseModel):
    tipo: TipoVeiculo
    chave: str  # refaz a consulta: "moto:80:11239:2025-1"
    codigo_fipe: str
    valor: Decimal
    mes_referencia: str  # "dezembro de 2026"
    marca: str
    modelo: str
    ano_modelo: int | None
    zero_km: bool
    combustivel: str
    descricao: str
    desatualizado: bool  # a FIPE não respondeu: valor guardado de outro mês


# ---------- Segurança: duas etapas, sessões e exigência por perfil ----------


class SegundaEtapaOut(BaseModel):
    """Senha certa; falta o código do aplicativo (ou um código de recuperação)."""

    segunda_etapa: Literal[True] = True
    minutos: int  # tempo para digitar o código


class CodigoEntrada(BaseModel):
    codigo: Annotated[str, StringConstraints(strip_whitespace=True, min_length=6, max_length=20)]


class SenhaConfirmacao(BaseModel):
    senha: Annotated[str, StringConstraints(min_length=1, max_length=128)]


class SenhaECodigo(SenhaConfirmacao):
    codigo: Annotated[str, StringConstraints(strip_whitespace=True, min_length=6, max_length=20)]


class AtivacaoDoisFatoresOut(BaseModel):
    segredo_legivel: str  # para digitar à mão no aplicativo
    uri: str  # otpauth://... (o mesmo conteúdo do QR code)
    qr_svg: str


class CodigosRecuperacaoOut(BaseModel):
    codigos: list[str]  # mostrados só agora; o banco guarda só o hash


class DoisFatoresOut(BaseModel):
    ativo: bool
    ativo_desde: datetime | None
    exigido: bool
    codigos_restantes: int


class SessaoOut(Modelo):
    id: int
    dispositivo: str
    ip_parcial: str | None
    criada_em: datetime
    ultimo_acesso: datetime
    dois_fatores: bool
    atual: bool = False


class EncerradasOut(BaseModel):
    encerradas: int


class PerfilSegurancaOut(BaseModel):
    perfil: Perfil
    pessoas: int  # ativas
    sem_dois_fatores: int  # ativas sem as duas etapas


class ConfiguracaoSegurancaOut(BaseModel):
    dois_fatores_perfis: list[Perfil]
    perfis: list[PerfilSegurancaOut]


class ConfiguracaoSegurancaEditar(BaseModel):
    dois_fatores_perfis: list[Perfil] = Field(max_length=len(Perfil))


CobrancaDetalhe.model_rebuild()


# ---------- Venda nova: configuração (crediário, garantia) e documentos da venda


class ConfigVendaOut(BaseModel):
    crediario_taxa_mes: Decimal  # % ao mês (Tabela Price); 0 = sem juros
    garantia_dias: int | None
    garantia_km: int | None
    garantia_cobertura: str | None
    garantia_texto: str | None  # "90 dias ou 3.000 km, o que vier primeiro"


class ConfigVendaEditar(BaseModel):
    crediario_taxa_mes: Annotated[Decimal, Field(ge=0, le=10, decimal_places=2)]
    garantia_dias: int | None = Field(None, ge=1, le=3650)
    garantia_km: int | None = Field(None, ge=1, le=1_000_000)
    garantia_cobertura: TextoOpcional = Field(None, max_length=300)


TipoDocumentoVenda = Literal["contrato", "recibo", "garantia", "responsabilidade", "devolucao"]
TipoModeloDocumento = Literal[
    "contrato", "recibo", "garantia", "responsabilidade", "devolucao", "notificacao"
]


class DocumentoVendaOut(BaseModel):
    tipo: TipoDocumentoVenda
    titulo: str
    venda_id: int
    veiculo_id: int
    parte_id: int | None  # recibo de uma entrada
    cancelada: bool
    modelo: str
    provisorio: bool  # sai com a faixa "MODELO PROVISÓRIO"
    modelo_id: int | None  # o modelo usado (None = provisório do sistema)
    modelo_nome: str
    # padrão primeiro; o provisório sempre por último. Vazio para quem não escolhe modelo
    # (só dono e gerente escolhem; os outros perfis emitem com o modelo em uso)
    opcoes: list[OpcaoModeloOut]
    emitido: EmissaoOut | None = None  # a última via emitida
    usa_emitido: bool = False  # o texto é o da última via emitida (não o do modelo hoje)
    em_uso_nome: str = ""  # o modelo em uso hoje (ou o provisório)
    difere_do_em_uso: bool = False  # o texto mostrado não é o do modelo em uso hoje
    tipos: list[TipoDocumentoVenda] = []  # os documentos que esta venda tem
    valores: dict[str, str | None]  # da venda; os da loja a página preenche (LOJA_*)
    variaveis: dict[str, str]


# ---------- Biblioteca de modelos de documentos (Configurações → Modelos de documentos)

NomeModelo = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=120)]
TextoModelo = Annotated[str, StringConstraints(min_length=1, max_length=100_000)]


class LacunaOut(BaseModel):
    linha: int  # 1, 2, 3… (linha do texto)
    coluna: int  # onde o trecho começa na linha (0, 1, 2…)
    trecho: str  # "[NOME DO COMPRADOR]", "<<CPF>>", "XXXXX", "______"
    campo: str | None  # campo sugerido para trocar (None: não dá para adivinhar)
    antes: str  # palavras antes do trecho na linha ("…residente em "), para conferir
    depois: str  # palavras depois (", telefone…")


class AnaliseModeloOut(BaseModel):
    desconhecidas: list[str]  # {campo} que o sistema não conhece (a gravação recusa)
    ausentes: list[str]  # campos importantes do tipo que o texto não usa (só aviso)
    lacunas: list[LacunaOut]  # trechos com cara de lacuna (só sugestão; podem ficar)
    negrito_sem_fechar: list[int]  # linhas com ** sem par
    usadas: list[str]  # campos conhecidos usados no texto


class ModeloOut(BaseModel):
    id: int
    tipo: TipoModeloDocumento
    nome: str
    texto: str
    padrao: bool
    arquivado: bool
    provisorio: bool  # o texto tem a faixa "MODELO PROVISÓRIO" (cópia do provisório)
    origem: OrigemModelo  # escrito | word | texto
    arquivo_nome: str | None
    baseado_em_id: int | None
    baseado_em_nome: str | None = None  # cópia de qual modelo ("Duplicar")
    foi_padrao_em: datetime | None
    texto_alterado_em: datetime | None = None  # última mudança do nome ou do texto
    pode_excluir: bool  # nunca foi padrão nem saiu em documento
    criado_por: PessoaRef | None
    criado_em: datetime
    atualizado_em: datetime
    analise: AnaliseModeloOut


class TipoModelosOut(BaseModel):
    tipo: TipoModeloDocumento
    titulo: str
    descricao: str
    variaveis: dict[str, str]
    importantes: list[str]
    provisorio_texto: str  # o provisório do sistema (não editável; base para começar)
    padrao_id: int | None  # None = vale o provisório
    modelos: list[ModeloOut]  # padrão, ativos (recentes primeiro), arquivados


class BibliotecaModelosOut(BaseModel):
    tipos: list[TipoModelosOut]


class ModeloCriar(BaseModel):
    tipo: TipoModeloDocumento
    nome: NomeModelo
    texto: TextoModelo
    origem: OrigemModelo = OrigemModelo.escrito
    arquivo_nome: TextoOpcional = Field(None, max_length=200)
    padrao: bool = False  # já tornar padrão ao salvar


class ModeloEditar(BaseModel):
    nome: NomeModelo | None = None
    texto: TextoModelo | None = None


class ModeloDuplicar(BaseModel):
    nome: NomeModelo | None = None  # padrão: "<nome> (cópia)"


class ImportacaoModeloOut(BaseModel):
    """Texto lido do arquivo, ainda não salvo: a tela abre no editor e salva com POST."""

    tipo: TipoModeloDocumento
    texto: str
    origem: OrigemModelo  # word | texto
    arquivo_nome: str
    nome_sugerido: str
    avisos: list[str]
    analise: AnaliseModeloOut


class PreviaModeloEntrada(BaseModel):
    tipo: TipoModeloDocumento
    texto: Annotated[str, StringConstraints(max_length=100_000)]
    venda_id: int | None = None  # None = exemplo ilustrativo


class PreviaModeloOut(BaseModel):
    tipo: TipoModeloDocumento
    titulo: str
    modelo: str
    provisorio: bool
    ilustrativo: bool  # valores de exemplo (sem venda escolhida): a tela marca
    venda_id: int | None
    valores: dict[str, str | None]  # os da loja a página preenche (LOJA_*)
    variaveis: dict[str, str]
    analise: AnaliseModeloOut


class VendaParaPreviaOut(BaseModel):
    id: int
    data_venda: date
    comprador: str
    veiculo: str
    cancelada: bool


# ---------- Minha área (área pessoal: só a própria pessoa vê) ----------


class CategoriaPessoalOut(BaseModel):
    id: int
    tipo: TipoPessoal
    nome: str
    ativa: bool
    ordem: int
    usos: int  # lançamentos + recorrentes (com uso, só desativa)


class CategoriaPessoalCriar(BaseModel):
    tipo: TipoPessoal
    nome: Texto60


class CategoriaPessoalEditar(BaseModel):
    nome: Texto60 | None = None
    ativa: bool | None = None


class VeiculoPessoalRef(BaseModel):
    id: int
    descricao: str
    tipo: TipoVeiculoPessoal


class VeiculoPessoalCriar(BaseModel):
    tipo: TipoVeiculoPessoal = TipoVeiculoPessoal.carro
    descricao: Texto = Field(max_length=120)
    placa: Placa = None
    ano: int | None = Field(None, ge=1900, le=2100)
    cor: TextoOpcional = Field(None, max_length=40)
    observacao: TextoOpcional = Field(None, max_length=2000)


class VeiculoPessoalEditar(BaseModel):
    """Só os campos enviados mudam (null em placa/ano/cor/observação limpa)."""

    tipo: TipoVeiculoPessoal | None = None
    descricao: (
        Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=120)]
        | None
    ) = None
    placa: Placa = None
    ano: int | None = Field(None, ge=1900, le=2100)
    cor: TextoOpcional = Field(None, max_length=40)
    observacao: TextoOpcional = Field(None, max_length=2000)
    ativo: bool | None = None


class LancamentoPessoalOut(BaseModel):
    id: int
    tipo: TipoPessoal
    categoria: PessoaRef
    veiculo: VeiculoPessoalRef | None
    item_veiculo: ItemVeiculoPessoal | None
    descricao: str
    valor: Decimal
    competencia: str  # AAAA-MM
    vencimento: date | None
    data_pagamento: date | None  # pago / recebido em
    quitado: bool
    atrasado: bool  # pendente e com vencimento antes de hoje
    dias_para_vencer: int | None  # pendente com vencimento: negativo = vencido há N dias
    observacao: str | None
    comprovante: bool
    comprovante_nome: str | None
    recorrente_id: int | None


class LancamentoPessoalCriar(BaseModel):
    tipo: TipoPessoal = TipoPessoal.despesa
    categoria_id: int | None = None  # vazio só com veículo: vai para "Veículos"
    veiculo_id: int | None = None
    item_veiculo: ItemVeiculoPessoal | None = None
    descricao: Texto = Field(max_length=200)
    valor: ValorPositivo
    vencimento: date | None = None
    data_pagamento: date | None = None  # vazia = a pagar / a receber
    observacao: TextoOpcional = Field(None, max_length=2000)


class LancamentoPessoalEditar(BaseModel):
    """Só os campos enviados mudam. `data_pagamento: null` volta para "a pagar"."""

    categoria_id: int | None = None
    veiculo_id: int | None = None
    item_veiculo: ItemVeiculoPessoal | None = None
    descricao: Texto200 | None = None
    valor: ValorPositivo | None = None
    vencimento: date | None = None
    data_pagamento: date | None = None
    observacao: TextoOpcional = Field(None, max_length=2000)


class RecorrentePessoalOut(BaseModel):
    id: int
    tipo: TipoPessoal
    categoria: PessoaRef
    veiculo: VeiculoPessoalRef | None
    item_veiculo: ItemVeiculoPessoal | None
    descricao: str
    valor: Decimal
    dia: int
    observacao: str | None
    inicio: str
    fim: str | None
    ativa: bool
    proxima: str | None  # próximo mês que será lançado (None = pausada ou encerrada)


class RecorrentePessoalCriar(BaseModel):
    tipo: TipoPessoal = TipoPessoal.despesa
    categoria_id: int | None = None
    veiculo_id: int | None = None
    item_veiculo: ItemVeiculoPessoal | None = None
    descricao: Texto = Field(max_length=200)
    valor: ValorPositivo
    dia: int = Field(ge=1, le=31)
    inicio: Mes | None = None  # padrão: este mês
    fim: Mes | None = None
    observacao: TextoOpcional = Field(None, max_length=2000)


class RecorrentePessoalEditar(BaseModel):
    categoria_id: int | None = None
    veiculo_id: int | None = None
    item_veiculo: ItemVeiculoPessoal | None = None
    descricao: Texto200 | None = None
    valor: ValorPositivo | None = None
    dia: int | None = Field(None, ge=1, le=31)
    fim: Mes | None = None
    observacao: TextoOpcional = Field(None, max_length=2000)
    ativa: bool | None = None


class TotaisPessoais(BaseModel):
    entradas: Decimal
    recebido: Decimal
    a_receber: Decimal
    saidas: Decimal
    pago: Decimal
    a_pagar: Decimal
    vencido: Decimal
    saldo_previsto: Decimal  # entradas − saídas do mês
    saldo_realizado: Decimal  # recebido − pago


class LancamentosPessoaisOut(BaseModel):
    mes: str
    hoje: date
    itens: list[LancamentoPessoalOut]  # do mês, com os filtros
    totais: TotaisPessoais  # do mês inteiro, sem filtro


class AlertaPessoal(BaseModel):
    lancamento: LancamentoPessoalOut
    dias: int  # negativo = vencido há N dias
    gravidade: Literal["vencido", "hoje", "semana", "quinzena"]


class AlertasPessoaisOut(BaseModel):
    quantidade: int  # o número do menu
    urgentes: int  # vencidos e de hoje
    itens: list[AlertaPessoal]


class TotalCategoriaPessoal(BaseModel):
    categoria: PessoaRef
    total: Decimal
    quantidade: int


class MesPessoal(BaseModel):
    mes: str
    entradas: Decimal
    saidas: Decimal


class VeiculoResumoPessoal(BaseModel):
    veiculo: VeiculoPessoalRef
    gasto_no_ano: Decimal
    proximo: LancamentoPessoalOut | None  # o próximo item pendente (IPVA, seguro…)


class ResumoPessoalOut(BaseModel):
    mes: str
    hoje: date
    totais: TotaisPessoais
    anterior: TotaisPessoais  # mês anterior, para comparar
    saidas_por_categoria: list[TotalCategoriaPessoal]
    entradas_por_categoria: list[TotalCategoriaPessoal]
    por_mes: list[MesPessoal]  # últimos 6 meses
    alertas: AlertasPessoaisOut
    proximos: list[LancamentoPessoalOut]  # pendentes que vencem nos próximos 30 dias
    veiculos: list[VeiculoResumoPessoal]
    vazio: bool  # a pessoa ainda não lançou nada (primeira visita)


class ItemVeiculoTotal(BaseModel):
    item: ItemVeiculoPessoal | None
    total: Decimal


class VeiculoPessoalOut(BaseModel):
    id: int
    tipo: TipoVeiculoPessoal
    descricao: str
    placa: str | None
    ano: int | None
    cor: str | None
    observacao: str | None
    ativo: bool
    gasto_no_ano: Decimal
    gasto_total: Decimal
    pendentes: int


class VeiculoPessoalDetalhe(VeiculoPessoalOut):
    lancamentos: list[LancamentoPessoalOut]  # do mais novo para o mais antigo
    por_item_no_ano: list[ItemVeiculoTotal]
    proximos: list[LancamentoPessoalOut]


class EventoPessoalOut(Modelo):
    id: int
    acao: str
    entidade: str
    entidade_id: int | None
    resumo: str | None
    alteracoes: dict | None
    criado_em: datetime


class ApagarAreaPessoal(BaseModel):
    senha: str
    confirmacao: str  # tem de ser "APAGAR"


# ---------- Avisos do sistema e resumo da semana (sino e "Sua semana") ----------


class AvisoSistema(BaseModel):
    """Algo que pede atenção agora. Calculado na hora (não é gravado), já filtrado pelo perfil."""

    chave: str  # estável entre aberturas (a tela marca o que a pessoa já viu)
    gravidade: Literal["vermelho", "amarelo", "info"]
    titulo: str
    texto: str
    link: str | None = None
    pergunta: str | None = None  # sugestão para perguntar ao assistente sobre o aviso


class NumeroSemana(BaseModel):
    chave: str
    rotulo: str
    valor: Decimal
    formato: Literal["moeda", "numero"]
    anterior: Decimal | None = None  # mesmo número nos 7 dias anteriores (para comparar)
    link: str | None = None
    detalhe: str | None = None


class ResumoSemana(BaseModel):
    inicio: date
    fim: date
    nome: str
    numeros: list[NumeroSemana]
    destaques: list[str]
    avisos: list[AvisoSistema]
    perguntas: list[str]  # sugestões para o assistente, conforme o perfil
    ilustrativo: bool = False  # há cobrança de demonstração nos números


# ---------- Histórico do Asaas (espelho da conta, só leitura) ----------


class AsaasSincronizacaoOut(Modelo):
    id: int
    situacao: Literal["rodando", "ok", "erro"]
    iniciada_em: datetime
    terminada_em: datetime | None
    por_nome: str | None = None  # vazio = agendador
    clientes: int | None
    cobrancas: int | None
    erro: str | None


class AsaasTotal(BaseModel):
    quantidade: int
    valor: Decimal


class AsaasHistoricoResumo(BaseModel):
    configurado: bool  # há chave do Asaas no servidor
    sandbox: bool
    ultima: AsaasSincronizacaoOut | None  # a mais recente (qualquer situação)
    ultima_ok: AsaasSincronizacaoOut | None
    clientes: int
    cobrancas: int
    # recebida | a_vencer | vencida | estornada | excluida | outra
    por_grupo: dict[str, AsaasTotal]
    fora_do_sistema: AsaasTotal  # cobranças que não são parcela de carnê criado pelo sistema
    primeira_cobranca: date | None
    ultima_cobranca: date | None


class AsaasMes(BaseModel):
    mes: str  # AAAA-MM
    recebido: Decimal  # pago neste mês (data do pagamento)
    a_receber: Decimal  # vence neste mês e não foi pago (a vencer ou vencido)


class AsaasClienteResumo(BaseModel):
    id: str
    nome: str
    cpf_cnpj: str | None
    telefone: str | None
    excluido: bool
    cobrancas: int
    recebido: Decimal
    a_vencer: Decimal
    vencido: Decimal
    vencidas: int
    ultimo_vencimento: date | None
    cliente_sistema_id: int | None  # o mesmo cliente no sistema (Cliente.asaas_id)


class AsaasClientesPagina(BaseModel):
    total: int
    itens: list[AsaasClienteResumo]


class AsaasCobrancaOut(BaseModel):
    id: str
    cliente_id: str | None
    cliente_nome: str | None = None
    parcelamento_id: str | None
    numero_parcela: int | None
    total_parcelas: int | None = None
    valor: Decimal | None
    valor_liquido: Decimal | None
    status: str | None
    status_texto: str
    grupo: str
    forma: str | None
    vencimento: date | None
    pago_em: date | None
    criada_em: date | None
    descricao: str | None
    link_fatura: str | None
    excluida: bool
    venda_id: int | None  # parcela de carnê criado pelo sistema


class AsaasCarne(BaseModel):
    parcelamento_id: str | None  # vazio = cobranças avulsas
    descricao: str | None
    parcelas: list[AsaasCobrancaOut]
    valor_total: Decimal
    recebido: Decimal
    em_aberto: Decimal
    vencido: Decimal
    venda_id: int | None


class AsaasClienteDetalhe(BaseModel):
    id: str
    nome: str
    cpf_cnpj: str | None
    email: str | None
    telefone: str | None
    celular: str | None
    cadastrado_em: date | None
    excluido: bool
    cliente_sistema_id: int | None
    carnes: list[AsaasCarne]


class AsaasCobrancasPagina(BaseModel):
    total: int
    soma: Decimal
    itens: list[AsaasCobrancaOut]


class ImportacaoVeiculo(BaseModel):
    tipo: TipoVeiculo
    marca: str
    modelo: str
    ano: int | None
    placa: str | None
    identificado: bool  # achou marca/modelo na descrição da cobrança


class ImportacaoItem(BaseModel):
    chave: str  # id do parcelamento no Asaas, ou "avulsas:<cliente>"
    avulsas: bool
    cliente_nome: str
    cpf_cnpj: str | None
    cliente_sistema_id: int | None  # o cliente já existe no sistema (fica o mesmo)
    descricao: str | None
    veiculo: ImportacaoVeiculo
    parcelas: int
    valor_total: Decimal
    recebido: Decimal
    em_aberto: Decimal
    vencido: Decimal
    primeiro_vencimento: date | None
    ultimo_vencimento: date | None
    acrescenta_venda_id: int | None  # carnê já importado: só entram as parcelas novas


class ImportacaoPrevia(BaseModel):
    carnes: int
    parcelas: int
    em_aberto: Decimal
    vencido: Decimal
    veiculos_identificados: int
    ja_importadas: int  # vendas importadas que já estão no sistema
    pode_importar: bool
    # Até a TI liberar, só quem tem a chave do histórico do Asaas vê as vendas importadas e a
    # régua não corre nelas.
    liberadas_em: datetime | None
    liberadas_por: str | None
    itens: list[ImportacaoItem]


class ImportacaoPedido(BaseModel):
    chaves: list[Annotated[str, Field(max_length=80)]] | None = Field(None, max_length=5000)


class ImportacaoResultado(BaseModel):
    vendas: int
    acrescentadas: int
    parcelas: int
    ligadas_bndv: int = 0  # compras do BNDV ligadas aos carnês (app/cruzamento.py)
    erros: list[str]
