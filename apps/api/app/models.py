"""Modelos do banco.

Dinheiro é sempre Numeric(12, 2) / Decimal. Enums são gravados como texto (sem tipo
nativo do Postgres) para que novos valores não exijam migração de tipo.
"""

import enum
from datetime import date, datetime, time
from decimal import Decimal

from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    String,
    Text,
    Time,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy import Enum as SAEnum
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db import Base


class Perfil(enum.StrEnum):
    dono = "dono"
    gerente = "gerente"
    financeiro = "financeiro"
    vendedor = "vendedor"


class TipoVeiculo(enum.StrEnum):
    moto = "moto"
    carro = "carro"


class Situacao(enum.StrEnum):
    """Etapas da linha do veículo (contrato, cláusula 1, item 4)."""

    compra = "compra"
    documentacao = "documentacao"
    preparacao = "preparacao"
    a_venda = "a_venda"
    vendido = "vendido"
    pos_venda = "pos_venda"
    concluido = "concluido"


SITUACOES_EM_ESTOQUE = (
    Situacao.compra,
    Situacao.documentacao,
    Situacao.preparacao,
    Situacao.a_venda,
)
SITUACOES_VENDIDO = (Situacao.vendido, Situacao.pos_venda, Situacao.concluido)


class TipoCusto(enum.StrEnum):
    manutencao = "manutencao"
    documentacao = "documentacao"
    debito = "debito"  # IPVA, licenciamento, multas pagos pela loja
    outro = "outro"


class FormaPagamento(enum.StrEnum):
    a_vista = "a_vista"
    financiado_banco = "financiado_banco"
    parcelado_loja = "parcelado_loja"


class RegraComissao(enum.StrEnum):
    percentual_lucro = "percentual_lucro"
    percentual_venda = "percentual_venda"
    valor_fixo = "valor_fixo"


class StatusVenda(enum.StrEnum):
    ativa = "ativa"
    cancelada = "cancelada"


class StatusComissao(enum.StrEnum):
    pendente = "pendente"
    paga = "paga"
    cancelada = "cancelada"


class Semaforo(enum.StrEnum):
    """Resultado do laudo de procedência."""

    verde = "verde"  # nada consta
    amarelo = "amarelo"  # ponto de atenção
    vermelho = "vermelho"  # restrição encontrada


def _enum(tipo: type[enum.Enum]) -> SAEnum:
    return SAEnum(
        tipo, native_enum=False, length=30, values_callable=lambda e: [m.value for m in e]
    )


Dinheiro = Numeric(12, 2)
Percentual = Numeric(5, 2)


class Usuario(Base):
    __tablename__ = "usuarios"

    id: Mapped[int] = mapped_column(primary_key=True)
    nome: Mapped[str] = mapped_column(String(120))
    email: Mapped[str] = mapped_column(String(255), unique=True)
    senha_hash: Mapped[str] = mapped_column(String(255))
    perfil: Mapped[Perfil] = mapped_column(_enum(Perfil))
    ativo: Mapped[bool] = mapped_column(Boolean, default=True, server_default=text("true"))
    # Módulo "gastos pessoais investidos na loja": só o dono e quem ele habilitar.
    acesso_aportes: Mapped[bool] = mapped_column(
        Boolean, default=False, server_default=text("false")
    )
    # "Minha área": área pessoal da pessoa (despesas, receitas e veículos dela, sem relação com a
    # loja). Liberada pelo dono; só a própria pessoa vê o que está lá (nem o dono).
    acesso_area_pessoal: Mapped[bool] = mapped_column(
        Boolean, default=False, server_default=text("false")
    )
    # Histórico do Asaas e vendas importadas (08/12/2026): por enquanto só a conta de TI vê,
    # importa e libera para a equipe (`Configuracao.asaas_importadas_liberadas_em`).
    acesso_historico_asaas: Mapped[bool] = mapped_column(
        Boolean, default=False, server_default=text("false")
    )
    # Regra de comissão do vendedor (nula = não gera comissão).
    comissao_regra: Mapped[RegraComissao | None] = mapped_column(_enum(RegraComissao))
    comissao_valor: Mapped[Decimal | None] = mapped_column(Dinheiro)
    # Incrementado ao trocar senha/desativar: invalida as sessões abertas.
    versao_sessao: Mapped[int] = mapped_column(Integer, default=1, server_default=text("1"))
    tentativas_login: Mapped[int] = mapped_column(Integer, default=0, server_default=text("0"))
    bloqueado_ate: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    criado_em: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    atualizado_em: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )

    # --- Segurança: verificação em duas etapas (ver app/dois_fatores.py) ---
    dois_fatores: Mapped["DoisFatores | None"] = relationship(
        back_populates="usuario", uselist=False, cascade="all, delete-orphan"
    )

    @property
    def dois_fatores_ativo(self) -> bool:
        return self.dois_fatores is not None and self.dois_fatores.ativo_desde is not None


class Veiculo(Base):
    __tablename__ = "veiculos"
    __table_args__ = (
        Index("ix_veiculos_situacao", "situacao"),
        Index(
            "uq_veiculos_placa", "placa", unique=True, postgresql_where=text("placa IS NOT NULL")
        ),
        Index(
            "uq_veiculos_chassi", "chassi", unique=True, postgresql_where=text("chassi IS NOT NULL")
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    tipo: Mapped[TipoVeiculo] = mapped_column(_enum(TipoVeiculo))
    marca: Mapped[str] = mapped_column(String(60))
    modelo: Mapped[str] = mapped_column(String(120))
    ano_fabricacao: Mapped[int | None] = mapped_column(Integer)
    ano_modelo: Mapped[int | None] = mapped_column(Integer)
    cor: Mapped[str | None] = mapped_column(String(40))
    km: Mapped[int | None] = mapped_column(Integer)
    placa: Mapped[str | None] = mapped_column(String(8))
    chassi: Mapped[str | None] = mapped_column(String(17))
    renavam: Mapped[str | None] = mapped_column(String(11))
    # Vazio = a informar (veículo que entrou antes de a loja saber o valor). Sem ele o veículo
    # não vai "à venda" nem é vendido: o lucro sai dele, e o sistema não chuta.
    valor_compra: Mapped[Decimal | None] = mapped_column(Dinheiro)
    data_compra: Mapped[date | None] = mapped_column(Date)
    preco_venda: Mapped[Decimal | None] = mapped_column(Dinheiro)
    # O site mostra o preço deste veículo? Padrão: não (o cliente pergunta ou manda proposta).
    mostrar_preco: Mapped[bool] = mapped_column(
        Boolean, default=False, server_default=text("false")
    )
    situacao: Mapped[Situacao] = mapped_column(_enum(Situacao), default=Situacao.compra)
    # Quando entrou na situação atual: base do alerta de "parado há muito tempo".
    situacao_desde: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
    observacoes: Mapped[str | None] = mapped_column(Text)
    # Ilustração (desenho com fundo transparente, PNG relativo a UPLOADS_DIR): aparece no site e
    # nas telas enquanto o veículo não tem foto. Não é foto: a primeira foto passa na frente.
    ilustracao: Mapped[str | None] = mapped_column(String(255))
    # O que mostrar sem foto (escolha no cadastro): "automatica" (o desenho enviado ou, sem ele,
    # a silhueta pelo modelo), uma silhueta da lista (`ILUSTRACOES`) ou "nenhuma" (só "Fotos em
    # breve"). A primeira foto sempre passa na frente.
    ilustracao_escolha: Mapped[str] = mapped_column(
        String(20), default="automatica", server_default="automatica"
    )
    # Veículo montado a partir da descrição de um carnê importado do Asaas (venda de antes do
    # sistema): fora do estoque, do quadro e da linha do veículo; só existe para a venda.
    importado: Mapped[bool] = mapped_column(Boolean, default=False, server_default=text("false"))
    # RENAVE: entrada do veículo no estoque da loja (vazia = pendente). Sem integração: a
    # entrada é feita no sistema do RENAVE e a equipe anota aqui.
    renave_entrada_em: Mapped[date | None] = mapped_column(Date)
    renave_entrada_protocolo: Mapped[str | None] = mapped_column(String(40))
    # ---- Avaliação FIPE (app/fipe.py): o que a equipe escolheu na consulta, como referência.
    # `fipe_chave` ("moto:80:11239:2025-1") refaz a mesma consulta nos meses seguintes.
    fipe_codigo: Mapped[str | None] = mapped_column(String(12))
    fipe_valor: Mapped[Decimal | None] = mapped_column(Dinheiro)
    fipe_referencia: Mapped[str | None] = mapped_column(String(30))  # "dezembro de 2026"
    fipe_descricao: Mapped[str | None] = mapped_column(String(200))
    fipe_chave: Mapped[str | None] = mapped_column(String(60))
    criado_em: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    atualizado_em: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )

    custos: Mapped[list["CustoVeiculo"]] = relationship(
        back_populates="veiculo", cascade="all, delete-orphan", order_by="CustoVeiculo.id"
    )
    fotos: Mapped[list["FotoVeiculo"]] = relationship(
        back_populates="veiculo",
        cascade="all, delete-orphan",
        order_by="FotoVeiculo.ordem, FotoVeiculo.id",
    )
    vendas: Mapped[list["Venda"]] = relationship(back_populates="veiculo", order_by="Venda.id")
    laudos: Mapped[list["LaudoProcedencia"]] = relationship(
        back_populates="veiculo", order_by="LaudoProcedencia.id.desc()"
    )
    debitos: Mapped[list["DebitoVeiculo"]] = relationship(
        back_populates="veiculo",
        cascade="all, delete-orphan",
        order_by="DebitoVeiculo.prazo, DebitoVeiculo.id",
    )

    @property
    def total_custos(self) -> Decimal:
        return sum((c.valor for c in self.custos), Decimal("0.00"))

    @property
    def custo_total(self) -> Decimal | None:
        """Tudo o que a loja investiu no veículo: compra + custos (None sem valor de compra)."""
        if self.valor_compra is None:
            return None
        return self.valor_compra + self.total_custos

    @property
    def venda_ativa(self) -> "Venda | None":
        return next((v for v in self.vendas if v.status == StatusVenda.ativa), None)

    @property
    def descricao(self) -> str:
        partes = [self.marca, self.modelo]
        if self.ano_modelo:
            partes.append(str(self.ano_modelo))
        if self.placa:
            partes.append(f"({self.placa})")
        return " ".join(partes)


class CustoVeiculo(Base):
    __tablename__ = "custos_veiculo"

    id: Mapped[int] = mapped_column(primary_key=True)
    veiculo_id: Mapped[int] = mapped_column(
        ForeignKey("veiculos.id", ondelete="CASCADE"), index=True
    )
    tipo: Mapped[TipoCusto] = mapped_column(_enum(TipoCusto))
    descricao: Mapped[str] = mapped_column(String(200))
    valor: Mapped[Decimal] = mapped_column(Dinheiro)
    data: Mapped[date] = mapped_column(Date)
    registrado_por_id: Mapped[int | None] = mapped_column(ForeignKey("usuarios.id"))
    criado_em: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

    veiculo: Mapped[Veiculo] = relationship(back_populates="custos")


class FotoVeiculo(Base):
    __tablename__ = "fotos_veiculo"

    id: Mapped[int] = mapped_column(primary_key=True)
    veiculo_id: Mapped[int] = mapped_column(
        ForeignKey("veiculos.id", ondelete="CASCADE"), index=True
    )
    arquivo: Mapped[str] = mapped_column(String(255))  # relativo a UPLOADS_DIR
    miniatura: Mapped[str] = mapped_column(String(255))
    ordem: Mapped[int] = mapped_column(Integer, default=0)
    criado_em: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

    veiculo: Mapped[Veiculo] = relationship(back_populates="fotos")


class Cliente(Base):
    __tablename__ = "clientes"
    __table_args__ = (
        Index(
            "uq_clientes_cpf_cnpj",
            "cpf_cnpj",
            unique=True,
            postgresql_where=text("cpf_cnpj IS NOT NULL"),
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    nome: Mapped[str] = mapped_column(String(160))
    cpf_cnpj: Mapped[str | None] = mapped_column(String(14))  # só dígitos
    telefone: Mapped[str | None] = mapped_column(String(20))  # só dígitos, com DDD
    email: Mapped[str | None] = mapped_column(String(255))
    endereco: Mapped[str | None] = mapped_column(String(255))  # texto livre (cadastros antigos)
    # ---------- Venda nova: endereço do comprador em campos (contrato, Asaas, notificação)
    cep: Mapped[str | None] = mapped_column(String(8))  # só dígitos
    logradouro: Mapped[str | None] = mapped_column(String(160))
    numero: Mapped[str | None] = mapped_column(String(20))
    complemento: Mapped[str | None] = mapped_column(String(80))
    bairro: Mapped[str | None] = mapped_column(String(80))
    cidade: Mapped[str | None] = mapped_column(String(80))
    uf: Mapped[str | None] = mapped_column(String(2))
    # ---------- Vindos do cadastro do BNDV (app/importacao_bndv.py); a tela também edita
    rg: Mapped[str | None] = mapped_column(String(20))
    data_nascimento: Mapped[date | None] = mapped_column(Date)
    telefone2: Mapped[str | None] = mapped_column(String(20))  # só dígitos, com DDD
    como_conheceu: Mapped[str | None] = mapped_column(String(60))  # "Visita loja", "Indicação"
    # Cadastro do mesmo cliente no Asaas (reaproveitado nas próximas vendas parceladas).
    asaas_id: Mapped[str | None] = mapped_column(String(40))
    # Pediu para não receber cobrança automática (WhatsApp/ligação). A dívida continua;
    # só a equipe fala com ele. Pausa a régua de todas as vendas dele.
    cobranca_optout: Mapped[bool] = mapped_column(
        Boolean, default=False, server_default=text("false")
    )
    criado_em: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    atualizado_em: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )

    @property
    def endereco_completo(self) -> str | None:
        """ "Rua X, 120, apto 2 — Centro, Teresina/PI — CEP 64000-000" a partir dos campos;
        sem eles, o texto livre dos cadastros antigos."""
        rua = ", ".join(p for p in (self.logradouro, self.numero, self.complemento) if p)
        cidade = "/".join(p for p in (self.cidade, self.uf) if p)
        local = ", ".join(p for p in (self.bairro, cidade) if p)
        cep = f"CEP {self.cep[:5]}-{self.cep[5:]}" if self.cep and len(self.cep) == 8 else ""
        partes = [p for p in (rua, local, cep) if p]
        return " — ".join(partes) if partes else self.endereco


class Venda(Base):
    __tablename__ = "vendas"
    __table_args__ = (
        # Um veículo só pode ter uma venda ativa por vez.
        Index(
            "uq_vendas_veiculo_ativa",
            "veiculo_id",
            unique=True,
            postgresql_where=text("status = 'ativa'"),
        ),
        Index("ix_vendas_data", "data_venda"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    veiculo_id: Mapped[int] = mapped_column(ForeignKey("veiculos.id"))
    cliente_id: Mapped[int] = mapped_column(ForeignKey("clientes.id"), index=True)
    vendedor_id: Mapped[int] = mapped_column(ForeignKey("usuarios.id"), index=True)
    registrada_por_id: Mapped[int | None] = mapped_column(ForeignKey("usuarios.id"))
    data_venda: Mapped[date] = mapped_column(Date)
    valor: Mapped[Decimal] = mapped_column(Dinheiro)
    forma: Mapped[FormaPagamento] = mapped_column(_enum(FormaPagamento))
    # Financiado no banco
    banco: Mapped[str | None] = mapped_column(String(80))
    # Entrada (financiado ou parcelado) e plano do parcelado na loja
    entrada: Mapped[Decimal | None] = mapped_column(Dinheiro)
    numero_parcelas: Mapped[int | None] = mapped_column(Integer)
    valor_parcela: Mapped[Decimal | None] = mapped_column(Dinheiro)
    primeiro_vencimento: Mapped[date | None] = mapped_column(Date)
    # Retrato do custo no momento da venda: lucro = valor − valor_compra − total_custos
    valor_compra: Mapped[Decimal] = mapped_column(Dinheiro)
    total_custos: Mapped[Decimal] = mapped_column(Dinheiro)
    lucro: Mapped[Decimal] = mapped_column(Dinheiro)
    # Venda importada do Asaas (carnê de antes do sistema, app/importacao_asaas.py): entra na
    # cobrança, mas não no faturamento, lucro, comissões, metas nem na linha do veículo. Sem
    # valor de compra nem vendedor de verdade (valor_compra/lucro ficam 0 e não aparecem).
    importada: Mapped[bool] = mapped_column(Boolean, default=False, server_default=text("false"))
    # Imposto estimado sobre a margem (venda − compra), com a alíquota do dia da baixa.
    # Não entra em `lucro` (base da comissão): lucro líquido = lucro − imposto.
    imposto_aliquota: Mapped[Decimal] = mapped_column(
        Percentual, default=Decimal("0"), server_default=text("0")
    )
    imposto: Mapped[Decimal] = mapped_column(
        Dinheiro, default=Decimal("0"), server_default=text("0")
    )
    status: Mapped[StatusVenda] = mapped_column(_enum(StatusVenda), default=StatusVenda.ativa)
    cancelada_em: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    cancelada_por_id: Mapped[int | None] = mapped_column(ForeignKey("usuarios.id"))
    motivo_cancelamento: Mapped[str | None] = mapped_column(String(300))
    observacoes: Mapped[str | None] = mapped_column(Text)
    # Venda nova: preço anunciado no dia da venda (desconto ou acréscimo no contrato e na tela)
    preco_anunciado: Mapped[Decimal | None] = mapped_column(Dinheiro)
    # Entrega do veículo ao comprador (termo de responsabilidade): data e hora em que o
    # comprador passa a responder pelo veículo. Venda registrada no dia: o momento do registro;
    # venda com data passada: vazio até alguém informar. km na entrega: o do cadastro na venda.
    entregue_em: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    km_entrega: Mapped[int | None] = mapped_column(Integer)
    criado_em: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    atualizado_em: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )

    veiculo: Mapped[Veiculo] = relationship(back_populates="vendas")
    cliente: Mapped[Cliente] = relationship()
    vendedor: Mapped[Usuario] = relationship(foreign_keys=[vendedor_id])
    comissao: Mapped["Comissao | None"] = relationship(back_populates="venda", uselist=False)
    cobranca: Mapped["Cobranca | None"] = relationship(back_populates="venda", uselist=False)
    # Venda nova: as partes que somam o valor (entradas, troca, financiamento, parcelado)
    pagamentos: Mapped[list["VendaPagamento"]] = relationship(
        back_populates="venda",
        cascade="all, delete-orphan",
        order_by="VendaPagamento.ordem, VendaPagamento.id",
    )
    # Venda cancelada: dados da devolução do veículo (termo de devolução / distrato)
    devolucao: Mapped["DevolucaoVenda | None"] = relationship(
        back_populates="venda", uselist=False, cascade="all, delete-orphan"
    )


class Comissao(Base):
    __tablename__ = "comissoes"

    id: Mapped[int] = mapped_column(primary_key=True)
    venda_id: Mapped[int] = mapped_column(ForeignKey("vendas.id"), unique=True)
    vendedor_id: Mapped[int] = mapped_column(ForeignKey("usuarios.id"), index=True)
    # Retrato da regra do vendedor no momento da venda
    regra: Mapped[RegraComissao] = mapped_column(_enum(RegraComissao))
    regra_valor: Mapped[Decimal] = mapped_column(Dinheiro)
    valor: Mapped[Decimal] = mapped_column(Dinheiro)
    status: Mapped[StatusComissao] = mapped_column(
        _enum(StatusComissao), default=StatusComissao.pendente
    )
    paga_em: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # Comissão paga e a venda cancelada depois: o dinheiro já saiu. Fica em aviso até alguém
    # registrar o acerto (devolvida, descontada de outra comissão ou mantida pela loja).
    acerto_em: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    acerto_forma: Mapped[str | None] = mapped_column(String(20))
    acerto_obs: Mapped[str | None] = mapped_column(String(300))
    acerto_por_id: Mapped[int | None] = mapped_column(ForeignKey("usuarios.id"))
    criado_em: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    atualizado_em: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )

    venda: Mapped[Venda] = relationship(back_populates="comissao")
    vendedor: Mapped[Usuario] = relationship(foreign_keys=[vendedor_id])
    acerto_por: Mapped[Usuario | None] = relationship(foreign_keys=[acerto_por_id])


class Aporte(Base):
    """Gastos pessoais do dono investidos na loja."""

    __tablename__ = "aportes"

    id: Mapped[int] = mapped_column(primary_key=True)
    data: Mapped[date] = mapped_column(Date)
    valor: Mapped[Decimal] = mapped_column(Dinheiro)
    descricao: Mapped[str] = mapped_column(String(200))
    registrado_por_id: Mapped[int | None] = mapped_column(ForeignKey("usuarios.id"))
    criado_em: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

    registrado_por: Mapped[Usuario | None] = relationship()


class Configuracao(Base):
    """Ajustes da loja feitos pelo dono na tela. Linha única (id = 1)."""

    __tablename__ = "configuracao"

    id: Mapped[int] = mapped_column(primary_key=True)
    # Alíquota (%) do imposto estimado sobre a margem de cada venda. 0 = não calcula.
    imposto_margem_aliquota: Mapped[Decimal] = mapped_column(
        Percentual, default=Decimal("0"), server_default=text("0")
    )
    # Régua de cobrança: só dispara nestes dias da semana (0 = segunda … 6 = domingo), fora
    # dos feriados e dentro do horário (hora cheia, fuso da loja; fim exclusivo).
    cobranca_dias_semana: Mapped[list[int]] = mapped_column(
        JSONB, default=lambda: [0, 1, 2, 3, 4], server_default=text("'[0, 1, 2, 3, 4]'::jsonb")
    )
    cobranca_hora_inicio: Mapped[int] = mapped_column(Integer, default=9, server_default=text("9"))
    cobranca_hora_fim: Mapped[int] = mapped_column(Integer, default=18, server_default=text("18"))
    cobranca_feriados: Mapped[list[str]] = mapped_column(
        JSONB, default=list, server_default=text("'[]'::jsonb")
    )  # "AAAA-MM-DD"
    # As etapas padrão da régua já foram criadas (se o dono apagar todas, não voltam sozinhas).
    regua_criada: Mapped[bool] = mapped_column(Boolean, default=False, server_default=text("false"))
    # Encargos enviados ao Asaas em cada carnê novo (vazio = não envia). O carnê guarda uma
    # fotografia dos valores do dia em que foi criado (ver `Cobranca`).
    cobranca_multa_percentual: Mapped[Decimal | None] = mapped_column(Percentual)  # até 2%
    cobranca_juros_mes_percentual: Mapped[Decimal | None] = mapped_column(Percentual)
    cobranca_desconto_tipo: Mapped[str | None] = mapped_column(String(12))  # percentual | fixo
    cobranca_desconto_valor: Mapped[Decimal | None] = mapped_column(Dinheiro)
    cobranca_desconto_dias: Mapped[int | None] = mapped_column(Integer)  # 0 = até o vencimento
    # Política de renegociação (a alçada da equipe; fora dela, o dono aprova)
    acordo_max_parcelas: Mapped[int] = mapped_column(Integer, default=6, server_default=text("6"))
    acordo_divisao: Mapped[str] = mapped_column(
        String(20), default="mensal", server_default=text("'mensal'")
    )  # mensal | fim_do_carne
    acordo_desconto_max_encargos: Mapped[Decimal] = mapped_column(
        Percentual, default=Decimal("50.00"), server_default=text("50")
    )  # % dos juros/multa (nunca do principal)
    acordo_entrada_minima: Mapped[Decimal] = mapped_column(
        Percentual, default=Decimal("20.00"), server_default=text("20")
    )  # % do total do acordo
    acordo_intervalo_meses: Mapped[int] = mapped_column(
        Integer, default=6, server_default=text("6")
    )  # no máximo 1 acordo por contrato a cada N meses
    acordo_dias_quebra: Mapped[int] = mapped_column(
        Integer, default=3, server_default=text("3")
    )  # parcela do acordo vencida há N dias = acordo quebrado
    # Vendas importadas do Asaas: até alguém da TI liberar, só quem tem a chave do histórico
    # do Asaas as vê, e a régua não corre nelas (pedido de 08/12/2026).
    asaas_importadas_liberadas_em: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    asaas_importadas_liberadas_por_id: Mapped[int | None] = mapped_column(
        ForeignKey("usuarios.id", ondelete="SET NULL")
    )
    atualizado_em: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )


class LaudoProcedencia(Base):
    """Laudo da consulta de procedência pela placa, guardado no histórico do veículo.

    `veiculo_id` fica vazio quando a placa é consultada antes da compra; ao cadastrar o
    veículo com a mesma placa, os laudos são ligados a ele.
    """

    __tablename__ = "laudos_procedencia"

    id: Mapped[int] = mapped_column(primary_key=True)
    veiculo_id: Mapped[int | None] = mapped_column(
        ForeignKey("veiculos.id", ondelete="SET NULL"), index=True
    )
    placa: Mapped[str] = mapped_column(String(8), index=True)
    provedor: Mapped[str] = mapped_column(String(40))
    # True quando veio do provedor de demonstração: nunca vale como laudo de verdade.
    ilustrativo: Mapped[bool] = mapped_column(Boolean, default=False, server_default=text("false"))
    semaforo: Mapped[Semaforo] = mapped_column(_enum(Semaforo))
    dados: Mapped[dict] = mapped_column(JSONB)
    consultado_por_id: Mapped[int | None] = mapped_column(ForeignKey("usuarios.id"))
    criado_em: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

    veiculo: Mapped[Veiculo | None] = relationship(back_populates="laudos")
    consultado_por: Mapped[Usuario | None] = relationship()


class ContagemSite(Base):
    """Visitas e cliques no WhatsApp do site, somados por veículo e por dia.

    Só números: nada de IP, navegador ou qualquer outro dado de quem visitou. Fica fora do
    audit log de propósito (`app/audit.py` só registra as tabelas de `ENTIDADES`): é contagem,
    não alteração de negócio. Origem do clique: cartão da vitrine, página do veículo ou
    "Monte sua proposta".
    """

    __tablename__ = "contagem_site"
    __table_args__ = (Index("ix_contagem_site_dia", "dia"),)

    veiculo_id: Mapped[int] = mapped_column(
        ForeignKey("veiculos.id", ondelete="CASCADE"), primary_key=True
    )
    dia: Mapped[date] = mapped_column(Date, primary_key=True)  # no fuso da loja
    visualizacoes: Mapped[int] = mapped_column(Integer, default=0, server_default=text("0"))
    cliques_cartao: Mapped[int] = mapped_column(Integer, default=0, server_default=text("0"))
    cliques_pagina: Mapped[int] = mapped_column(Integer, default=0, server_default=text("0"))
    cliques_proposta: Mapped[int] = mapped_column(Integer, default=0, server_default=text("0"))


# ---------- Cobrança (venda parcelada na loja) ----------


class StatusCobranca(enum.StrEnum):
    """Situação do carnê da venda no Asaas."""

    aguardando = "aguardando"  # gravado aqui; o carnê ainda vai ser criado no Asaas
    pendente_dados = "pendente_dados"  # falta o CPF/CNPJ do comprador
    erro = "erro"  # o Asaas recusou ou não respondeu: dá para tentar de novo
    criada = "criada"  # carnê criado no Asaas (ou ilustrativo, no seed --demo)
    cancelada = "cancelada"  # venda cancelada


class SituacaoParcela(enum.StrEnum):
    aberta = "aberta"  # a vencer
    vencida = "vencida"
    paga = "paga"  # recebida ou confirmada no Asaas
    estornada = "estornada"
    cancelada = "cancelada"  # removida no Asaas ou venda cancelada


PARCELA_EM_ABERTO = (SituacaoParcela.aberta, SituacaoParcela.vencida)


class AcaoEtapa(enum.StrEnum):
    mensagem = "mensagem"  # lembrete/cobrança ao cliente pelo canal (WhatsApp, quando ligado)
    ligacao = "ligacao"  # marca "ligação pendente" (a ligação automática vem depois)
    alerta_interno = "alerta_interno"  # aviso para a equipe, nada vai ao cliente


class Cobranca(Base):
    """O carnê de uma venda parcelada na loja: um por venda."""

    __tablename__ = "cobrancas"

    id: Mapped[int] = mapped_column(primary_key=True)
    venda_id: Mapped[int] = mapped_column(ForeignKey("vendas.id"), unique=True)
    status: Mapped[StatusCobranca] = mapped_column(
        _enum(StatusCobranca), default=StatusCobranca.aguardando
    )
    # Vai como externalReference de cada cobrança no Asaas. Aleatória por carnê: repetir a
    # criação encontra o que já existe (idempotência) e um banco zerado não confunde com
    # cobranças antigas da mesma conta.
    referencia: Mapped[str] = mapped_column(String(40), unique=True)
    # Dados de demonstração (seed --demo): nunca vai ao Asaas.
    ilustrativa: Mapped[bool] = mapped_column(Boolean, default=False, server_default=text("false"))
    asaas_cliente_id: Mapped[str | None] = mapped_column(String(40))
    asaas_parcelamento_id: Mapped[str | None] = mapped_column(String(60))
    tentativas: Mapped[int] = mapped_column(Integer, default=0, server_default=text("0"))
    tentou_em: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    ultimo_erro: Mapped[str | None] = mapped_column(String(500))
    # Pausa manual da régua da venda toda (ex.: alguém da equipe assumiu a conversa).
    regua_pausada: Mapped[bool] = mapped_column(
        Boolean, default=False, server_default=text("false")
    )
    regua_pausada_motivo: Mapped[str | None] = mapped_column(String(200))
    # Fotografia dos encargos da configuração no dia da venda (vazio = não vai ao Asaas).
    # Mudar a configuração depois não altera este carnê.
    multa_percentual: Mapped[Decimal | None] = mapped_column(Percentual)
    juros_mes_percentual: Mapped[Decimal | None] = mapped_column(Percentual)
    desconto_tipo: Mapped[str | None] = mapped_column(String(12))  # percentual | fixo
    desconto_valor: Mapped[Decimal | None] = mapped_column(Dinheiro)
    desconto_dias: Mapped[int | None] = mapped_column(Integer)
    criado_em: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    atualizado_em: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )

    venda: Mapped[Venda] = relationship(back_populates="cobranca")
    parcelas: Mapped[list["Parcela"]] = relationship(
        back_populates="cobranca", cascade="all, delete-orphan", order_by="Parcela.numero"
    )
    acordos: Mapped[list["Acordo"]] = relationship(
        back_populates="cobranca", order_by="Acordo.id", viewonly=True
    )


class Parcela(Base):
    __tablename__ = "parcelas"
    __table_args__ = (
        Index("uq_parcelas_numero", "cobranca_id", "numero", unique=True),
        Index("ix_parcelas_vencimento", "vencimento"),
        Index(
            "uq_parcelas_asaas_id",
            "asaas_id",
            unique=True,
            postgresql_where=text("asaas_id IS NOT NULL"),
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    cobranca_id: Mapped[int] = mapped_column(ForeignKey("cobrancas.id", ondelete="CASCADE"))
    venda_id: Mapped[int] = mapped_column(ForeignKey("vendas.id"), index=True)
    numero: Mapped[int] = mapped_column(Integer)
    vencimento: Mapped[date] = mapped_column(Date)
    valor: Mapped[Decimal] = mapped_column(Dinheiro)
    situacao: Mapped[SituacaoParcela] = mapped_column(
        _enum(SituacaoParcela), default=SituacaoParcela.aberta
    )
    # Espelho do Asaas (a fonte da verdade sobre o que foi pago)
    asaas_id: Mapped[str | None] = mapped_column(String(40))
    asaas_status: Mapped[str | None] = mapped_column(String(40))
    valor_pago: Mapped[Decimal | None] = mapped_column(Dinheiro)
    pago_em: Mapped[date | None] = mapped_column(Date)
    link_fatura: Mapped[str | None] = mapped_column(String(300))
    link_boleto: Mapped[str | None] = mapped_column(String(300))
    linha_digitavel: Mapped[str | None] = mapped_column(String(80))
    pix_copia_cola: Mapped[str | None] = mapped_column(Text)
    pix_atualizado_em: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # Pausas da régua desta parcela
    promessa_ate: Mapped[date | None] = mapped_column(Date)
    promessa_obs: Mapped[str | None] = mapped_column(String(300))
    contestada: Mapped[bool] = mapped_column(Boolean, default=False, server_default=text("false"))
    contestacao_motivo: Mapped[str | None] = mapped_column(String(300))
    # Etapa "ligação" da régua chegou: a ligação automática (voz) vem numa próxima etapa.
    ligacao_pendente: Mapped[bool] = mapped_column(
        Boolean, default=False, server_default=text("false")
    )
    # Juros e multa que o Asaas calculou para a parcela vencida (interestValue). Só o que o
    # Asaas devolve: o sistema não calcula juros para cobrar.
    valor_encargos: Mapped[Decimal | None] = mapped_column(Dinheiro)
    # Renegociação: parcela criada por um acordo (número dentro do acordo; a 1 é a entrada,
    # quando há entrada) ou parcela original que entrou num acordo (cancelada no Asaas).
    acordo_id: Mapped[int | None] = mapped_column(ForeignKey("acordos.id"), index=True)
    acordo_numero: Mapped[int | None] = mapped_column(Integer)
    renegociada_acordo_id: Mapped[int | None] = mapped_column(ForeignKey("acordos.id"))
    criado_em: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    atualizado_em: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )

    cobranca: Mapped[Cobranca] = relationship(back_populates="parcelas")
    venda: Mapped[Venda] = relationship()
    acordo: Mapped["Acordo | None"] = relationship(foreign_keys=[acordo_id])

    @property
    def em_aberto(self) -> bool:
        return self.situacao in PARCELA_EM_ABERTO

    @property
    def valor_atualizado(self) -> Decimal | None:
        """Valor com juros e multa, como o Asaas calculou (None se o Asaas não informou)."""
        if self.em_aberto and self.valor_encargos:
            return self.valor + self.valor_encargos
        return None


class EtapaRegua(Base):
    """Uma etapa da régua de cobrança, editável pelo dono: D−3 lembrete, D0, D+2…"""

    __tablename__ = "regua_etapas"

    id: Mapped[int] = mapped_column(primary_key=True)
    dias: Mapped[int] = mapped_column(Integer, unique=True)  # em relação ao vencimento
    nome: Mapped[str] = mapped_column(String(60))
    acao: Mapped[AcaoEtapa] = mapped_column(_enum(AcaoEtapa))
    texto: Mapped[str] = mapped_column(Text)  # com variáveis: {nome}, {valor}, {pix}…
    ativa: Mapped[bool] = mapped_column(Boolean, default=True, server_default=text("true"))
    criado_em: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    atualizado_em: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )


class DisparoRegua(Base):
    """Cada etapa disparada para uma parcela. A chave única (parcela, etapa) garante no banco
    que a mesma etapa nunca dispara duas vezes para a mesma parcela."""

    __tablename__ = "regua_disparos"
    __table_args__ = (Index("uq_regua_disparos", "parcela_id", "etapa_id", unique=True),)

    id: Mapped[int] = mapped_column(primary_key=True)
    parcela_id: Mapped[int] = mapped_column(ForeignKey("parcelas.id", ondelete="CASCADE"))
    # Etapa com disparo não é apagada (é desativada): o histórico continua apontando para ela.
    etapa_id: Mapped[int] = mapped_column(ForeignKey("regua_etapas.id"), index=True)
    dia: Mapped[date] = mapped_column(Date)  # o "hoje" da régua (pode ser simulado)
    acao: Mapped[AcaoEtapa] = mapped_column(_enum(AcaoEtapa))
    canal: Mapped[str] = mapped_column(String(20))
    # registrado | enviado | falhou | sem_telefone | ligacao_pendente | alerta
    status: Mapped[str] = mapped_column(String(20))
    texto: Mapped[str] = mapped_column(Text)
    detalhe: Mapped[str | None] = mapped_column(String(300))
    criado_em: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

    parcela: Mapped[Parcela] = relationship()
    etapa: Mapped[EtapaRegua] = relationship()


class EventoCobranca(Base):
    """Tudo o que acontece na cobrança, desde a criação: quem, quando, o quê. Só inserção.

    `asaas_evento_id` (id do evento do webhook) é único: o mesmo evento entregue de novo
    pelo Asaas é reconhecido e ignorado.
    """

    __tablename__ = "eventos_cobranca"
    __table_args__ = (
        Index("ix_eventos_cobranca_venda", "venda_id", "criado_em"),
        Index("ix_eventos_cobranca_criado_em", "criado_em"),
        Index(
            "uq_eventos_cobranca_asaas",
            "asaas_evento_id",
            unique=True,
            postgresql_where=text("asaas_evento_id IS NOT NULL"),
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    criado_em: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    tipo: Mapped[str] = mapped_column(String(40))
    # sistema | asaas (webhook) | conciliacao | regua | equipe
    origem: Mapped[str] = mapped_column(String(20))
    venda_id: Mapped[int | None] = mapped_column(ForeignKey("vendas.id"))
    parcela_id: Mapped[int | None] = mapped_column(ForeignKey("parcelas.id", ondelete="SET NULL"))
    cliente_id: Mapped[int | None] = mapped_column(ForeignKey("clientes.id"))
    usuario_id: Mapped[int | None] = mapped_column(ForeignKey("usuarios.id"))
    usuario_nome: Mapped[str | None] = mapped_column(String(120))
    resumo: Mapped[str] = mapped_column(String(500))
    dados: Mapped[dict | None] = mapped_column(JSONB)
    asaas_evento_id: Mapped[str | None] = mapped_column(String(150))


# ---------- Linha do veículo (contrato, cláusula 1, item 4) ----------


class EtapaVeiculo(Base):
    """Cada entrada do veículo numa etapa (compra, documentação…): quando e por quem.

    Gravada sozinha a cada mudança de `Veiculo.situacao` (`app/linha.py`, listener do
    SQLAlchemy), qualquer que seja o caminho (tela, quadro, assistente, venda). Só inserção.
    """

    __tablename__ = "veiculo_etapas"
    __table_args__ = (Index("ix_veiculo_etapas_veiculo", "veiculo_id", "entrou_em"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    veiculo_id: Mapped[int] = mapped_column(ForeignKey("veiculos.id", ondelete="CASCADE"))
    situacao: Mapped[Situacao] = mapped_column(_enum(Situacao))
    entrou_em: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    usuario_id: Mapped[int | None] = mapped_column(ForeignKey("usuarios.id"))
    usuario_nome: Mapped[str | None] = mapped_column(String(120))


class TipoDebito(enum.StrEnum):
    ipva = "ipva"
    licenciamento = "licenciamento"
    multa = "multa"
    outro = "outro"


class SituacaoDebito(enum.StrEnum):
    aberto = "aberto"
    pago = "pago"


class DebitoVeiculo(Base):
    """Débito que veio com o veículo na compra (IPVA, licenciamento, multas), digitado pela
    equipe. Aberto: alerta em 15, 7 e 0 dias do prazo e impede "à venda". Pago: vira custo do
    veículo (tipo débito), criado aqui (`custo_automatico`) ou ligado a um custo já lançado."""

    __tablename__ = "debitos_veiculo"

    id: Mapped[int] = mapped_column(primary_key=True)
    veiculo_id: Mapped[int] = mapped_column(
        ForeignKey("veiculos.id", ondelete="CASCADE"), index=True
    )
    tipo: Mapped[TipoDebito] = mapped_column(_enum(TipoDebito))
    descricao: Mapped[str] = mapped_column(String(200))
    valor: Mapped[Decimal] = mapped_column(Dinheiro)
    prazo: Mapped[date] = mapped_column(Date)
    situacao: Mapped[SituacaoDebito] = mapped_column(
        _enum(SituacaoDebito), default=SituacaoDebito.aberto
    )
    pago_em: Mapped[date | None] = mapped_column(Date)
    custo_id: Mapped[int | None] = mapped_column(
        ForeignKey("custos_veiculo.id", ondelete="SET NULL")
    )
    # True: o custo foi criado ao pagar o débito (sai junto se o débito for reaberto).
    custo_automatico: Mapped[bool] = mapped_column(
        Boolean, default=False, server_default=text("false")
    )
    registrado_por_id: Mapped[int | None] = mapped_column(ForeignKey("usuarios.id"))
    criado_em: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    atualizado_em: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )

    veiculo: Mapped[Veiculo] = relationship(back_populates="debitos")
    custo: Mapped[CustoVeiculo | None] = relationship()


class SituacaoGravame(enum.StrEnum):
    sem_gravame = "sem_gravame"
    registrado = "registrado"  # alienação registrada (B3)
    baixa_pendente = "baixa_pendente"  # carnê quitado: falta a baixa (Tecnobank)
    baixado = "baixado"


class PosVenda(Base):
    """O que acontece depois da venda: transferência pelo comprador, gravame e saída no RENAVE.

    Uma linha por venda, criada na primeira vez que alguém mexe (sem a linha vale o padrão:
    transferência pendente, sem gravame, saída no RENAVE pendente). O prazo da transferência
    é sempre a data da venda + 30 dias (`app/linha.py`).
    """

    __tablename__ = "pos_venda"

    id: Mapped[int] = mapped_column(primary_key=True)
    venda_id: Mapped[int] = mapped_column(ForeignKey("vendas.id"), unique=True)
    # Transferência para o nome do comprador
    transferido_em: Mapped[date | None] = mapped_column(Date)
    transferencia_obs: Mapped[str | None] = mapped_column(String(300))
    # Gravame (alienação fiduciária): registro na B3, baixa na Tecnobank
    gravame_situacao: Mapped[SituacaoGravame] = mapped_column(
        _enum(SituacaoGravame), default=SituacaoGravame.sem_gravame
    )
    gravame_plataforma: Mapped[str | None] = mapped_column(String(40))  # onde foi registrado
    gravame_credor: Mapped[str | None] = mapped_column(String(120))  # a loja ou o banco
    gravame_contrato: Mapped[str | None] = mapped_column(String(60))
    gravame_registrado_em: Mapped[date | None] = mapped_column(Date)
    gravame_baixado_em: Mapped[date | None] = mapped_column(Date)
    gravame_obs: Mapped[str | None] = mapped_column(String(300))
    # Quando o sistema avisou "fazer a baixa na Tecnobank" (uma vez só por venda)
    gravame_baixa_avisada_em: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # Integração com a B3 (app/gravame_b3.py): número do apontamento (o gravame na B3, usado na
    # baixa e no cancelamento) e o que a última consulta disse (`descStatus`, situação do
    # veículo pela tabela da B3).
    gravame_b3_apontamento: Mapped[int | None] = mapped_column(BigInteger)
    gravame_b3_situacao: Mapped[str | None] = mapped_column(String(60))
    gravame_b3_detalhe: Mapped[str | None] = mapped_column(String(120))
    gravame_b3_consultado_em: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # RENAVE: saída do estoque na venda (vazia = pendente)
    renave_saida_em: Mapped[date | None] = mapped_column(Date)
    renave_saida_protocolo: Mapped[str | None] = mapped_column(String(40))
    criado_em: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    atualizado_em: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )

    venda: Mapped[Venda] = relationship()

    @property
    def veiculo_id(self) -> int | None:  # o audit log liga a mudança ao veículo
        return self.venda.veiculo_id if self.venda is not None else None


class OperacaoB3(Base):
    """Cada chamada à B3 sobre o gravame de uma venda (inclusão, baixa, cancelamento,
    consulta): o que foi enviado, o que voltou e quem pediu. Só de inserção, fora do audit
    log (como `eventos_cobranca`); o que muda no gravame fica em `pos_venda`, que é auditada."""

    __tablename__ = "gravame_b3_operacoes"

    id: Mapped[int] = mapped_column(primary_key=True)
    venda_id: Mapped[int] = mapped_column(ForeignKey("vendas.id"), index=True)
    tipo: Mapped[str] = mapped_column(String(20))  # inclusao | baixa | cancelamento | consulta
    sucesso: Mapped[bool] = mapped_column(Boolean)
    codigo: Mapped[int | None] = mapped_column(Integer)  # codigoRetorno ou erros[0].codigo
    mensagem: Mapped[str | None] = mapped_column(String(500))
    apontamento: Mapped[int | None] = mapped_column(BigInteger)
    homologacao: Mapped[bool] = mapped_column(Boolean, default=False)
    enviado: Mapped[dict | None] = mapped_column(JSONB)
    resposta: Mapped[dict | None] = mapped_column(JSONB)
    usuario_id: Mapped[int | None] = mapped_column(ForeignKey("usuarios.id"))
    criado_em: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

    usuario: Mapped[Usuario | None] = relationship()


class MunicipioTom(Base):
    """Código TOM (tabela de municípios da Receita, o que a B3 pede) de cada cidade já usada
    num registro de gravame: o próximo comprador da mesma cidade já vem preenchido."""

    __tablename__ = "municipios_tom"
    __table_args__ = (UniqueConstraint("uf", "cidade"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    uf: Mapped[str] = mapped_column(String(2))
    cidade: Mapped[str] = mapped_column(String(80))  # maiúsculas, sem acento
    codigo: Mapped[int] = mapped_column(Integer)
    atualizado_em: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )


class StatusAcordo(enum.StrEnum):
    aguardando_aprovacao = "aguardando_aprovacao"  # fora da alçada: card para o dono
    aguardando_aceite = "aguardando_aceite"  # dentro da alçada (ou aprovado): falta o "ACEITO"
    efetivando = "efetivando"  # aceite registrado; trocando as cobranças no Asaas
    erro = "erro"  # o Asaas recusou ou não respondeu: dá para tentar de novo
    ativo = "ativo"  # cobranças do acordo criadas no Asaas
    quitado = "quitado"
    quebrado = "quebrado"  # parcela do acordo vencida há N dias: a régua volta
    recusado = "recusado"  # o dono recusou
    contraproposta = "contraproposta"  # o dono fez outra proposta (nova linha com origem_id)
    cancelado = "cancelado"  # desistência antes do aceite, ou venda cancelada


ACORDO_EM_NEGOCIACAO = (
    StatusAcordo.aguardando_aprovacao,
    StatusAcordo.aguardando_aceite,
    StatusAcordo.efetivando,
    StatusAcordo.erro,
)
ACORDO_EFETIVADO = (StatusAcordo.ativo, StatusAcordo.quitado, StatusAcordo.quebrado)


class Acordo(Base):
    """Renegociação de parcelas de um carnê: proposta, alçada, aceite do cliente e troca das
    cobranças no Asaas (as originais canceladas, as do acordo criadas)."""

    __tablename__ = "acordos"

    id: Mapped[int] = mapped_column(primary_key=True)
    cobranca_id: Mapped[int] = mapped_column(ForeignKey("cobrancas.id"), index=True)
    venda_id: Mapped[int] = mapped_column(ForeignKey("vendas.id"), index=True)
    status: Mapped[StatusAcordo] = mapped_column(_enum(StatusAcordo))
    # Prefixo do externalReference das cobranças do acordo no Asaas (`<referencia>-<n>`).
    referencia: Mapped[str] = mapped_column(String(40), unique=True)
    # Dados de demonstração (seed --demo): nunca vai ao Asaas.
    ilustrativo: Mapped[bool] = mapped_column(Boolean, default=False, server_default=text("false"))
    # Proposta (valores do dia da simulação)
    parcela_ids: Mapped[list[int]] = mapped_column(JSONB)  # parcelas originais renegociadas
    principal: Mapped[Decimal] = mapped_column(Dinheiro)
    encargos: Mapped[Decimal] = mapped_column(Dinheiro)  # juros + multa
    encargos_origem: Mapped[str] = mapped_column(String(12))  # asaas | estimado | sem
    desconto: Mapped[Decimal] = mapped_column(Dinheiro)  # só sobre os encargos
    total: Mapped[Decimal] = mapped_column(Dinheiro)
    entrada: Mapped[Decimal] = mapped_column(Dinheiro)
    vencimento_entrada: Mapped[date | None] = mapped_column(Date)
    numero_parcelas: Mapped[int] = mapped_column(Integer)  # sem contar a entrada
    primeiro_vencimento: Mapped[date | None] = mapped_column(Date)
    # Pagamentos calculados e a política usada (fotografia): ver `acordos.simular_acordo`.
    calculo: Mapped[dict] = mapped_column(JSONB)
    dentro_alcada: Mapped[bool] = mapped_column(Boolean)
    motivos_fora: Mapped[list[str]] = mapped_column(JSONB, default=list)
    observacao: Mapped[str | None] = mapped_column(String(500))
    origem_id: Mapped[int | None] = mapped_column(ForeignKey("acordos.id"))  # contraproposta de
    criado_por_id: Mapped[int | None] = mapped_column(ForeignKey("usuarios.id"))
    # Decisão do dono (fora da alçada)
    decidido_por_id: Mapped[int | None] = mapped_column(ForeignKey("usuarios.id"))
    decidido_em: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    decisao_obs: Mapped[str | None] = mapped_column(String(500))
    # Aceite do cliente ("ACEITO"): sem ele o acordo não vale
    aceite_em: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    aceite_canal: Mapped[str | None] = mapped_column(String(20))
    aceite_texto: Mapped[str | None] = mapped_column(String(1000))
    aceite_registrado_por_id: Mapped[int | None] = mapped_column(ForeignKey("usuarios.id"))
    # Efetivação no Asaas
    tentativas: Mapped[int] = mapped_column(Integer, default=0, server_default=text("0"))
    ultimo_erro: Mapped[str | None] = mapped_column(String(500))
    efetivado_em: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    encerrado_em: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    motivo_encerramento: Mapped[str | None] = mapped_column(String(300))
    criado_em: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    atualizado_em: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )

    cobranca: Mapped[Cobranca] = relationship(back_populates="acordos")
    venda: Mapped[Venda] = relationship()
    criado_por: Mapped[Usuario | None] = relationship(foreign_keys=[criado_por_id])
    decidido_por: Mapped[Usuario | None] = relationship(foreign_keys=[decidido_por_id])
    parcelas: Mapped[list[Parcela]] = relationship(
        foreign_keys="Parcela.acordo_id", order_by="Parcela.acordo_numero", viewonly=True
    )

    @property
    def total_pagamentos(self) -> int:
        return self.numero_parcelas + (1 if self.entrada > 0 else 0)


class EtapaTransferencia(Base):
    """Lembretes da transferência, editáveis pelo dono como a régua: dias desde a venda,
    mensagem ao comprador (10, 20, 25) ou alerta interno (30: o prazo venceu)."""

    __tablename__ = "transferencia_etapas"

    id: Mapped[int] = mapped_column(primary_key=True)
    dias: Mapped[int] = mapped_column(Integer, unique=True)  # desde a data da venda
    nome: Mapped[str] = mapped_column(String(60))
    acao: Mapped[AcaoEtapa] = mapped_column(_enum(AcaoEtapa))  # mensagem | alerta_interno
    texto: Mapped[str] = mapped_column(Text)
    ativa: Mapped[bool] = mapped_column(Boolean, default=True, server_default=text("true"))
    criado_em: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    atualizado_em: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )


class ConfiguracaoLinha(Base):
    """Ajustes da linha do veículo feitos pelo dono. Linha única (id = 1). O modelo da
    notificação extrajudicial fica na biblioteca de modelos (`modelos_documento`)."""

    __tablename__ = "configuracao_linha"

    id: Mapped[int] = mapped_column(primary_key=True)
    # As etapas padrão dos lembretes de transferência já foram criadas.
    transferencia_etapas_criadas: Mapped[bool] = mapped_column(
        Boolean, default=False, server_default=text("false")
    )
    atualizado_em: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )


class AvisoLinha(Base):
    """Cada aviso da linha do veículo já dado: alerta de débito (15, 7 e 0 dias), lembrete ao
    comprador e alerta do prazo da transferência, "fazer a baixa do gravame".

    `chave` é única: o mesmo aviso nunca sai duas vezes (agendador repetido, duas cópias
    rodando, simulação de datas). Só inserção; fica fora do audit log, como os disparos da régua.
    """

    __tablename__ = "avisos_linha"
    __table_args__ = (Index("ix_avisos_linha_criado_em", "criado_em"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    chave: Mapped[str] = mapped_column(String(120), unique=True)
    tipo: Mapped[str] = mapped_column(String(30))  # debito | transferencia | gravame
    para: Mapped[str] = mapped_column(String(20))  # equipe | comprador
    veiculo_id: Mapped[int | None] = mapped_column(
        ForeignKey("veiculos.id", ondelete="CASCADE"), index=True
    )
    venda_id: Mapped[int | None] = mapped_column(ForeignKey("vendas.id"), index=True)
    debito_id: Mapped[int | None] = mapped_column(
        ForeignKey("debitos_veiculo.id", ondelete="SET NULL")
    )
    dia: Mapped[date] = mapped_column(Date)  # o "hoje" do agendador (pode ser simulado)
    canal: Mapped[str] = mapped_column(String(20))  # interno | registro | (whatsapp)
    # alerta | registrado | enviado | falhou | sem_telefone
    status: Mapped[str] = mapped_column(String(20))
    texto: Mapped[str] = mapped_column(Text)
    detalhe: Mapped[str | None] = mapped_column(String(300))
    criado_em: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


# ---------- Venda nova: partes do pagamento, contrato, recibo e garantia ----------


class TipoPagamento(enum.StrEnum):
    entrada = "entrada"  # recebido no ato: Pix, dinheiro, cartão, transferência
    troca = "troca"  # veículo do cliente, pelo valor da avaliação (entra no estoque)
    financiamento = "financiamento"  # banco/financeira paga a loja (alienação do banco)
    parcelado_loja = "parcelado_loja"  # carnê no Asaas (alienação da loja)


class MeioPagamento(enum.StrEnum):
    pix = "pix"
    dinheiro = "dinheiro"
    debito = "debito"
    credito = "credito"
    transferencia = "transferencia"


class VendaPagamento(Base):
    """Uma parte do pagamento da venda. As partes somam exatamente o valor da venda (regra em
    `app/venda_pagamentos.py`). A troca não muda o lucro desta venda: é forma de receber; o
    veículo dela entra no estoque com valor de compra = avaliação (`veiculo_troca_id`)."""

    __tablename__ = "venda_pagamentos"

    id: Mapped[int] = mapped_column(primary_key=True)
    venda_id: Mapped[int] = mapped_column(ForeignKey("vendas.id", ondelete="CASCADE"), index=True)
    ordem: Mapped[int] = mapped_column(Integer, default=0, server_default=text("0"))
    tipo: Mapped[TipoPagamento] = mapped_column(_enum(TipoPagamento))
    # Quanto esta parte cobre do valor da venda (no parcelado: o principal, sem juros)
    valor: Mapped[Decimal] = mapped_column(Dinheiro)
    # Entrada
    meio: Mapped[MeioPagamento | None] = mapped_column(_enum(MeioPagamento))
    recebido_em: Mapped[date | None] = mapped_column(Date)
    # Troca: o veículo criado no estoque e a fotografia do que foi recebido (para os documentos)
    veiculo_troca_id: Mapped[int | None] = mapped_column(
        ForeignKey("veiculos.id", ondelete="SET NULL"), index=True
    )
    troca: Mapped[dict | None] = mapped_column(JSONB)
    # Financiamento (banco) e parcelado na loja
    banco: Mapped[str | None] = mapped_column(String(80))
    contrato: Mapped[str | None] = mapped_column(String(60))  # nº do contrato do gravame
    numero_parcelas: Mapped[int | None] = mapped_column(Integer)
    valor_parcela: Mapped[Decimal | None] = mapped_column(Dinheiro)
    primeiro_vencimento: Mapped[date | None] = mapped_column(Date)
    taxa_mes: Mapped[Decimal | None] = mapped_column(Percentual)  # crediário (Tabela Price)
    observacao: Mapped[str | None] = mapped_column(String(300))
    criado_em: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

    venda: Mapped[Venda] = relationship(back_populates="pagamentos")
    veiculo_troca: Mapped[Veiculo | None] = relationship(foreign_keys=[veiculo_troca_id])

    @property
    def veiculo_id(self) -> int | None:  # o audit log liga a parte ao veículo vendido
        return self.venda.veiculo_id if self.venda is not None else None

    @property
    def total_parcelado(self) -> Decimal | None:
        """O que o carnê (ou o banco) vai receber: nº de parcelas × valor da parcela."""
        if self.numero_parcelas and self.valor_parcela:
            return self.valor_parcela * self.numero_parcelas
        return None


class ConfiguracaoVenda(Base):
    """Ajustes da venda feitos pelo dono. Linha única (id = 1): taxa do crediário e garantia.
    Os modelos dos documentos ficam na biblioteca de modelos (`modelos_documento`)."""

    __tablename__ = "configuracao_venda"

    id: Mapped[int] = mapped_column(primary_key=True)
    # Juros do parcelado na loja, % ao mês (Tabela Price). 0 = sem juros.
    crediario_taxa_mes: Mapped[Decimal] = mapped_column(
        Percentual, default=Decimal("0"), server_default=text("0")
    )
    garantia_dias: Mapped[int | None] = mapped_column(Integer, default=90)
    garantia_km: Mapped[int | None] = mapped_column(Integer)
    garantia_cobertura: Mapped[str | None] = mapped_column(String(300))
    atualizado_em: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )


# ---------- Biblioteca de modelos de documentos e devolução da venda ----------


class TipoModelo(enum.StrEnum):
    """Documentos que saem do sistema com texto de modelo (o do advogado ou o provisório)."""

    contrato = "contrato"
    recibo = "recibo"
    garantia = "garantia"
    responsabilidade = "responsabilidade"  # termo de responsabilidade (entrega)
    devolucao = "devolucao"  # termo de devolução / distrato (venda cancelada)
    notificacao = "notificacao"  # notificação extrajudicial (transferência não feita)


class OrigemModelo(enum.StrEnum):
    escrito = "escrito"  # escrito ou colado no sistema
    word = "word"  # importado de um .docx
    texto = "texto"  # importado de um .txt


class ModeloDocumento(Base):
    """Um texto de modelo de documento da loja. Vários por tipo (versões, modelos de
    advogados diferentes); no máximo um padrão por tipo (índice único parcial). Sem padrão,
    vale o provisório do sistema, embutido no código. Arquivar tira da lista de escolha sem
    apagar; o histórico de cada mudança fica no audit log."""

    __tablename__ = "modelos_documento"
    __table_args__ = (
        Index(
            "uq_modelos_documento_padrao",
            "tipo",
            unique=True,
            postgresql_where=text("padrao"),
        ),
        CheckConstraint("NOT (padrao AND arquivado)", name="ck_modelos_documento_padrao_ativo"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    tipo: Mapped[TipoModelo] = mapped_column(_enum(TipoModelo), index=True)
    nome: Mapped[str] = mapped_column(String(120))
    texto: Mapped[str] = mapped_column(Text)
    padrao: Mapped[bool] = mapped_column(Boolean, default=False, server_default=text("false"))
    arquivado: Mapped[bool] = mapped_column(Boolean, default=False, server_default=text("false"))
    origem: Mapped[OrigemModelo] = mapped_column(
        _enum(OrigemModelo), default=OrigemModelo.escrito, server_default=text("'escrito'")
    )
    arquivo_nome: Mapped[str | None] = mapped_column(String(200))  # importado: nome do arquivo
    # Duplicado de outro modelo (nova versão a partir de uma existente)
    baseado_em_id: Mapped[int | None] = mapped_column(
        ForeignKey("modelos_documento.id", ondelete="SET NULL")
    )
    # Primeira vez que virou padrão: modelo que já foi usado não é excluído (só arquivado)
    foi_padrao_em: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # Última mudança do nome ou do texto (definir padrão, arquivar e restaurar não contam:
    # o cartão diz "alterado em" só quando o conteúdo mudou)
    texto_alterado_em: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    criado_por_id: Mapped[int | None] = mapped_column(ForeignKey("usuarios.id"))
    criado_em: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    atualizado_em: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )

    criado_por: Mapped[Usuario | None] = relationship()


class FormaDevolucao(enum.StrEnum):
    pix = "pix"
    dinheiro = "dinheiro"
    transferencia = "transferencia"
    estorno_cartao = "estorno_cartao"
    outro = "outro"


class DevolucaoVenda(Base):
    """Dados da devolução do veículo na venda cancelada (termo de devolução / distrato).
    Preenchidos no cancelamento ou depois, por quem cancela vendas. Só registra o que a loja
    devolveu: nada é estornado no Asaas por aqui."""

    __tablename__ = "devolucoes_venda"

    id: Mapped[int] = mapped_column(primary_key=True)
    venda_id: Mapped[int] = mapped_column(ForeignKey("vendas.id", ondelete="CASCADE"), unique=True)
    data_devolucao: Mapped[date | None] = mapped_column(Date)
    hora_devolucao: Mapped[time | None] = mapped_column(Time)  # horário da loja
    km_devolucao: Mapped[int | None] = mapped_column(Integer)
    valor_devolvido: Mapped[Decimal | None] = mapped_column(Dinheiro)
    forma_devolucao: Mapped[FormaDevolucao | None] = mapped_column(_enum(FormaDevolucao))
    valor_retido: Mapped[Decimal | None] = mapped_column(Dinheiro)
    motivo_retencao: Mapped[str | None] = mapped_column(String(300))
    observacoes: Mapped[str | None] = mapped_column(Text)  # estado do veículo e observações
    # Venda financiada: como fica o financiamento (quem quita com o banco, baixa do gravame)
    financiamento_situacao: Mapped[str | None] = mapped_column(String(300))
    criado_em: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    atualizado_em: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )

    venda: Mapped[Venda] = relationship(back_populates="devolucao")

    @property
    def veiculo_id(self) -> int | None:  # o audit log liga a devolução ao veículo
        return self.venda.veiculo_id if self.venda is not None else None


class DocumentoEmitido(Base):
    """O modelo com que um documento da venda saiu (impresso ou baixado em Word) pela última
    vez: a 2ª via abre com o MESMO texto, mesmo que o modelo em uso mude, seja editado ou
    arquivado depois. Guarda o texto do modelo (com as variáveis), não o documento
    preenchido: os dados vêm da venda. Um por venda e tipo (os recibos por entrada usam o
    do recibo)."""

    __tablename__ = "documentos_emitidos"
    __table_args__ = (UniqueConstraint("venda_id", "tipo", name="uq_documentos_emitidos_venda"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    venda_id: Mapped[int] = mapped_column(ForeignKey("vendas.id", ondelete="CASCADE"), index=True)
    tipo: Mapped[TipoModelo] = mapped_column(_enum(TipoModelo))
    # None = provisório do sistema (ou modelo que não existe mais)
    modelo_id: Mapped[int | None] = mapped_column(
        ForeignKey("modelos_documento.id", ondelete="SET NULL")
    )
    modelo_nome: Mapped[str] = mapped_column(String(120))
    provisorio: Mapped[bool] = mapped_column(Boolean, default=False)
    texto: Mapped[str] = mapped_column(Text)
    emitido_em: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    emitido_por_id: Mapped[int | None] = mapped_column(ForeignKey("usuarios.id"))

    emitido_por: Mapped[Usuario | None] = relationship()

    @property
    def veiculo_id(self) -> int | None:  # o audit log liga ao veículo
        return self.venda.veiculo_id if self.venda is not None else None

    venda: Mapped[Venda] = relationship()


# ---------- Despesas da loja e metas por vendedor ----------


class FormaDespesa(enum.StrEnum):
    pix = "pix"
    dinheiro = "dinheiro"
    boleto = "boleto"
    transferencia = "transferencia"
    cartao_debito = "cartao_debito"
    cartao_credito = "cartao_credito"
    debito_automatico = "debito_automatico"
    outra = "outra"


class CategoriaDespesa(Base):
    """Categoria das despesas da loja (aluguel, salários, energia…), editável pelo dono.

    Categoria com despesa lançada não é apagada: é desativada (some da lista de lançamento,
    continua nos relatórios)."""

    __tablename__ = "categorias_despesa"

    id: Mapped[int] = mapped_column(primary_key=True)
    nome: Mapped[str] = mapped_column(String(60), unique=True)
    ativa: Mapped[bool] = mapped_column(Boolean, default=True, server_default=text("true"))
    ordem: Mapped[int] = mapped_column(Integer, default=0, server_default=text("0"))
    criado_em: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    atualizado_em: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )


class DespesaRecorrente(Base):
    """Despesa que se repete todo mês (aluguel dia 5, internet dia 10…). O agendador
    (`app/tarefas.py`) gera a despesa de cada competência, uma vez só (`gerada_ate` e a chave
    única de `Despesa`). Mudar a recorrente vale para as próximas competências."""

    __tablename__ = "despesas_recorrentes"

    id: Mapped[int] = mapped_column(primary_key=True)
    categoria_id: Mapped[int] = mapped_column(ForeignKey("categorias_despesa.id"), index=True)
    descricao: Mapped[str] = mapped_column(String(200))
    valor: Mapped[Decimal] = mapped_column(Dinheiro)
    dia: Mapped[int] = mapped_column(Integer)  # dia do vencimento (31 = último dia do mês)
    forma: Mapped[FormaDespesa | None] = mapped_column(_enum(FormaDespesa))
    observacao: Mapped[str | None] = mapped_column(Text)
    inicio: Mapped[date] = mapped_column(Date)  # primeira competência (dia 1)
    fim: Mapped[date | None] = mapped_column(Date)  # última competência (dia 1); vazia = sem fim
    ativa: Mapped[bool] = mapped_column(Boolean, default=True, server_default=text("true"))
    # Última competência já gerada (dia 1). Apagar a despesa gerada não a faz voltar.
    gerada_ate: Mapped[date | None] = mapped_column(Date)
    registrado_por_id: Mapped[int | None] = mapped_column(ForeignKey("usuarios.id"))
    criado_em: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    atualizado_em: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )

    categoria: Mapped[CategoriaDespesa] = relationship()


class Despesa(Base):
    """Despesa da loja (não é custo de veículo nem aporte): entra no resultado do mês pela
    competência. Sem `data_pagamento` = a pagar.

    O comprovante fica fora da pasta pública de fotos (`COMPROVANTES_DIR`) e só sai por
    `GET /despesas/{id}/comprovante`, com login e permissão."""

    __tablename__ = "despesas"
    __table_args__ = (
        Index("ix_despesas_competencia", "competencia"),
        # A mesma recorrente gera uma despesa só por competência.
        Index(
            "uq_despesas_recorrente_competencia",
            "recorrente_id",
            "competencia",
            unique=True,
            postgresql_where=text("recorrente_id IS NOT NULL"),
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    categoria_id: Mapped[int] = mapped_column(ForeignKey("categorias_despesa.id"), index=True)
    descricao: Mapped[str] = mapped_column(String(200))
    valor: Mapped[Decimal] = mapped_column(Dinheiro)
    competencia: Mapped[date] = mapped_column(Date)  # mês a que a despesa se refere (dia 1)
    vencimento: Mapped[date | None] = mapped_column(Date)
    data_pagamento: Mapped[date | None] = mapped_column(Date)
    forma: Mapped[FormaDespesa | None] = mapped_column(_enum(FormaDespesa))
    observacao: Mapped[str | None] = mapped_column(Text)
    # Comprovante: caminho relativo a COMPROVANTES_DIR (nunca em UPLOADS_DIR, que é público)
    comprovante_arquivo: Mapped[str | None] = mapped_column(String(255))
    comprovante_nome: Mapped[str | None] = mapped_column(String(200))
    comprovante_tipo: Mapped[str | None] = mapped_column(String(60))
    recorrente_id: Mapped[int | None] = mapped_column(
        ForeignKey("despesas_recorrentes.id", ondelete="SET NULL")
    )
    registrado_por_id: Mapped[int | None] = mapped_column(ForeignKey("usuarios.id"))
    criado_em: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    atualizado_em: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )

    categoria: Mapped[CategoriaDespesa] = relationship()
    registrado_por: Mapped[Usuario | None] = relationship()

    @property
    def paga(self) -> bool:
        return self.data_pagamento is not None


class MetaVendedor(Base):
    """Meta do mês de um vendedor, definida pelo dono: quantidade de veículos e/ou
    faturamento, no total e (opcional) separada por moto e carro. Vazio = sem meta naquilo."""

    __tablename__ = "metas_vendedor"
    __table_args__ = (Index("uq_metas_vendedor_mes", "vendedor_id", "mes", unique=True),)

    id: Mapped[int] = mapped_column(primary_key=True)
    vendedor_id: Mapped[int] = mapped_column(ForeignKey("usuarios.id"))
    mes: Mapped[date] = mapped_column(Date)  # dia 1
    quantidade: Mapped[int | None] = mapped_column(Integer)
    faturamento: Mapped[Decimal | None] = mapped_column(Dinheiro)
    quantidade_moto: Mapped[int | None] = mapped_column(Integer)
    quantidade_carro: Mapped[int | None] = mapped_column(Integer)
    faturamento_moto: Mapped[Decimal | None] = mapped_column(Dinheiro)
    faturamento_carro: Mapped[Decimal | None] = mapped_column(Dinheiro)
    definida_por_id: Mapped[int | None] = mapped_column(ForeignKey("usuarios.id"))
    criado_em: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    atualizado_em: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )

    vendedor: Mapped[Usuario] = relationship(foreign_keys=[vendedor_id])


class AuditLog(Base):
    """Histórico de ações: quem, quando, o quê. Só inserção — nunca é alterado."""

    __tablename__ = "audit_log"
    __table_args__ = (
        Index("ix_audit_entidade", "entidade", "entidade_id"),
        Index("ix_audit_criado_em", "criado_em"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    usuario_id: Mapped[int | None] = mapped_column(ForeignKey("usuarios.id"), index=True)
    usuario_nome: Mapped[str | None] = mapped_column(String(120))
    acao: Mapped[str] = mapped_column(String(30))  # criou | alterou | excluiu | entrou | ...
    entidade: Mapped[str] = mapped_column(String(40))
    entidade_id: Mapped[int | None] = mapped_column(Integer)
    # Veículo relacionado (custos, fotos e vendas apontam para o veículo)
    veiculo_id: Mapped[int | None] = mapped_column(Integer, index=True)
    resumo: Mapped[str | None] = mapped_column(String(300))
    alteracoes: Mapped[dict | None] = mapped_column(JSONB)
    criado_em: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


# ---------- Interessados, documentos e FIPE ----------


class OrigemInteressado(enum.StrEnum):
    loja = "loja"
    whatsapp = "whatsapp"
    instagram = "instagram"
    site = "site"  # "Me avise quando chegar" (com consentimento)
    indicacao = "indicacao"
    outro = "outro"


class SituacaoInteressado(enum.StrEnum):
    novo = "novo"
    em_contato = "em_contato"
    negociando = "negociando"
    comprou = "comprou"
    desistiu = "desistiu"


INTERESSADO_ATIVO = (
    SituacaoInteressado.novo,
    SituacaoInteressado.em_contato,
    SituacaoInteressado.negociando,
)


class Interessado(Base):
    """Quem procurou a loja e ainda não comprou: o que procura, quem atende e quando retornar.

    Quando um veículo passa a "à venda" e combina com o interesse, sai um aviso para o
    responsável (`AvisoInteressado`), com a mensagem pronta para o WhatsApp (`app/interessados.py`).
    """

    __tablename__ = "interessados"
    __table_args__ = (
        Index("ix_interessados_telefone", "telefone"),
        Index("ix_interessados_situacao", "situacao"),
        Index("ix_interessados_proximo_contato", "proximo_contato"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    nome: Mapped[str] = mapped_column(String(160))
    telefone: Mapped[str] = mapped_column(String(20))  # WhatsApp, só dígitos, com DDD
    # Interesse (tudo opcional; o que estiver preenchido precisa bater)
    tipo: Mapped[TipoVeiculo | None] = mapped_column(_enum(TipoVeiculo))
    marcas: Mapped[list[str]] = mapped_column(
        JSONB, default=list, server_default=text("'[]'::jsonb")
    )
    modelos: Mapped[list[str]] = mapped_column(
        JSONB, default=list, server_default=text("'[]'::jsonb")
    )
    ano_min: Mapped[int | None] = mapped_column(Integer)
    ano_max: Mapped[int | None] = mapped_column(Integer)
    preco_min: Mapped[Decimal | None] = mapped_column(Dinheiro)
    preco_max: Mapped[Decimal | None] = mapped_column(Dinheiro)
    observacao: Mapped[str | None] = mapped_column(Text)
    origem: Mapped[OrigemInteressado] = mapped_column(_enum(OrigemInteressado))
    situacao: Mapped[SituacaoInteressado] = mapped_column(
        _enum(SituacaoInteressado), default=SituacaoInteressado.novo
    )
    responsavel_id: Mapped[int | None] = mapped_column(ForeignKey("usuarios.id"), index=True)
    proximo_contato: Mapped[date | None] = mapped_column(Date)
    ultimo_contato_em: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # Comprou: o cadastro do cliente (ligado na venda, pelo telefone, ou à mão)
    cliente_id: Mapped[int | None] = mapped_column(
        ForeignKey("clientes.id", ondelete="SET NULL"), index=True
    )
    # Pedido pelo site: quando e com qual texto a pessoa concordou (LGPD)
    consentimento_em: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    consentimento_texto: Mapped[str | None] = mapped_column(String(400))
    criado_por_id: Mapped[int | None] = mapped_column(ForeignKey("usuarios.id"))
    criado_em: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    atualizado_em: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )

    responsavel: Mapped[Usuario | None] = relationship(foreign_keys=[responsavel_id])
    cliente: Mapped[Cliente | None] = relationship()
    anotacoes: Mapped[list["AnotacaoInteressado"]] = relationship(
        back_populates="interessado",
        cascade="all, delete-orphan",
        order_by="AnotacaoInteressado.id.desc()",
    )
    veiculos: Mapped[list["InteresseVeiculo"]] = relationship(
        back_populates="interessado",
        cascade="all, delete-orphan",
        order_by="InteresseVeiculo.id",
    )
    avisos: Mapped[list["AvisoInteressado"]] = relationship(
        back_populates="interessado",
        cascade="all, delete-orphan",
        order_by="AvisoInteressado.id.desc()",
    )

    @property
    def ativo(self) -> bool:
        return self.situacao in INTERESSADO_ATIVO


class AnotacaoInteressado(Base):
    """Histórico do atendimento: cada contato, com data e autor. Só inserção."""

    __tablename__ = "interessado_anotacoes"

    id: Mapped[int] = mapped_column(primary_key=True)
    interessado_id: Mapped[int] = mapped_column(
        ForeignKey("interessados.id", ondelete="CASCADE"), index=True
    )
    texto: Mapped[str] = mapped_column(Text)
    autor_id: Mapped[int | None] = mapped_column(ForeignKey("usuarios.id"))
    autor_nome: Mapped[str | None] = mapped_column(String(120))  # vazio = o sistema
    criado_em: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

    interessado: Mapped[Interessado] = relationship(back_populates="anotacoes")


class InteresseVeiculo(Base):
    """Veículo do estoque que o interessado quer (ou viu). Voltou "à venda": combina."""

    __tablename__ = "interessado_veiculos"
    __table_args__ = (
        Index("uq_interessado_veiculos", "interessado_id", "veiculo_id", unique=True),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    interessado_id: Mapped[int] = mapped_column(ForeignKey("interessados.id", ondelete="CASCADE"))
    veiculo_id: Mapped[int] = mapped_column(
        ForeignKey("veiculos.id", ondelete="CASCADE"), index=True
    )
    criado_em: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

    interessado: Mapped[Interessado] = relationship(back_populates="veiculos")
    veiculo: Mapped[Veiculo] = relationship()


class AvisoInteressado(Base):
    """Chegou um veículo que combina com o interessado: aviso interno para o responsável, com a
    mensagem pronta. Nada sai sozinho para o cliente: o vendedor envia pelo WhatsApp dele e marca
    como avisado (o WhatsApp oficial ainda não existe). Um aviso por interessado e veículo."""

    __tablename__ = "interessado_avisos"
    __table_args__ = (Index("uq_interessado_avisos", "interessado_id", "veiculo_id", unique=True),)

    id: Mapped[int] = mapped_column(primary_key=True)
    interessado_id: Mapped[int] = mapped_column(ForeignKey("interessados.id", ondelete="CASCADE"))
    veiculo_id: Mapped[int] = mapped_column(
        ForeignKey("veiculos.id", ondelete="CASCADE"), index=True
    )
    mensagem: Mapped[str] = mapped_column(Text)
    # pendente | enviado (o vendedor mandou) | descartado (não fazia sentido)
    status: Mapped[str] = mapped_column(String(12), default="pendente")
    resolvido_em: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    resolvido_por_id: Mapped[int | None] = mapped_column(ForeignKey("usuarios.id"))
    criado_em: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

    interessado: Mapped[Interessado] = relationship(back_populates="avisos")
    veiculo: Mapped[Veiculo] = relationship()


class TipoDocumento(enum.StrEnum):
    # do veículo
    crlv = "crlv"
    nota_compra = "nota_compra"  # nota ou recibo de compra
    vistoria = "vistoria"
    # do cliente
    cnh_rg = "cnh_rg"
    comprovante_residencia = "comprovante_residencia"
    contrato = "contrato"  # contrato assinado
    outro = "outro"


DOCUMENTOS_DO_VEICULO = (
    TipoDocumento.crlv,
    TipoDocumento.nota_compra,
    TipoDocumento.vistoria,
    TipoDocumento.outro,
)
DOCUMENTOS_DO_CLIENTE = (
    TipoDocumento.cnh_rg,
    TipoDocumento.comprovante_residencia,
    TipoDocumento.contrato,
    TipoDocumento.outro,
)


class Documento(Base):
    """Documento anexado ao veículo ou ao cliente. PRIVADO: o arquivo fica em DOCUMENTOS_DIR,
    fora da pasta pública das fotos, com nome aleatório, e só sai pela rota com login e
    permissão (`app/rotas/documentos.py`)."""

    __tablename__ = "documentos"
    __table_args__ = (
        # cada documento é de um veículo OU de um cliente
        CheckConstraint(
            "(veiculo_id IS NULL) <> (cliente_id IS NULL)", name="ck_documentos_um_dono"
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    veiculo_id: Mapped[int | None] = mapped_column(
        ForeignKey("veiculos.id", ondelete="CASCADE"), index=True
    )
    cliente_id: Mapped[int | None] = mapped_column(
        ForeignKey("clientes.id", ondelete="CASCADE"), index=True
    )
    tipo: Mapped[TipoDocumento] = mapped_column(_enum(TipoDocumento))
    descricao: Mapped[str | None] = mapped_column(String(200))
    nome_original: Mapped[str] = mapped_column(String(200))  # nome no download
    arquivo: Mapped[str] = mapped_column(String(255))  # relativo a DOCUMENTOS_DIR
    formato: Mapped[str] = mapped_column(String(10))  # pdf | jpg | png
    tamanho: Mapped[int] = mapped_column(Integer)  # bytes
    enviado_por_id: Mapped[int | None] = mapped_column(ForeignKey("usuarios.id"))
    criado_em: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

    enviado_por: Mapped[Usuario | None] = relationship()


class FipeCache(Base):
    """Respostas da tabela FIPE (API Parallelum), guardadas por mês: a tabela muda uma vez por
    mês e a API gratuita tem limite diário. Cache técnico (gravado por SQL direto, como a contagem
    do site): não é dado de negócio e fica fora do audit log."""

    __tablename__ = "fipe_cache"

    chave: Mapped[str] = mapped_column(String(160), primary_key=True)  # caminho na API
    mes: Mapped[str] = mapped_column(String(7))  # AAAA-MM em que foi buscada (fuso da loja)
    dados: Mapped[dict | list] = mapped_column(JSONB)
    atualizado_em: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )


# ---------- Segurança: duas etapas, sessões e exigência por perfil ----------


class DoisFatores(Base):
    """Verificação em duas etapas (TOTP) de um usuário. Sem `ativo_desde` = ativação em
    andamento (o QR code foi mostrado, falta confirmar com um código)."""

    __tablename__ = "dois_fatores"

    usuario_id: Mapped[int] = mapped_column(
        ForeignKey("usuarios.id", ondelete="CASCADE"), primary_key=True
    )
    # Segredo TOTP cifrado (app/cifra.py); nunca sai da API depois da ativação.
    segredo_cifrado: Mapped[str] = mapped_column(Text)
    ativo_desde: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # Último intervalo de 30 s aceito: o mesmo código não vale duas vezes.
    ultimo_passo: Mapped[int | None] = mapped_column(BigInteger)
    criado_em: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

    usuario: Mapped[Usuario] = relationship(back_populates="dois_fatores")


class CodigoRecuperacao(Base):
    """Códigos de recuperação de uso único (para quando o celular some). Só o hash fica."""

    __tablename__ = "codigos_recuperacao"

    id: Mapped[int] = mapped_column(primary_key=True)
    usuario_id: Mapped[int] = mapped_column(
        ForeignKey("usuarios.id", ondelete="CASCADE"), index=True
    )
    codigo_hash: Mapped[str] = mapped_column(String(255))
    usado_em: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    criado_em: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class SessaoLogin(Base):
    """Uma entrada no sistema (um aparelho/navegador). O cookie leva só a chave; aqui fica o
    hash dela. Vale enquanto não encerrada, não expirada e com `versao` igual à do usuário
    (trocar senha, desativar ou mudar o perfil derrubam todas de uma vez)."""

    __tablename__ = "sessoes"

    id: Mapped[int] = mapped_column(primary_key=True)
    usuario_id: Mapped[int] = mapped_column(
        ForeignKey("usuarios.id", ondelete="CASCADE"), index=True
    )
    chave_hash: Mapped[str] = mapped_column(String(64), unique=True)
    versao: Mapped[int] = mapped_column(Integer)
    dispositivo: Mapped[str] = mapped_column(String(120))  # "Chrome no Android"
    ip_parcial: Mapped[str | None] = mapped_column(String(64))  # "200.150.x.x" (nunca o IP todo)
    dois_fatores: Mapped[bool] = mapped_column(
        Boolean, default=False, server_default=text("false")
    )  # entrou com o código (ou ativou nesta sessão)
    criada_em: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    ultimo_acesso: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    expira_em: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    encerrada_em: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    encerrada_motivo: Mapped[str | None] = mapped_column(String(40))


class ConfiguracaoSeguranca(Base):
    """Ajustes de segurança feitos pelo dono. Linha única (id = 1)."""

    __tablename__ = "configuracao_seguranca"

    id: Mapped[int] = mapped_column(primary_key=True)
    # Perfis que só usam o sistema com a verificação em duas etapas ativa ("dono", "gerente"...).
    dois_fatores_perfis: Mapped[list[str]] = mapped_column(
        JSONB, default=list, server_default=text("'[]'::jsonb")
    )
    atualizado_em: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )


# ---------- Minha área (área pessoal de cada usuário) ----------
#
# Coisas da pessoa que não têm relação com a RC Motos (contas de casa, salário, o carro dela).
# Tabelas próprias, todas com `usuario_id`: nada daqui entra no painel, no resultado do mês, no
# relatório do contador nem nas respostas do assistente, e as rotas (`/minha-area`) só leem e
# gravam o que é da pessoa logada — não há rota para ver a área de outra pessoa, nem para o dono.
# O histórico dessas tabelas vai para `pessoal_historico` (não para `audit_log`, que o dono vê).


class TipoPessoal(enum.StrEnum):
    despesa = "despesa"  # saída: conta, compra, gasto com o veículo
    receita = "receita"  # entrada: salário, aluguel recebido, pró-labore


class TipoVeiculoPessoal(enum.StrEnum):
    moto = "moto"
    carro = "carro"
    outro = "outro"


class ItemVeiculoPessoal(enum.StrEnum):
    ipva = "ipva"
    licenciamento = "licenciamento"
    seguro = "seguro"
    revisao = "revisao"
    manutencao = "manutencao"
    multa = "multa"
    financiamento = "financiamento"
    combustivel = "combustivel"
    outro = "outro"


class CategoriaPessoal(Base):
    """Categoria da área pessoal (de despesa ou de receita), de cada pessoa."""

    __tablename__ = "pessoal_categorias"
    __table_args__ = (
        Index(
            "uq_pessoal_categorias_nome",
            "usuario_id",
            "tipo",
            text("lower(nome)"),
            unique=True,
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    usuario_id: Mapped[int] = mapped_column(ForeignKey("usuarios.id"), index=True)
    tipo: Mapped[TipoPessoal] = mapped_column(_enum(TipoPessoal))
    nome: Mapped[str] = mapped_column(String(60))
    ativa: Mapped[bool] = mapped_column(Boolean, default=True, server_default=text("true"))
    ordem: Mapped[int] = mapped_column(Integer, default=0, server_default=text("0"))


class VeiculoPessoal(Base):
    """Veículo da pessoa (não é do estoque da loja): IPVA, licenciamento, seguro e revisão são
    lançamentos ligados a ele, com aviso 15 dias, 7 dias e no dia do vencimento."""

    __tablename__ = "pessoal_veiculos"

    id: Mapped[int] = mapped_column(primary_key=True)
    usuario_id: Mapped[int] = mapped_column(ForeignKey("usuarios.id"), index=True)
    tipo: Mapped[TipoVeiculoPessoal] = mapped_column(_enum(TipoVeiculoPessoal))
    descricao: Mapped[str] = mapped_column(String(120))  # "Hilux prata", "CG da Ana"
    placa: Mapped[str | None] = mapped_column(String(10))
    ano: Mapped[int | None] = mapped_column(Integer)
    cor: Mapped[str | None] = mapped_column(String(40))
    observacao: Mapped[str | None] = mapped_column(Text)
    # Falso = vendido ou guardado: sai das listas e dos avisos, o histórico de gastos fica.
    ativo: Mapped[bool] = mapped_column(Boolean, default=True, server_default=text("true"))
    criado_em: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    atualizado_em: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )


class RecorrentePessoal(Base):
    """Lançamento que se repete todo mês (aluguel da casa, salário, plano de saúde). Gerado uma vez
    por mês, como o da loja (`gerada_ate` e a chave única do lançamento)."""

    __tablename__ = "pessoal_recorrentes"

    id: Mapped[int] = mapped_column(primary_key=True)
    usuario_id: Mapped[int] = mapped_column(ForeignKey("usuarios.id"), index=True)
    tipo: Mapped[TipoPessoal] = mapped_column(_enum(TipoPessoal))
    categoria_id: Mapped[int] = mapped_column(ForeignKey("pessoal_categorias.id"))
    veiculo_id: Mapped[int | None] = mapped_column(
        ForeignKey("pessoal_veiculos.id", ondelete="SET NULL")
    )
    item_veiculo: Mapped[ItemVeiculoPessoal | None] = mapped_column(_enum(ItemVeiculoPessoal))
    descricao: Mapped[str] = mapped_column(String(200))
    valor: Mapped[Decimal] = mapped_column(Dinheiro)
    dia: Mapped[int] = mapped_column(Integer)  # 31 = último dia do mês
    observacao: Mapped[str | None] = mapped_column(Text)
    inicio: Mapped[date] = mapped_column(Date)  # dia 1
    fim: Mapped[date | None] = mapped_column(Date)  # dia 1; vazio = sem fim
    ativa: Mapped[bool] = mapped_column(Boolean, default=True, server_default=text("true"))
    gerada_ate: Mapped[date | None] = mapped_column(Date)
    criado_em: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    atualizado_em: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )

    categoria: Mapped[CategoriaPessoal] = relationship()
    veiculo: Mapped[VeiculoPessoal | None] = relationship()


class LancamentoPessoal(Base):
    """Despesa ou receita da pessoa. Sem `data_pagamento` = a pagar (ou a receber).

    O comprovante fica em COMPROVANTES_DIR/pessoal/<usuário>/ e só sai para a própria pessoa."""

    __tablename__ = "pessoal_lancamentos"
    __table_args__ = (
        Index("ix_pessoal_lancamentos_mes", "usuario_id", "competencia"),
        Index("ix_pessoal_lancamentos_vencimento", "usuario_id", "vencimento"),
        Index(
            "uq_pessoal_lancamentos_recorrente",
            "recorrente_id",
            "competencia",
            unique=True,
            postgresql_where=text("recorrente_id IS NOT NULL"),
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    usuario_id: Mapped[int] = mapped_column(ForeignKey("usuarios.id"))
    tipo: Mapped[TipoPessoal] = mapped_column(_enum(TipoPessoal))
    categoria_id: Mapped[int] = mapped_column(ForeignKey("pessoal_categorias.id"), index=True)
    veiculo_id: Mapped[int | None] = mapped_column(
        ForeignKey("pessoal_veiculos.id", ondelete="SET NULL"), index=True
    )
    item_veiculo: Mapped[ItemVeiculoPessoal | None] = mapped_column(_enum(ItemVeiculoPessoal))
    descricao: Mapped[str] = mapped_column(String(200))
    valor: Mapped[Decimal] = mapped_column(Dinheiro)
    competencia: Mapped[date] = mapped_column(Date)  # mês do lançamento (dia 1)
    vencimento: Mapped[date | None] = mapped_column(Date)  # ou data prevista da receita
    data_pagamento: Mapped[date | None] = mapped_column(Date)  # pago / recebido em
    observacao: Mapped[str | None] = mapped_column(Text)
    comprovante_arquivo: Mapped[str | None] = mapped_column(String(255))
    comprovante_nome: Mapped[str | None] = mapped_column(String(200))
    comprovante_tipo: Mapped[str | None] = mapped_column(String(60))
    recorrente_id: Mapped[int | None] = mapped_column(
        ForeignKey("pessoal_recorrentes.id", ondelete="SET NULL")
    )
    criado_em: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    atualizado_em: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )

    categoria: Mapped[CategoriaPessoal] = relationship()
    veiculo: Mapped[VeiculoPessoal | None] = relationship()

    @property
    def quitado(self) -> bool:
        return self.data_pagamento is not None


class HistoricoPessoal(Base):
    """Histórico da área pessoal (quem, quando, o quê), visível só para a própria pessoa.
    Preenchido pelo mesmo listener do audit log (`app/audit.py`), em tabela separada."""

    __tablename__ = "pessoal_historico"
    __table_args__ = (Index("ix_pessoal_historico_usuario", "usuario_id", "id"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    usuario_id: Mapped[int] = mapped_column(ForeignKey("usuarios.id"))
    acao: Mapped[str] = mapped_column(String(30))
    entidade: Mapped[str] = mapped_column(String(40))
    entidade_id: Mapped[int | None] = mapped_column(Integer)
    resumo: Mapped[str | None] = mapped_column(String(300))
    alteracoes: Mapped[dict | None] = mapped_column(JSONB)
    criado_em: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


# ---------- Histórico do Asaas (espelho da conta, só leitura) ----------
# Cópia do que está no Asaas (clientes e cobranças, inclusive de antes do sistema), para
# consultar. Não é dado de negócio do sistema: nada aqui vira venda, parcela, régua ou painel,
# e só `app/historico_asaas.py` grava (por SQL direto, sem audit log, como o cache da FIPE).


class AsaasSincronizacao(Base):
    """Cada vez que o espelho foi atualizado (pela tela ou pelo agendador)."""

    __tablename__ = "asaas_sincronizacoes"

    id: Mapped[int] = mapped_column(primary_key=True)
    iniciada_em: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
    terminada_em: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    situacao: Mapped[str] = mapped_column(String(12))  # rodando | ok | erro
    por_id: Mapped[int | None] = mapped_column(ForeignKey("usuarios.id"))  # vazio = agendador
    clientes: Mapped[int | None] = mapped_column(Integer)
    cobrancas: Mapped[int | None] = mapped_column(Integer)
    erro: Mapped[str | None] = mapped_column(String(500))


class AsaasCliente(Base):
    __tablename__ = "asaas_clientes"

    id: Mapped[str] = mapped_column(String(40), primary_key=True)  # cus_...
    nome: Mapped[str | None] = mapped_column(String(200))
    cpf_cnpj: Mapped[str | None] = mapped_column(String(20), index=True)
    email: Mapped[str | None] = mapped_column(String(200))
    telefone: Mapped[str | None] = mapped_column(String(30))
    celular: Mapped[str | None] = mapped_column(String(30))
    cadastrado_em: Mapped[date | None] = mapped_column(Date)  # dateCreated no Asaas
    excluido: Mapped[bool] = mapped_column(Boolean, default=False)
    dados: Mapped[dict] = mapped_column(JSONB)  # o registro inteiro, como veio
    sincronizacao_id: Mapped[int] = mapped_column(Integer)
    atualizado_em: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )


class AsaasCobrancaEspelho(Base):
    __tablename__ = "asaas_cobrancas"

    id: Mapped[str] = mapped_column(String(40), primary_key=True)  # pay_...
    cliente_id: Mapped[str | None] = mapped_column(String(40), index=True)
    parcelamento_id: Mapped[str | None] = mapped_column(String(60), index=True)
    numero_parcela: Mapped[int | None] = mapped_column(Integer)
    valor: Mapped[Decimal | None] = mapped_column(Dinheiro)
    valor_liquido: Mapped[Decimal | None] = mapped_column(Dinheiro)
    status: Mapped[str | None] = mapped_column(String(40), index=True)
    forma: Mapped[str | None] = mapped_column(String(20))  # billingType
    vencimento: Mapped[date | None] = mapped_column(Date, index=True)
    pago_em: Mapped[date | None] = mapped_column(Date)
    criada_em: Mapped[date | None] = mapped_column(Date)  # dateCreated no Asaas
    descricao: Mapped[str | None] = mapped_column(String(500))
    referencia_externa: Mapped[str | None] = mapped_column(String(100))
    link_fatura: Mapped[str | None] = mapped_column(String(300))
    # Sumiu do Asaas (excluída lá) desde a última atualização completa.
    excluida: Mapped[bool] = mapped_column(Boolean, default=False)
    dados: Mapped[dict] = mapped_column(JSONB)
    sincronizacao_id: Mapped[int] = mapped_column(Integer)
    atualizado_em: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )


# ---------- BNDV (sistema que a loja usava antes): app/importacao_bndv.py


class CompraAnterior(Base):
    """Veículo que o cliente comprou antes do sistema (histórico do BNDV). Não é venda: o BNDV
    não traz valores, então nada disto entra em faturamento, lucro, comissão nem metas. Aparece
    na ficha do cliente, na busca por placa e, só como quantidade, no painel ("Antes do
    sistema", `GET /painel/historico`). Quando o cliente pagou em carnê do Asaas, a compra fica
    ligada à venda importada (`venda_id`), e o veículo dela ganha a placa e o modelo do BNDV."""

    __tablename__ = "compras_anteriores"
    __table_args__ = (
        UniqueConstraint("origem", "placa", "data_venda", name="uq_compras_anteriores"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    origem: Mapped[str] = mapped_column(String(20), default="bndv")
    cliente_id: Mapped[int | None] = mapped_column(
        ForeignKey("clientes.id", ondelete="SET NULL"), index=True
    )
    comprador: Mapped[str] = mapped_column(String(160))  # como estava no BNDV
    placa: Mapped[str | None] = mapped_column(String(7), index=True)  # "Sem placa" no BNDV
    veiculo: Mapped[str] = mapped_column(String(160))  # descrição do BNDV
    data_entrada: Mapped[date | None] = mapped_column(Date)  # cadastro do veículo no BNDV
    data_venda: Mapped[date] = mapped_column(Date)
    importado_em: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
    importado_por_id: Mapped[int | None] = mapped_column(ForeignKey("usuarios.id"))
    # O carnê do Asaas desta compra (venda importada do mesmo cliente, `app/cruzamento.py`).
    venda_id: Mapped[int | None] = mapped_column(
        ForeignKey("vendas.id", ondelete="SET NULL"), unique=True
    )


class DecisaoEstoqueBndv(enum.StrEnum):
    pendente = "pendente"  # ninguém conferiu ainda
    ligado = "ligado"  # é um veículo que já está no sistema (a placa foi preenchida nele)
    cadastrado = "cadastrado"  # entrou como veículo novo
    ignorado = "ignorado"  # não está mais na loja


class EstoqueBndv(Base):
    """Veículo que o BNDV dava como em estoque ou em compra. Nada entra no estoque sozinho:
    alguém confere e decide (ligar a um veículo do sistema, cadastrar como novo ou ignorar)."""

    __tablename__ = "bndv_estoque"

    id: Mapped[int] = mapped_column(primary_key=True)
    placa: Mapped[str] = mapped_column(String(7), unique=True)
    veiculo: Mapped[str] = mapped_column(String(160))
    em_compra: Mapped[bool] = mapped_column(Boolean, default=False)  # "Em compra" no BNDV
    data_entrada: Mapped[date | None] = mapped_column(Date)
    decisao: Mapped[DecisaoEstoqueBndv] = mapped_column(
        _enum(DecisaoEstoqueBndv), default=DecisaoEstoqueBndv.pendente
    )
    veiculo_id: Mapped[int | None] = mapped_column(ForeignKey("veiculos.id", ondelete="SET NULL"))
    decidido_por_id: Mapped[int | None] = mapped_column(ForeignKey("usuarios.id"))
    decidido_em: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    importado_em: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )

    veiculo_ref: Mapped["Veiculo | None"] = relationship()
