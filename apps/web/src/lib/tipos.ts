// Espelha os schemas da API (apps/api/app/schemas.py). Dinheiro vem como texto ("14900.00").

export type Perfil = "dono" | "gerente" | "financeiro" | "vendedor";
export type TipoVeiculo = "moto" | "carro";
export type Situacao =
  | "compra"
  | "documentacao"
  | "preparacao"
  | "a_venda"
  | "vendido"
  | "pos_venda"
  | "concluido";
export type TipoCusto = "manutencao" | "documentacao" | "debito" | "outro";
export type FormaPagamento = "a_vista" | "financiado_banco" | "parcelado_loja";
export type RegraComissao = "percentual_lucro" | "percentual_venda" | "valor_fixo";
export type StatusComissao = "pendente" | "paga" | "cancelada";

export type Permissao =
  | "estoque.ver"
  | "estoque.editar"
  | "custos.ver"
  | "procedencia.consultar"
  | "vendas.registrar"
  | "vendas.ver_todas"
  // acompanhar as próprias vendas depois de registradas (nenhum perfil base: o vendedor
  // registra e a venda fica com a gerência, decisão da loja de 07/12/2026)
  | "vendas.acompanhar"
  // quadro da linha do veículo (o vendedor não vê)
  | "quadro.ver"
  // Histórico do Asaas (espelho da conta, só leitura): só a conta de TI (chave no usuário) até
  // liberar para a equipe; depois, dono, gerente e financeiro
  | "asaas.historico"
  // trazer os carnês de antes do sistema como vendas importadas (TI; depois de liberar, o dono)
  | "asaas.importar"
  // ver as vendas importadas na cobrança (TI; depois de liberar, todos)
  | "asaas.importadas"
  | "vendas.cancelar"
  | "clientes.ver"
  | "bndv.importar"
  | "comissoes.ver_todas"
  | "comissoes.pagar"
  | "comissoes.definir"
  | "painel.ver"
  | "usuarios.gerir"
  | "aportes.ver"
  | "historico.ver"
  | "historico.veiculo_ver"
  | "configuracoes.editar"
  | "cobranca.ver"
  | "cobranca.gerir"
  | "linha.pos_venda"
  | "cobranca.negociar"
  | "cobranca.aprovar_acordo"
  // Venda nova: receber veículo na troca (entra no estoque com valor de compra)
  | "vendas.troca"
  // ---------- Despesas, resultado do mês, relatório do contador e metas
  | "despesas.ver"
  | "despesas.editar"
  | "despesas.categorias"
  | "relatorio.contador"
  | "metas.ver_todas"
  | "metas.definir"
  // interessados e documentos
  | "interessados.ver"
  | "interessados.gerir"
  | "documentos.veiculo"
  | "documentos.cliente_ver"
  | "documentos.cliente_editar"
  // biblioteca de modelos de documentos (contrato, recibo, termos, notificação): dono e gerente
  | "documentos.modelos"
  // Minha área: a área pessoal da própria pessoa (o dono libera pessoa a pessoa em Equipe)
  | "area_pessoal";

export interface Usuario {
  id: number;
  nome: string;
  email: string;
  perfil: Perfil;
  ativo: boolean;
  acesso_aportes: boolean;
  /** Minha área liberada pelo dono */
  acesso_area_pessoal: boolean;
  /** conta de TI: histórico do Asaas e vendas importadas antes de liberar para a equipe */
  acesso_historico_asaas: boolean;
  comissao_regra: RegraComissao | null;
  comissao_valor: string | null;
  // --- Segurança ---
  dois_fatores_ativo: boolean;
}

export interface Eu extends Usuario {
  permissoes: Permissao[];
  dados_demo: boolean;
  /** o assistente responde perguntas sobre vendas, estoque e financeiro */
  ia_ligada: boolean;
  /** dá para falar com o assistente (transcrição do áudio) */
  voz_ligada: boolean;
  // --- Segurança: duas etapas ---
  /** o dono exige a verificação em duas etapas para o perfil desta pessoa */
  dois_fatores_exigido: boolean;
  /** exigida e esta sessão não passou por ela: só "Minha conta" funciona até ativar */
  dois_fatores_pendente: boolean;
  /** null = duas etapas desligadas */
  codigos_recuperacao_restantes: number | null;
}

export interface PessoaRef {
  id: number;
  nome: string;
}

/** Sem foto, o que aparece (a mesma lista de `schemas.IlustracaoEscolha`) */
export type IlustracaoEscolha =
  | "automatica"
  | "nenhuma"
  | "moto-street"
  | "moto-cub"
  | "moto-scooter"
  | "moto-trail"
  | "moto-esportiva"
  | "moto-custom"
  | "carro-hatch"
  | "carro-sedan"
  | "carro-suv"
  | "carro-picape";

export interface Veiculo {
  id: number;
  tipo: TipoVeiculo;
  marca: string;
  modelo: string;
  descricao: string;
  ano_fabricacao: number | null;
  ano_modelo: number | null;
  cor: string | null;
  km: number | null;
  placa: string | null;
  preco_venda: string | null;
  situacao: Situacao;
  situacao_desde: string;
  dias_na_situacao: number;
  foto_capa: string | null;
  /** desenho do veículo (fundo transparente): aparece enquanto não há foto */
  ilustracao_url: string | null;
  /** sem foto: "automatica", uma silhueta ou "nenhuma" */
  ilustracao_escolha: IlustracaoEscolha;
  /** tem laudo de procedência que vale (a mesma regra do site) */
  laudo_valido: boolean;
  /** o site mostra o preço deste veículo (padrão: não) */
  mostrar_preco: boolean;
  /** valor de compra ainda não informado: pode ir à venda, mas não é vendido */
  falta_valor_compra: boolean;
  /** veículo de venda importada do Asaas (carnê de antes do sistema): fora do estoque */
  importado: boolean;
  valor_compra: string | null;
  total_custos: string | null;
  custo_total: string | null;
  lucro_previsto: string | null;
}

export interface Custo {
  id: number;
  tipo: TipoCusto;
  descricao: string;
  valor: string;
  data: string;
}

export interface Foto {
  id: number;
  url: string;
  miniatura_url: string;
}

export interface VeiculoDetalhe extends Veiculo {
  chassi: string | null;
  renavam: string | null;
  data_compra: string | null;
  observacoes: string | null;
  /** imposto estimado se vender pelo preço anunciado (só com custos.ver) */
  imposto_previsto: string | null;
  fotos: Foto[];
  custos: Custo[] | null;
  /** venda nova: entrou no estoque na troca desta venda */
  troca_da_venda?: number | null;
  /** só para quem exclui veículo (dono): vendas canceladas que saem junto na exclusão */
  vendas_canceladas?: number;
  /** só para o dono: por que não dá para excluir (carnê no Asaas, comissão paga…) */
  exclusao_bloqueada?: string | null;
  venda: {
    id: number;
    data_venda: string;
    valor: string;
    forma: FormaPagamento;
    cliente: PessoaRef;
    vendedor: PessoaRef;
    lucro: string | null;
    imposto: string | null;
    lucro_liquido: string | null;
    /** comissoes.ver_todas ou a própria venda; `comissao_visivel` falso = não pode ver */
    comissao: ComissaoResumo | null;
    comissao_visivel: boolean;
    /** carnê de antes do sistema, importado do Asaas (só cobrança) */
    importada: boolean;
  } | null;
  // avaliação FIPE guardada no veículo (referência; vê quem vê o estoque)
  fipe_codigo: string | null;
  fipe_valor: string | null;
  fipe_referencia: string | null;
  fipe_descricao: string | null;
  fipe_chave: string | null;
}

export interface Cliente {
  id: number;
  nome: string;
  cpf_cnpj: string | null;
  telefone: string | null;
  email: string | null;
  endereco: string | null;
  // Venda nova: endereço em campos e o texto pronto
  cep?: string | null;
  logradouro?: string | null;
  numero?: string | null;
  complemento?: string | null;
  bairro?: string | null;
  cidade?: string | null;
  uf?: string | null;
  endereco_completo?: string | null;
  /** pediu para não receber cobrança automática */
  cobranca_optout: boolean;
  // Vindos do BNDV (sistema anterior); a tela também edita
  rg?: string | null;
  /** AAAA-MM-DD */
  data_nascimento?: string | null;
  telefone2?: string | null;
  como_conheceu?: string | null;
}

export interface ComissaoResumo {
  id: number;
  valor: string;
  status: StatusComissao;
  regra: RegraComissao;
  regra_valor: string;
  paga_em?: string | null;
}

/** Comissão de uma venda: a regra e o valor valem só para ela. */
export interface ComissaoDefinir {
  regra: RegraComissao;
  valor: string;
}

/** Para escolher o vendedor; a regra de comissão só vem para quem define comissão. */
export interface VendedorOpcao extends PessoaRef {
  comissao_regra?: RegraComissao | null;
  comissao_valor?: string | null;
}

export interface Venda {
  id: number;
  data_venda: string;
  valor: string;
  /** venda nova: preço anunciado no dia da venda */
  preco_anunciado?: string | null;
  /** venda nova: as partes que somam o valor */
  pagamentos?: PagamentoVenda[];
  forma: FormaPagamento;
  status: "ativa" | "cancelada";
  veiculo: { id: number; descricao: string; tipo: TipoVeiculo; placa: string | null };
  cliente: Cliente;
  vendedor: PessoaRef;
  banco: string | null;
  entrada: string | null;
  numero_parcelas: number | null;
  valor_parcela: string | null;
  primeiro_vencimento: string | null;
  observacoes: string | null;
  motivo_cancelamento: string | null;
  cancelada_em: string | null;
  valor_compra: string | null;
  total_custos: string | null;
  lucro: string | null;
  imposto_aliquota: string | null;
  imposto: string | null;
  lucro_liquido: string | null;
  comissao: ComissaoResumo | null;
  /** parcelado na loja: situação do carnê no Asaas */
  cobranca: CobrancaResumo | null;
  /** entrega do veículo (termo de responsabilidade): ISO 8601 com fuso; null = não informada */
  entregue_em: string | null;
  km_entrega: number | null;
  /** venda cancelada: dados da devolução (termo de devolução), se já informados */
  devolucao: Devolucao | null;
  /** quanto o comprador pagou à loja em dinheiro (entradas e parcelas pagas): referência
   * para preencher a devolução */
  valor_pago: string | null;
  /** a loja dá garantia contratual? Sem ela, não há termo de garantia */
  tem_garantia: boolean;
  /** aviso depois da ação (ex.: cobranças que ficaram no Asaas ao cancelar) */
  aviso: string | null;
  /** carnê de antes do sistema, importado do Asaas: só cobrança (sem lucro, comissão,
   * documentos, cancelamento ou entrega por aqui) */
  importada: boolean;
}

export type FormaDevolucao = "pix" | "dinheiro" | "transferencia" | "estorno_cartao" | "outro";

/** Dados da devolução na venda cancelada (termo de devolução). Valores em string ("14400.00"). */
export interface Devolucao {
  data_devolucao: string | null;
  /** "14:30:00" (horário da loja) */
  hora_devolucao: string | null;
  km_devolucao: number | null;
  valor_devolvido: string | null;
  forma_devolucao: FormaDevolucao | null;
  valor_retido: string | null;
  motivo_retencao: string | null;
  observacoes: string | null;
  /** venda financiada: como fica o financiamento (quem quita com o banco, baixa do gravame) */
  financiamento_situacao: string | null;
  atualizado_em: string;
}

/** Corpo de PUT /vendas/{id}/devolucao e do campo `devolucao` de POST /vendas/{id}/cancelar.
 * Tudo opcional; no PUT o corpo inteiro substitui o que estava. Retido > 0 exige o motivo. */
export interface DevolucaoEditar {
  data_devolucao?: string | null;
  /** "14:30" (horário da loja) */
  hora_devolucao?: string | null;
  km_devolucao?: number | null;
  valor_devolvido?: string | null;
  forma_devolucao?: FormaDevolucao | null;
  valor_retido?: string | null;
  motivo_retencao?: string | null;
  observacoes?: string | null;
  financiamento_situacao?: string | null;
  /** devolvido + retido diferente do pago: só grava com esta confirmação (422 sem ela) */
  confirmar_diferenca?: boolean;
}

/** Corpo de POST /vendas/{id}/cancelar */
export interface VendaCancelar {
  motivo: string;
  devolucao?: DevolucaoEditar | null;
}

/** Corpo de PATCH /vendas/{id}/entrega (só os campos enviados mudam; sem fuso = horário da loja) */
export interface EntregaEditar {
  entregue_em?: string | null;
  km_entrega?: number | null;
}

export interface Configuracao {
  /** % do imposto estimado sobre a margem (venda − compra); "0.00" = não calcula */
  imposto_margem_aliquota: string;
}

export interface Comissao extends ComissaoResumo {
  paga_em: string | null;
  vendedor: PessoaRef;
  venda_id: number;
  data_venda: string;
  valor_venda: string;
  veiculo: string;
  veiculo_id: number;
  /** custos.ver */
  lucro: string | null;
  /** Venda cancelada: a comissão a pagar vira "cancelada"; a já paga pede o acerto. */
  venda_cancelada: boolean;
  cancelada_em: string | null;
  motivo_cancelamento: string | null;
  precisa_acerto: boolean;
  acerto_em: string | null;
  acerto_forma: AcertoForma | null;
  acerto_obs: string | null;
  acerto_por: PessoaRef | null;
}

export type AcertoForma = "devolvida" | "descontada" | "mantida";

export interface VendaSemComissao {
  venda_id: number;
  data_venda: string;
  valor_venda: string;
  lucro: string | null;
  veiculo: string;
  veiculo_id: number;
  vendedor: PessoaRef;
}

export interface ComissaoPorVendedor {
  vendedor: PessoaRef;
  vendas: number;
  total: string;
  pago: string;
  pendente: string;
}

export interface RelatorioComissoes {
  mes: string;
  itens: Comissao[];
  por_vendedor: ComissaoPorVendedor[];
  total: string;
  pendente: string;
  /** só para quem define comissão */
  vendas_sem_comissao: VendaSemComissao[];
  /** comissões pagas de vendas canceladas sem acerto, de qualquer mês */
  pendentes_acerto: Comissao[];
}

export interface Aportes {
  itens: { id: number; data: string; valor: string; descricao: string; registrado_por: string | null }[];
  total: string;
}

export interface Evento {
  id: number;
  usuario_id: number | null;
  usuario_nome: string | null;
  acao: string;
  entidade: string;
  entidade_id: number | null;
  veiculo_id: number | null;
  resumo: string | null;
  alteracoes: Record<string, unknown> | null;
  criado_em: string;
}

export interface NumerosPeriodo {
  vendas: number;
  faturamento: string;
  lucro: string;
  /** estimado, sobre a margem de cada venda */
  imposto: string;
  lucro_liquido: string;
  ticket_medio: string | null;
}

export interface MesPainel {
  mes: string;
  total: NumerosPeriodo;
  moto: NumerosPeriodo;
  carro: NumerosPeriodo;
}

export interface Painel {
  hoje: string;
  mes_atual: MesPainel;
  meses: MesPainel[];
  estoque: {
    por_situacao: Record<Situacao, number>;
    em_estoque: number;
    capital_investido: string;
    potencial_venda: string;
  };
  parados: { id: number; descricao: string; situacao: Situacao; dias: number }[];
  dias_parado_alerta: number;
  comissoes_mes: ComissaoPorVendedor[];
}

// ---------- Procedência e site público ----------

export type Semaforo = "verde" | "amarelo" | "vermelho";

export interface ItemLaudo {
  chave: string;
  titulo: string;
  situacao: "ok" | "atencao" | "alerta";
  detalhe: string;
}

export interface MarcoHistorico {
  quando: string;
  titulo: string;
  detalhe: string | null;
}

export interface Laudo {
  id: number;
  placa: string;
  semaforo: Semaforo;
  ilustrativo: boolean;
  provedor: string;
  criado_em: string;
  consultado_por: string | null;
  veiculo_id: number | null;
  veiculo_descricao: string | null;
  dados_veiculo: {
    marca_modelo?: string;
    ano_fabricacao?: number | null;
    ano_modelo?: number | null;
    cor?: string | null;
    tipo?: TipoVeiculo;
    municipio?: string;
    uf?: string;
    /** chassi no cadastro nacional (só provedor real) */
    chassi?: string;
  };
  itens: ItemLaudo[];
  historico: MarcoHistorico[];
}

export interface VeiculoPublico {
  id: number;
  tipo: TipoVeiculo;
  marca: string;
  modelo: string;
  ano_fabricacao: number | null;
  ano_modelo: number | null;
  cor: string | null;
  km: number | null;
  /** só quando a loja liga "Mostrar preço no site" no veículo; sem isso, "Quer saber mais?" */
  preco: string | null;
  placa_mascarada: string | null;
  fotos: Foto[];
  /** desenho do veículo, para quando ainda não há foto (a foto passa na frente); só com a escolha "automatica" */
  ilustracao_url: string | null;
  /** sem foto: "automatica", uma silhueta ou "nenhuma" */
  ilustracao_escolha: IlustracaoEscolha;
  dias_na_loja: number;
  semaforo: Semaforo | null;
  /** última mudança no anúncio (sitemap e versão da imagem de compartilhamento) */
  atualizado_em: string;
}

/** O que o site conta (POST /publico/eventos): visita à página e clique no WhatsApp, pela origem. */
export type TipoEventoSite = "visualizacao" | "whatsapp_cartao" | "whatsapp_pagina" | "whatsapp_proposta";

export interface NumerosProcura {
  visualizacoes: number;
  cliques: number;
  cliques_cartao: number;
  cliques_pagina: number;
  cliques_proposta: number;
}

export interface ProcuraVeiculo {
  /** tamanho da janela de `recente` */
  dias: number;
  recente: NumerosProcura;
  total: NumerosProcura;
}

export interface VeiculoProcurado {
  id: number;
  descricao: string;
  situacao: Situacao;
  foto_capa: string | null;
  visualizacoes: number;
  cliques: number;
}

export interface MaisProcurados {
  dias: number;
  veiculos: VeiculoProcurado[];
}

export interface CatalogoPublico {
  veiculos: VeiculoPublico[];
  ilustrativo: boolean;
}

export interface ProcedenciaPublica {
  placa: string;
  veiculo: VeiculoPublico;
  semaforo: Semaforo | null;
  consultado_em: string | null;
  ilustrativo: boolean;
  itens: ItemLaudo[];
  historico: MarcoHistorico[];
}

// ---------- Assistente (cadastro de veículo por mensagem) ----------

/** O que o assistente já entendeu: os campos do cadastro, todos opcionais. */
export interface RascunhoAssistente {
  tipo: TipoVeiculo | null;
  marca: string | null;
  modelo: string | null;
  ano_fabricacao: number | null;
  ano_modelo: number | null;
  cor: string | null;
  km: number | null;
  placa: string | null;
  chassi: string | null;
  renavam: string | null;
  valor_compra: string | null;
  preco_venda: string | null;
  situacao: Situacao | null;
  observacoes: string | null;
  /** AAAA-MM-DD */
  data_compra: string | null;
}

/** Venda por mensagem: os campos da baixa de venda, todos opcionais até a confirmação. */
export interface VendaRascunhoAssistente {
  veiculo_id: number | null;
  comprador: string | null;
  telefone: string | null;
  cpf_cnpj: string | null;
  valor: string | null;
  forma: FormaPagamento | null;
  banco: string | null;
  entrada: string | null;
  numero_parcelas: number | null;
  valor_parcela: string | null;
  primeiro_vencimento: string | null;
  vendedor_id: number | null;
  data_venda: string | null;
}

export type CampoRemovivelAssistente =
  | "preco_venda"
  | "placa"
  | "chassi"
  | "renavam"
  | "cor"
  | "km"
  | "ano_fabricacao"
  | "ano_modelo"
  | "observacoes"
  | "data_compra";

/** Alteração de um veículo do estoque por mensagem: o que muda e o que é apagado. */
export interface EdicaoRascunhoAssistente {
  veiculo_id: number | null;
  mudancas: RascunhoAssistente;
  remover: CampoRemovivelAssistente[];
}

/** Uma pergunta respondida pela IA, guardada para perguntas de seguimento ("e em setembro?"). */
export interface TrocaAssistente {
  pergunta: string;
  resposta: string;
}

/** Vai e volta a cada mensagem: o servidor não guarda a conversa. */
export interface EstadoAssistente {
  rascunho: RascunhoAssistente;
  /** últimas trocas com a IA (no máximo 6), só texto */
  historico: TrocaAssistente[];
  /** campo que o assistente acabou de perguntar, ou "confirmacao" */
  aguardando:
    | "tipo"
    | "marca"
    | "modelo"
    | "valor_compra"
    | "preco_venda"
    | "placa"
    | "chassi"
    | "confirmacao"
    | "data_compra"
    | "veiculo"
    | "comprador"
    | "valor_venda"
    | "forma"
    | "vendedor"
    | "numero_parcelas"
    | "valor_parcela"
    | "primeiro_vencimento"
    | "data_venda"
    | "mudanca"
    | null;
  /** o que está em andamento: cadastro (padrão), venda ou alteração de um veículo */
  modo: "cadastro" | "venda" | "edicao" | null;
  venda: VendaRascunhoAssistente | null;
  edicao: EdicaoRascunhoAssistente | null;
  /** veículos (ou vendedores) que o assistente listou para a pessoa escolher */
  candidatos: number[];
}

export interface ItemFicha {
  campo: string;
  rotulo: string;
  /** já formatado pelo servidor: "R$ 11.500,00", "18.500 km", "ABC-1D23" */
  valor: string;
  /** lucro previsto e imposto estimado (só com custos.ver) */
  calculado: boolean;
  /** na alteração de um veículo: o valor que está gravado hoje */
  antes: string | null;
}

/** Resposta pronta que a tela mostra como botão (ex.: um dos veículos listados). */
export interface OpcaoAssistente {
  rotulo: string;
  mensagem: string;
}

/** POST /assistente/audio: o que a pessoa falou, em texto (o áudio não fica guardado). */
export interface AssistenteAudio {
  texto: string;
}

export interface VendaRegistradaAssistente {
  id: number;
  veiculo_id: number;
  descricao: string;
  comprador: string;
  valor: string;
}

export interface CampoAssistente {
  campo: string;
  rotulo: string;
}

export interface VeiculoCriadoAssistente {
  id: number;
  descricao: string;
  placa: string | null;
}

/** Veículo que já usa a placa ou o chassi do rascunho. */
export interface DuplicadoAssistente {
  id: number;
  descricao: string;
  campo: "placa" | "chassi";
}

/**
 * Tabela completa de um relatório pedido à IA (em atraso, quitados, a receber, estoque).
 * Sai direto da consulta ao banco, não do texto do modelo: os números são os da tela.
 */
export interface RelatorioAssistente {
  titulo: string;
  colunas: string[];
  /** já formatadas (R$ 1.234,56, DD/MM/AAAA); "" = vazio */
  linhas: string[][];
  /** totais ("12 clientes · R$ 8.400,00 em atraso") */
  rodape: string | null;
  /** endereço da tela com os mesmos dados ("/cobranca") */
  tela: string | null;
  tela_nome: string | null;
}

export interface RespostaAssistente {
  /** texto simples, com quebras de linha */
  resposta: string;
  estado: EstadoAssistente;
  ficha: ItemFicha[];
  /** obrigatórios que faltam */
  faltando: CampoAssistente[];
  /** opcionais importantes que faltam */
  sugeridos: CampoAssistente[];
  /** obrigatórios preenchidos e válidos */
  pronto: boolean;
  acao: "nenhuma" | "confirmar" | "cancelado" | "criado" | "atualizado" | "registrado";
  /** quando acao === "criado" ou "atualizado" */
  veiculo: VeiculoCriadoAssistente | null;
  duplicado: DuplicadoAssistente | null;
  /** suposições feitas ("Considerei 2022 como ano de fabricação e do modelo.") */
  avisos: string[];
  /** "ia": resposta de pergunta sobre o negócio */
  origem: "regras" | "ia";
  /** quando acao === "registrado" */
  venda: VendaRegistradaAssistente | null;
  opcoes: OpcaoAssistente[];
  /** resposta da IA a um pedido de relatório: uma tabela por consulta */
  relatorios: RelatorioAssistente[];
}

// ---------- Cobrança (parcelado na loja, Asaas, régua)

export type StatusCobranca = "aguardando" | "pendente_dados" | "erro" | "criada" | "cancelada";
export type SituacaoParcela = "aberta" | "vencida" | "paga" | "estornada" | "cancelada";
export type AcaoEtapa = "mensagem" | "ligacao" | "alerta_interno";

/** Venda de antes do sistema na lista de Vendas (GET /vendas/anteriores). Fora dos totais. */
export interface VendaAnterior {
  /** "bndv-<id>" ou "asaas-<id da venda>" */
  chave: string;
  origem: "bndv" | "asaas";
  data_venda: string;
  /** carnê do Asaas sem a compra do BNDV: data aproximada (do carnê) */
  data_aproximada: boolean;
  veiculo: string;
  placa: string | null;
  comprador: string;
  cliente_id: number | null;
  /** o carnê do Asaas (venda importada): só para quem vê as importadas */
  venda_id: number | null;
  carne: CobrancaResumo | null;
  carne_valor: string | null;
}

export interface CobrancaResumo {
  status: StatusCobranca;
  ilustrativa: boolean;
  parcelas: number;
  pagas: number;
  em_atraso: number;
  ultimo_erro: string | null;
  regua_pausada: boolean;
}

export interface Parcela {
  id: number;
  numero: number;
  vencimento: string;
  valor: string;
  situacao: SituacaoParcela;
  /** 0 se em dia ou paga */
  dias_atraso: number;
  asaas_id: string | null;
  asaas_status: string | null;
  asaas_status_texto: string | null;
  valor_pago: string | null;
  pago_em: string | null;
  link_fatura: string | null;
  link_boleto: string | null;
  tem_pix: boolean;
  promessa_ate: string | null;
  promessa_obs: string | null;
  contestada: boolean;
  contestacao_motivo: string | null;
  ligacao_pendente: boolean;
  /** "2/10" ou "1/4 do acordo" */
  rotulo: string;
  /** juros e multa como o Asaas calculou (null se o Asaas não informou) */
  valor_encargos: string | null;
  valor_atualizado: string | null;
  /** parcela criada por este acordo */
  acordo_id: number | null;
  /** parcela original que entrou neste acordo */
  renegociada_acordo_id: number | null;
}

export interface Disparo {
  id: number;
  dia: string;
  parcela_numero: number;
  parcela_rotulo: string;
  etapa: string;
  etapa_dias: number;
  acao: AcaoEtapa;
  canal: string;
  /** registrado | enviado | falhou | sem_telefone | ligacao_pendente | alerta */
  status: string;
  texto: string;
  detalhe: string | null;
  criado_em: string;
}

export interface EventoCobranca {
  id: number;
  criado_em: string;
  tipo: string;
  /** sistema | asaas | conciliacao | regua | equipe */
  origem: string;
  resumo: string;
  usuario_nome: string | null;
  parcela_id: number | null;
}

export interface ClienteCobranca {
  id: number;
  nome: string;
  telefone: string | null;
  cpf_cnpj: string | null;
  cobranca_optout: boolean;
}

export interface CobrancaDetalhe {
  venda_id: number;
  veiculo: { id: number; descricao: string; tipo: TipoVeiculo; placa: string | null };
  cliente: ClienteCobranca;
  status: StatusCobranca;
  ilustrativa: boolean;
  ultimo_erro: string | null;
  tentativas: number;
  asaas_parcelamento_id: string | null;
  regua_pausada: boolean;
  regua_pausada_motivo: string | null;
  total: string;
  pago: string;
  em_aberto: string;
  em_atraso: string;
  parcelas: Parcela[];
  disparos: Disparo[];
  eventos: EventoCobranca[];
  encargos: EncargosCarne | null;
  acordos: Acordo[];
  /** há parcela em atraso que pode entrar num acordo e nenhum acordo em andamento */
  pode_negociar: boolean;
}

export interface Devedor {
  venda_id: number;
  veiculo_id: number;
  veiculo: string;
  cliente: ClienteCobranca;
  parcelas_atrasadas: number;
  valor_atrasado: string;
  dias_atraso: number;
  primeira_vencida: string;
  promessa_ate: string | null;
  regua_pausada: boolean;
  contestada: boolean;
  ligacao_pendente: boolean;
  ultima_mensagem: { dia: string; etapa: string; status: string } | null;
  ilustrativa: boolean;
  /** acordo em negociação, ativo ou quebrado */
  acordo_id: number | null;
  acordo_status: StatusAcordo | null;
  /** venda importada do Asaas (carnê de antes do sistema) */
  importada: boolean;
}

export interface Inadimplencia {
  hoje: string;
  devedores: Devedor[];
  total_atrasado: string;
  ilustrativo: boolean;
}

/** Carnê da loja com todas as parcelas pagas (aba Quitados). */
export interface CarneQuitado {
  venda_id: number;
  veiculo_id: number;
  veiculo: string;
  cliente: ClienteCobranca;
  data_venda: string;
  parcelas_pagas: number;
  valor_pago: string;
  /** pagamento da última parcela */
  quitado_em: string;
  ilustrativa: boolean;
  importada: boolean;
}

export interface Quitados {
  /** null: todos os anos */
  ano: number | null;
  /** anos com alguma quitação, do mais novo ao mais antigo */
  anos: number[];
  quantidade: number;
  total_pago: string;
  itens: CarneQuitado[];
  ilustrativo: boolean;
}

export interface ResumoCobranca {
  hoje: string;
  vencem_hoje: {
    parcela_id: number;
    venda_id: number;
    veiculo_id: number;
    cliente: string;
    numero: number;
    total_parcelas: number;
    valor: string;
    ilustrativa: boolean;
  }[];
  valor_vence_hoje: string;
  em_atraso_valor: string;
  em_atraso_clientes: number;
  alertas: {
    tipo: "alerta_interno" | "ligacao" | "carne" | "acordo";
    venda_id: number;
    veiculo_id: number;
    cliente: string;
    texto: string;
  }[];
  ilustrativo: boolean;
}

export interface LinhaFinanceiro {
  venda_id: number;
  veiculo_id: number;
  veiculo: string;
  cliente: string;
  parcelas: number;
  valor: string;
  /** recebido: todas as parcelas confirmadas pelo Asaas */
  conciliado: boolean;
  ilustrativa: boolean;
}

export interface Financeiro {
  hoje: string;
  /** último dia do mês que vem */
  ate: string;
  a_receber_total: string;
  a_receber_mes_atual: string;
  a_receber_mes_que_vem: string;
  em_atraso_total: string;
  a_receber: LinhaFinanceiro[];
  mes: string;
  recebido_total: string;
  recebido: LinhaFinanceiro[];
  ilustrativo: boolean;
}

export interface EtapaRegua {
  id: number;
  dias: number;
  nome: string;
  acao: AcaoEtapa;
  texto: string;
  ativa: boolean;
  disparos: number;
}

export interface HorarioCobranca {
  /** 0 = segunda … 6 = domingo */
  dias_semana: number[];
  hora_inicio: number;
  hora_fim: number;
  feriados: string[];
}

export interface Regua {
  etapas: EtapaRegua[];
  horario: HorarioCobranca;
  variaveis: Record<string, string>;
  canal: string;
  asaas_configurado: boolean;
  simulacao_permitida: boolean;
}

export interface DisparoSimulado {
  dia: string;
  venda_id: number;
  parcela: string;
  cliente: string;
  etapa: string;
  etapa_dias: number;
  acao: AcaoEtapa;
  /** simulado | ligacao_pendente | alerta | sem_telefone | pausada */
  status: string;
  texto: string;
  detalhe: string | null;
}

export interface Pix {
  copia_e_cola: string;
  ilustrativo: boolean;
}

export interface Conciliacao {
  carnes: number;
  corrigidas: number;
  erros: string[];
}

export interface Reenvio {
  status: string;
  detalhe: string | null;
  texto: string;
}

// ---------- Linha do veículo ----------

export type TipoDebito = "ipva" | "licenciamento" | "multa" | "outro";
export type SituacaoDebito = "aberto" | "pago";
export type SituacaoGravame = "sem_gravame" | "registrado" | "baixa_pendente" | "baixado";
export type Gravidade = "vermelho" | "laranja" | "amarelo" | "cinza";
export type TipoPendencia =
  | "debito"
  | "debito_a_venda"
  | "sem_laudo"
  | "transferencia"
  | "gravame"
  | "renave_entrada"
  | "renave_saida";

export interface Pendencia {
  tipo: TipoPendencia;
  gravidade: Gravidade;
  titulo: string;
  detalhe: string | null;
  veiculo_id: number;
  veiculo: string;
  venda_id: number | null;
  prazo: string | null;
}

export interface AvisoLinha {
  id: number;
  tipo: "debito" | "transferencia" | "gravame";
  para: "equipe" | "comprador";
  veiculo_id: number | null;
  venda_id: number | null;
  /** o dia do agendador (pode ser simulado) */
  dia: string;
  canal: string;
  /** alerta | registrado | enviado | falhou | sem_telefone */
  status: string;
  texto: string;
  detalhe: string | null;
  criado_em: string;
}

export interface Pendencias {
  hoje: string;
  pendencias: Pendencia[];
  avisos: AvisoLinha[];
}

export interface CartaoQuadro {
  id: number;
  tipo: TipoVeiculo;
  descricao: string;
  marca: string;
  modelo: string;
  ano_modelo: number | null;
  placa: string | null;
  cor: string | null;
  foto_capa: string | null;
  /** desenho do veículo: aparece na miniatura enquanto não há foto */
  ilustracao_url: string | null;
  ilustracao_escolha: IlustracaoEscolha;
  preco_venda: string | null;
  situacao: Situacao;
  situacao_desde: string;
  dias_na_etapa: number;
  parado: boolean;
  /** por que não pode ir "à venda" agora; null = pode */
  bloqueio_a_venda: string | null;
  vendido: boolean;
  pendencias: Pendencia[];
}

export interface Quadro {
  hoje: string;
  dias_parado_alerta: number;
  colunas: { situacao: Situacao; total: number; cartoes: CartaoQuadro[] }[];
}

export interface EtapaDoVeiculo {
  situacao: Situacao;
  entrou_em: string;
  usuario_nome: string | null;
  dias: number;
}

export interface Debito {
  id: number;
  tipo: TipoDebito;
  descricao: string;
  /** só com custos.ver */
  valor: string | null;
  prazo: string;
  situacao: SituacaoDebito;
  pago_em: string | null;
  custo_id: number | null;
  custo_automatico: boolean;
  /** negativo: venceu */
  dias_para_o_prazo: number;
}

export interface Renave {
  entrada_em: string | null;
  entrada_protocolo: string | null;
  saida_em: string | null;
  saida_protocolo: string | null;
  tem_venda: boolean;
}

export interface PosVenda {
  venda_id: number;
  data_venda: string;
  forma: FormaPagamento;
  comprador: PessoaRef;
  comprador_telefone: string | null;
  prazo_transferencia: string;
  dias_para_o_prazo: number;
  transferido_em: string | null;
  transferencia_obs: string | null;
  tem_gravame: boolean;
  tem_carne: boolean;
  carne_quitado: boolean;
  gravame_situacao: SituacaoGravame;
  gravame_plataforma: string | null;
  gravame_credor: string | null;
  gravame_contrato: string | null;
  gravame_registrado_em: string | null;
  gravame_baixado_em: string | null;
  gravame_obs: string | null;
  gravame_baixa_avisada_em: string | null;
  /** B3 (gravame pela API): só na venda parcelada na loja */
  gravame_b3_se_aplica: boolean;
  gravame_b3_apontamento: number | null;
  gravame_b3_situacao: string | null;
  gravame_b3_detalhe: string | null;
  gravame_b3_consultado_em: string | null;
}

export interface GravameB3Escolhas {
  numero_contrato: string | null;
  /** código TOM da cidade do comprador */
  municipio_tom: number | null;
  uf_placa: string | null;
  veiculo_novo: boolean;
  remarcado: boolean;
}

export interface GravameB3Previa {
  grupos: { titulo: string; itens: { rotulo: string; valor: string }[] }[];
  faltando: string[];
  avisos: string[];
  pronta: boolean;
}

export interface GravameB3Operacao {
  id: number;
  tipo: "inclusao" | "baixa" | "cancelamento" | "consulta";
  sucesso: boolean;
  codigo: number | null;
  mensagem: string | null;
  apontamento: number | null;
  homologacao: boolean;
  por: string | null;
  criado_em: string;
}

export interface GravameB3 {
  venda_id: number;
  venda_cancelada: boolean;
  configurado: boolean;
  homologacao: boolean;
  /** nomes das variáveis do servidor (nunca valores) */
  falta_configurar: string[];
  apontamento: number | null;
  situacao: SituacaoGravame;
  situacao_b3: string | null;
  detalhe_b3: string | null;
  consultado_em: string | null;
  registrado_em: string | null;
  carne_quitado: boolean;
  pode_registrar: boolean;
  pode_baixar: boolean;
  pode_cancelar: boolean;
  sugestoes: GravameB3Escolhas;
  /** só enquanto não há gravame (nem anotado à mão) */
  previa: GravameB3Previa | null;
  operacoes: GravameB3Operacao[];
  mensagem: string | null;
}

/** Venda cancelada deste veículo com gravame ainda ativo na B3 */
export interface GravameB3Pendente {
  venda_id: number;
  apontamento: number;
  comprador: string;
  data_venda: string;
}

export interface LinhaVeiculo {
  veiculo_id: number;
  hoje: string;
  situacao: Situacao;
  etapas: EtapaDoVeiculo[];
  debitos: Debito[];
  bloqueio_a_venda: string | null;
  renave: Renave;
  /** só com linha.pos_venda e venda ativa */
  pos_venda: PosVenda | null;
  /** só com linha.pos_venda */
  gravame_b3_cancelada: GravameB3Pendente | null;
  pendencias: Pendencia[];
  avisos: AvisoLinha[];
  /** débito lançado com o veículo já à venda */
  aviso: string | null;
}

export interface Notificacao {
  venda_id: number;
  veiculo_id: number;
  modelo: string;
  /** ainda é o modelo provisório (o do advogado não chegou) */
  provisorio: boolean;
  /** o modelo usado (null = provisório do sistema) */
  modelo_id: number | null;
  modelo_nome: string;
  /** para o seletor "Modelo": padrão primeiro; o provisório sempre por último. Vazio para
   * quem não escolhe modelo (só dono e gerente escolhem) */
  opcoes: OpcaoModelo[];
  /** a última via emitida (impressa ou baixada) */
  emitido: EmissaoDocumento | null;
  /** o texto é o da última via emitida (não o do modelo hoje) */
  usa_emitido: boolean;
  /** o modelo em uso hoje (ou o provisório) */
  em_uso_nome: string;
  /** o texto mostrado não é o do modelo em uso hoje */
  difere_do_em_uso: boolean;
  /** da venda; os da loja vêm de LOJA_* */
  valores: Record<string, string | null>;
  variaveis: Record<string, string>;
  prazo: string;
  vencido: boolean;
  transferido_em: string | null;
}

export interface EtapaTransferencia {
  id: number;
  dias: number;
  nome: string;
  acao: AcaoEtapa;
  texto: string;
  ativa: boolean;
  avisos: number;
}

export interface ConfigLinha {
  etapas: EtapaTransferencia[];
  variaveis_transferencia: Record<string, string>;
  canal: string;
}

// ---------- Cobrança: juros, multa, desconto e renegociação (acordos)

export type TipoDesconto = "percentual" | "fixo";

export interface EncargosConfig {
  multa_percentual: string | null;
  juros_mes_percentual: string | null;
  desconto_tipo: TipoDesconto | null;
  desconto_valor: string | null;
  desconto_dias: number | null;
}

/** Fotografia guardada no carnê (o que foi ao Asaas). */
export interface EncargosCarne extends EncargosConfig {
  /** "multa de 2% e juros de 1% ao mês" */
  descricao: string | null;
}

export type DivisaoAcordo = "mensal" | "fim_do_carne";

export interface PoliticaAcordo {
  max_parcelas: number;
  divisao: DivisaoAcordo;
  /** % dos juros e multa */
  desconto_max_encargos: string;
  /** % do total do acordo */
  entrada_minima: string;
  intervalo_meses: number;
  dias_quebra: number;
}

export interface PropostaAcordo {
  parcela_ids?: number[] | null;
  entrada: string;
  /** sem contar a entrada; 0 = à vista */
  parcelas: number;
  /** só sobre juros e multa */
  desconto: string;
  vencimento_entrada?: string | null;
  primeiro_vencimento?: string | null;
}

export interface ParcelaNoAcordo {
  id: number;
  rotulo: string;
  vencimento: string;
  valor: string;
  dias_atraso: number;
  encargos: string;
  /** asaas | estimado | sem */
  encargos_origem: string;
}

export interface PagamentoAcordo {
  numero: number;
  vencimento: string;
  valor: string;
  entrada: boolean;
}

export interface SimulacaoAcordo {
  parcelas: ParcelaNoAcordo[];
  principal: string;
  encargos: string;
  encargos_origem: string;
  desconto: string;
  total: string;
  entrada: string;
  vencimento_entrada: string | null;
  numero_parcelas: number;
  primeiro_vencimento: string | null;
  pagamentos: PagamentoAcordo[];
  dentro_alcada: boolean;
  /** por que está fora da alçada */
  motivos: string[];
  limites: {
    desconto_maximo: string;
    entrada_minima: string;
    max_parcelas: number;
    primeiro_vencimento_padrao: string;
  };
  politica: PoliticaAcordo;
}

export type StatusAcordo =
  | "aguardando_aprovacao"
  | "aguardando_aceite"
  | "efetivando"
  | "erro"
  | "ativo"
  | "quitado"
  | "quebrado"
  | "recusado"
  | "contraproposta"
  | "cancelado";

export type CanalAceite = "whatsapp" | "telefone" | "presencial" | "outro";

export interface Acordo {
  id: number;
  venda_id: number;
  veiculo_id: number;
  veiculo: string;
  cliente: string;
  status: StatusAcordo;
  ilustrativo: boolean;
  principal: string;
  encargos: string;
  encargos_origem: string;
  desconto: string;
  total: string;
  entrada: string;
  vencimento_entrada: string | null;
  numero_parcelas: number;
  primeiro_vencimento: string | null;
  pagamentos: PagamentoAcordo[];
  parcelas_originais: ParcelaNoAcordo[];
  dentro_alcada: boolean;
  motivos_fora: string[];
  observacao: string | null;
  origem_id: number | null;
  criado_por: string | null;
  criado_em: string;
  decidido_por: string | null;
  decidido_em: string | null;
  decisao_obs: string | null;
  aceite_em: string | null;
  aceite_canal: CanalAceite | null;
  aceite_texto: string | null;
  tentativas: number;
  ultimo_erro: string | null;
  efetivado_em: string | null;
  encerrado_em: string | null;
  motivo_encerramento: string | null;
  /** pagamentos do acordo já pagos */
  pagos: number;
  em_aberto: string;
}

// ---------- Venda nova: partes do pagamento, configuração da venda e documentos

export type TipoPagamento = "entrada" | "troca" | "financiamento" | "parcelado_loja";
export type MeioPagamento = "pix" | "dinheiro" | "debito" | "credito" | "transferencia";

export interface TrocaVeiculo {
  tipo: TipoVeiculo;
  marca: string;
  modelo: string;
  ano_fabricacao: number | null;
  ano_modelo: number | null;
  cor: string | null;
  km: number | null;
  placa: string | null;
  chassi: string | null;
  renavam: string | null;
  /** avaliação pela tabela FIPE, quando consultada na venda */
  fipe_valor?: string | null;
  fipe_referencia?: string | null;
  /** "Honda Biz 125 2019/2019, prata, placa ABC-1D23, 25.000 km" */
  descricao: string;
}

export interface PagamentoVenda {
  id: number;
  tipo: TipoPagamento;
  /** quanto esta parte cobre do valor da venda (no parcelado: o principal) */
  valor: string;
  meio: MeioPagamento | null;
  recebido_em: string | null;
  troca: TrocaVeiculo | null;
  /** veículo que entrou no estoque (null se já saiu) */
  veiculo_troca_id: number | null;
  banco: string | null;
  contrato: string | null;
  numero_parcelas: number | null;
  valor_parcela: string | null;
  primeiro_vencimento: string | null;
  taxa_mes: string | null;
  /** nº de parcelas × valor da parcela */
  total_parcelado: string | null;
  observacao: string | null;
  descricao: string;
}

export interface ConfigVenda {
  /** % ao mês do crediário (Tabela Price); "0.00" = sem juros */
  crediario_taxa_mes: string;
  garantia_dias: number | null;
  garantia_km: number | null;
  garantia_cobertura: string | null;
  /** "90 dias ou 3.000 km, o que vier primeiro" */
  garantia_texto: string | null;
}

export type TipoDocumentoVenda = "contrato" | "recibo" | "garantia" | "responsabilidade" | "devolucao";

/** A última via emitida de um documento da venda (impressa ou baixada em Word). A 2ª via abre
 * com o mesmo texto de modelo; POST …/emissao registra. */
export interface EmissaoDocumento {
  /** null = provisório do sistema */
  modelo_id: number | null;
  modelo_nome: string;
  emitido_em: string;
  emitido_por: string | null;
}

/** Um modelo que dá para escolher na emissão (GET /vendas/{id}/documentos/{tipo} e notificação). */
export interface OpcaoModelo {
  /** null = provisório do sistema */
  id: number | null;
  nome: string;
  /** é o que sai sem escolher (o provisório, quando não há padrão) */
  padrao: boolean;
  /** texto com a faixa "MODELO PROVISÓRIO" */
  provisorio: boolean;
  /** só aparece quando é o da última via emitida */
  arquivado: boolean;
}

/** GET /vendas/{id}/documentos/{tipo}?parte=&modelo_id=&provisorio=true
 * ("devolucao" só na venda cancelada: 409 na ativa). */
export interface DocumentoVenda {
  tipo: TipoDocumentoVenda;
  titulo: string;
  venda_id: number;
  veiculo_id: number;
  /** recibo de uma entrada */
  parte_id: number | null;
  cancelada: boolean;
  modelo: string;
  /** sai com a faixa "MODELO PROVISÓRIO" */
  provisorio: boolean;
  /** o modelo usado (null = provisório do sistema) */
  modelo_id: number | null;
  modelo_nome: string;
  /** padrão primeiro; o provisório sempre por último. Vazio para quem não escolhe modelo */
  opcoes: OpcaoModelo[];
  emitido: EmissaoDocumento | null;
  usa_emitido: boolean;
  em_uso_nome: string;
  difere_do_em_uso: boolean;
  /** os documentos que esta venda tem (sem recibo se nada foi pago no ato, sem garantia se a
   * loja não dá garantia, devolução só na cancelada) */
  tipos: TipoDocumentoVenda[];
  /** da venda; os da loja a página preenche (LOJA_*) */
  valores: Record<string, string | null>;
  variaveis: Record<string, string>;
}

// ---------- Biblioteca de modelos de documentos (Configurações → Modelos de documentos)

export type TipoModeloDocumento = TipoDocumentoVenda | "notificacao";
export type OrigemModelo = "escrito" | "word" | "texto";

export interface LacunaModelo {
  /** 1, 2, 3… (linha do texto) */
  linha: number;
  /** "[NOME DO COMPRADOR]", "<<CPF>>", "XXXXX", "______", "Fulano de Tal" */
  trecho: string;
  /** campo sugerido para trocar (null: não dá para adivinhar) */
  campo: string | null;
  /** onde o trecho começa na linha (0, 1, 2…) */
  coluna: number;
  /** palavras antes do trecho na linha ("…residente em "), para conferir */
  antes: string;
  /** palavras depois (", telefone…") */
  depois: string;
}

export interface AnaliseModelo {
  /** {campo} que o sistema não conhece (a gravação recusa) */
  desconhecidas: string[];
  /** campos importantes do tipo que o texto não usa (só aviso) */
  ausentes: string[];
  /** trechos com cara de lacuna (sugestão; podem ficar e saem como linha para preencher) */
  lacunas: LacunaModelo[];
  /** linhas com ** sem par */
  negrito_sem_fechar: number[];
  /** campos conhecidos usados no texto */
  usadas: string[];
}

export interface ModeloDoc {
  id: number;
  tipo: TipoModeloDocumento;
  nome: string;
  texto: string;
  padrao: boolean;
  arquivado: boolean;
  /** o texto tem a faixa "MODELO PROVISÓRIO" (cópia do provisório) */
  provisorio: boolean;
  origem: OrigemModelo;
  arquivo_nome: string | null;
  baseado_em_id: number | null;
  /** cópia de qual modelo ("Duplicar") */
  baseado_em_nome: string | null;
  foi_padrao_em: string | null;
  /** última mudança do nome ou do texto (pôr em uso não conta) */
  texto_alterado_em: string | null;
  /** nunca foi padrão nem saiu em documento: pode excluir de vez (os outros só arquivam) */
  pode_excluir: boolean;
  criado_por: PessoaRef | null;
  criado_em: string;
  atualizado_em: string;
  analise: AnaliseModelo;
}

export interface TipoModelos {
  tipo: TipoModeloDocumento;
  titulo: string;
  descricao: string;
  variaveis: Record<string, string>;
  importantes: string[];
  /** o provisório do sistema (não editável; base para começar) */
  provisorio_texto: string;
  /** null = vale o provisório */
  padrao_id: number | null;
  /** padrão, ativos (recentes primeiro), arquivados */
  modelos: ModeloDoc[];
}

export interface BibliotecaModelos {
  tipos: TipoModelos[];
}

/** POST /configuracoes/modelos */
export interface ModeloCriar {
  tipo: TipoModeloDocumento;
  nome: string;
  texto: string;
  origem?: OrigemModelo;
  arquivo_nome?: string | null;
  /** já tornar padrão ao salvar */
  padrao?: boolean;
}

/** PUT /configuracoes/modelos/{id} */
export interface ModeloEditar {
  nome?: string;
  texto?: string;
}

/** POST /configuracoes/modelos/importar (multipart: tipo, arquivo). Não salva. */
export interface ImportacaoModelo {
  tipo: TipoModeloDocumento;
  texto: string;
  origem: OrigemModelo;
  arquivo_nome: string;
  nome_sugerido: string;
  avisos: string[];
  analise: AnaliseModelo;
}

/** POST /configuracoes/modelos/previa { tipo, texto, venda_id? } */
export interface PreviaModelo {
  tipo: TipoModeloDocumento;
  titulo: string;
  modelo: string;
  provisorio: boolean;
  /** valores de exemplo (sem venda escolhida): a tela marca como ilustrativo */
  ilustrativo: boolean;
  venda_id: number | null;
  valores: Record<string, string | null>;
  variaveis: Record<string, string>;
  analise: AnaliseModelo;
}

/** GET /configuracoes/modelos/vendas-para-previa?tipo= */
export interface VendaParaPrevia {
  id: number;
  data_venda: string;
  comprador: string;
  veiculo: string;
  cancelada: boolean;
}

// ---------- Despesas da loja, resultado do mês, relatório do contador e metas por vendedor

export type FormaDespesa =
  | "pix"
  | "dinheiro"
  | "boleto"
  | "transferencia"
  | "cartao_debito"
  | "cartao_credito"
  | "debito_automatico"
  | "outra";

export interface CategoriaDespesa {
  id: number;
  nome: string;
  ativa: boolean;
  ordem: number;
  /** despesas e recorrentes que usam (com uso não pode apagar) */
  despesas: number;
}

export interface Despesa {
  id: number;
  categoria: PessoaRef;
  descricao: string;
  valor: string;
  /** AAAA-MM */
  competencia: string;
  vencimento: string | null;
  data_pagamento: string | null;
  paga: boolean;
  vencida: boolean;
  forma: FormaDespesa | null;
  observacao: string | null;
  comprovante: boolean;
  comprovante_nome: string | null;
  recorrente_id: number | null;
  registrado_por: string | null;
  criado_em: string;
}

export interface TotalCategoria {
  categoria: PessoaRef;
  quantidade: number;
  total: string;
}

export interface TotalMesDespesas {
  mes: string;
  total: string;
  /** categoria_id → total */
  por_categoria: Record<string, string>;
}

export interface Despesas {
  mes: string;
  hoje: string;
  itens: Despesa[];
  total: string;
  pago: string;
  a_pagar: string;
  vencido: string;
  por_categoria: TotalCategoria[];
  por_mes: TotalMesDespesas[];
}

export interface DespesaRecorrente {
  id: number;
  categoria: PessoaRef;
  descricao: string;
  valor: string;
  dia: number;
  forma: FormaDespesa | null;
  observacao: string | null;
  inicio: string;
  fim: string | null;
  ativa: boolean;
  gerada_ate: string | null;
  /** próxima competência a gerar (null = pausada ou encerrada) */
  proxima: string | null;
}

export interface LinhaResultado {
  nome: string;
  valor: string;
}

export interface ResultadoMes {
  mes: string;
  vendas: number;
  faturamento: string;
  lucro_bruto: string;
  imposto: string;
  comissoes: string;
  despesas: string;
  resultado: string;
}

export interface Resultado {
  hoje: string;
  atual: ResultadoMes;
  anterior: ResultadoMes;
  serie: ResultadoMes[];
  despesas_por_categoria: LinhaResultado[];
  despesas_a_pagar: string;
  comissoes_por_vendedor: LinhaResultado[];
}

export interface AbaRelatorio {
  slug: string;
  nome: string;
  linhas: number;
}

export interface RelatorioContador {
  mes: string;
  arquivo: string;
  abas: AbaRelatorio[];
}

export interface NumerosMeta {
  quantidade: number;
  faturamento: string;
}

export type CampoMeta =
  | "quantidade"
  | "faturamento"
  | "quantidade_moto"
  | "quantidade_carro"
  | "faturamento_moto"
  | "faturamento_carro";

export interface Meta {
  vendedor: PessoaRef;
  mes: string;
  quantidade: number | null;
  faturamento: string | null;
  quantidade_moto: number | null;
  quantidade_carro: number | null;
  faturamento_moto: string | null;
  faturamento_carro: string | null;
  realizado: NumerosMeta;
  realizado_moto: NumerosMeta;
  realizado_carro: NumerosMeta;
  /** % de cada meta definida */
  percentuais: Partial<Record<CampoMeta, string>>;
  /** o menor entre as metas definidas */
  percentual: string | null;
  batida: boolean;
}

export interface MetasDoMes {
  mes: string;
  hoje: string;
  dias_no_mes: number;
  dias_passados: number;
  metas: Meta[];
  sem_meta: PessoaRef[];
  outros_sem_meta: PessoaRef[];
  /** há meta do mês anterior que dá para copiar (de vendedor ainda sem meta neste mês) */
  pode_copiar: boolean;
}

export interface MinhaMeta {
  mes: string;
  hoje: string;
  dias_no_mes: number;
  dias_passados: number;
  meta: Meta | null;
}

export interface HistoricoMetas {
  vendedor: PessoaRef;
  meses: Meta[];
}

// ---------- Interessados (CRM), "me avise quando chegar", documentos e FIPE

export type OrigemInteressado = "loja" | "whatsapp" | "instagram" | "site" | "indicacao" | "outro";
export type SituacaoInteressado = "novo" | "em_contato" | "negociando" | "comprou" | "desistiu";
export type StatusAvisoInteressado = "pendente" | "enviado" | "descartado";

export interface VeiculoInteresse {
  id: number;
  descricao: string;
  tipo: TipoVeiculo;
  situacao: Situacao;
  preco_venda: string | null;
  foto_capa: string | null;
}

export interface AvisoInteressado {
  id: number;
  interessado_id: number;
  interessado_nome: string;
  telefone: string;
  responsavel: PessoaRef | null;
  veiculo: VeiculoInteresse;
  mensagem: string;
  /** wa.me com a mensagem pronta */
  link_whatsapp: string;
  status: StatusAvisoInteressado;
  criado_em: string;
  resolvido_em: string | null;
}

export interface AnotacaoInteressado {
  id: number;
  texto: string;
  /** null = registrado pelo sistema */
  autor_nome: string | null;
  criado_em: string;
}

export interface InteressadoResumo {
  id: number;
  nome: string;
  telefone: string;
  tipo: TipoVeiculo | null;
  marcas: string[];
  modelos: string[];
  ano_min: number | null;
  ano_max: number | null;
  preco_min: string | null;
  preco_max: string | null;
  observacao: string | null;
  /** "moto Honda Biz, até R$ 13.000" (vazio sem critério) */
  resumo: string;
  origem: OrigemInteressado;
  situacao: SituacaoInteressado;
  responsavel: PessoaRef | null;
  proximo_contato: string | null;
  /** retorno vencido há N dias (0 = hoje) */
  dias_atraso: number | null;
  ultimo_contato_em: string | null;
  criado_em: string;
  avisos_pendentes: number;
  link_whatsapp: string;
}

export interface InteressadoDetalhe extends InteressadoResumo {
  cliente: PessoaRef | null;
  consentimento_em: string | null;
  consentimento_texto: string | null;
  anotacoes: AnotacaoInteressado[];
  veiculos: VeiculoInteresse[];
  avisos: AvisoInteressado[];
  /** à venda agora e combinando (calculado na hora) */
  combinam_agora: VeiculoInteresse[];
  /** só o tipo (ou nada): não combina com nenhum veículo */
  sem_criterio: boolean;
}

export interface InteressadosLista {
  interessados: InteressadoResumo[];
  total: number;
}

export interface Retornos {
  hoje: string;
  retornos: InteressadoResumo[];
  avisos: AvisoInteressado[];
}

export interface InteressadoDoVeiculo {
  id: number;
  nome: string;
  situacao: SituacaoInteressado;
  responsavel: PessoaRef | null;
  resumo: string;
  motivo: "marcou" | "combina";
  aviso_id: number | null;
  aviso_status: StatusAvisoInteressado | null;
}

export type TipoDocumento =
  | "crlv"
  | "nota_compra"
  | "vistoria"
  | "cnh_rg"
  | "comprovante_residencia"
  | "contrato"
  | "outro";

export interface Documento {
  id: number;
  tipo: TipoDocumento;
  descricao: string | null;
  nome_original: string;
  formato: "pdf" | "jpg" | "png";
  /** bytes */
  tamanho: number;
  criado_em: string;
  enviado_por: string | null;
  /** /documentos/{id}/arquivo (com login e permissão; pela web: /api/documentos/...) */
  url: string;
}

export interface CompraDoCliente {
  venda_id: number;
  data_venda: string;
  valor: string;
  status: "ativa" | "cancelada";
  veiculo: { id: number; descricao: string; tipo: TipoVeiculo; placa: string | null };
}

export interface ClienteFicha {
  cliente: Cliente;
  compras: CompraDoCliente[];
  interessados: { id: number; nome: string; situacao: SituacaoInteressado; resumo: string }[];
  /** histórico do BNDV: veículos comprados antes do sistema, sem valores */
  compras_anteriores: CompraAnterior[];
}

/** Veículo comprado antes do sistema (BNDV). Não é venda do sistema: sem valores. */
export interface CompraAnterior {
  id: number;
  origem: string;
  /** null = "Sem placa" no BNDV */
  placa: string | null;
  veiculo: string;
  data_entrada: string | null;
  data_venda: string;
  /** o carnê do Asaas desta compra (venda importada); só para quem vê essa venda */
  venda_id: number | null;
}

// ---------- BNDV (sistema anterior): importação e conferência do estoque

/** O que a importação faz (prévia) ou fez (gravado). Só contagens. */
export interface BndvResumo {
  abas: string[];
  clientes_novos: number;
  clientes_completados: number;
  clientes_iguais: number;
  clientes_sem_documento: number;
  compras_novas: number;
  compras_ja_importadas: number;
  compras_sem_cliente: number;
  estoque_para_conferir: number;
  estoque_ja_no_sistema: number;
  estoque_ja_importado: number;
  /** compras ligadas a carnês do Asaas (só para quem vê as vendas importadas) */
  compras_ligadas_asaas: number;
  avisos: string[];
  gravado: boolean;
}

export type DecisaoEstoqueBndv = "pendente" | "ligado" | "cadastrado" | "ignorado";

export interface BndvPendentes {
  /** veículos do BNDV esperando conferência */
  pendentes: number;
}

export interface CandidatoBndv {
  id: number;
  descricao: string;
  situacao: Situacao;
}

export interface ItemEstoqueBndv {
  id: number;
  placa: string;
  veiculo: string;
  em_compra: boolean;
  data_entrada: string | null;
  decisao: DecisaoEstoqueBndv;
  veiculo_id: number | null;
  veiculo_descricao: string | null;
  /** veículo do sistema que mais parece este (só sugestão) */
  sugestao_id: number | null;
  tipo: TipoVeiculo;
  marca: string;
  modelo: string;
}

export interface EstoqueBndvOut {
  itens: ItemEstoqueBndv[];
  candidatos: CandidatoBndv[];
}

export interface ItemFipe {
  codigo: string;
  nome: string;
}

export interface ListaFipe {
  itens: ItemFipe[];
  /** AAAA-MM em que a lista foi buscada */
  mes: string;
  /** a FIPE não respondeu: lista guardada de outro mês */
  desatualizado: boolean;
}

export interface ValorFipe {
  tipo: TipoVeiculo;
  /** refaz a consulta: "moto:80:11239:2025-1" */
  chave: string;
  codigo_fipe: string;
  valor: string;
  /** "dezembro de 2026" */
  mes_referencia: string;
  marca: string;
  modelo: string;
  ano_modelo: number | null;
  zero_km: boolean;
  combustivel: string;
  descricao: string;
  /** a FIPE não respondeu: valor guardado de outro mês */
  desatualizado: boolean;
}

// ---------- Segurança: duas etapas, sessões e exigência por perfil ----------

/** Resposta de /auth/entrar quando falta o código das duas etapas. */
export interface SegundaEtapa {
  segunda_etapa: true;
  /** minutos para digitar o código */
  minutos: number;
}

export interface AtivacaoDoisFatores {
  /** chave para digitar à mão no aplicativo (em grupos de 4) */
  segredo_legivel: string;
  /** otpauth://… (o mesmo conteúdo do QR code) */
  uri: string;
  qr_svg: string;
}

export interface CodigosRecuperacao {
  /** mostrados só uma vez; o banco guarda só o hash */
  codigos: string[];
}

export interface DoisFatores {
  ativo: boolean;
  ativo_desde: string | null;
  exigido: boolean;
  codigos_restantes: number;
}

export interface SessaoAparelho {
  id: number;
  /** "Chrome no Android" */
  dispositivo: string;
  /** só o começo do IP: "200.150.x.x" */
  ip_parcial: string | null;
  criada_em: string;
  ultimo_acesso: string;
  /** entrou com o código das duas etapas */
  dois_fatores: boolean;
  /** é este aparelho */
  atual: boolean;
}

export interface PerfilSeguranca {
  perfil: Perfil;
  /** pessoas ativas no perfil */
  pessoas: number;
  sem_dois_fatores: number;
}

export interface ConfiguracaoSeguranca {
  dois_fatores_perfis: Perfil[];
  perfis: PerfilSeguranca[];
}

// ---------- Minha área (área pessoal: só a própria pessoa vê; fora dos números da loja)

export type TipoPessoal = "despesa" | "receita";
export type TipoVeiculoPessoal = "moto" | "carro" | "outro";
export type ItemVeiculoPessoal =
  | "ipva"
  | "licenciamento"
  | "seguro"
  | "revisao"
  | "manutencao"
  | "multa"
  | "financiamento"
  | "combustivel"
  | "outro";

export interface CategoriaPessoal {
  id: number;
  tipo: TipoPessoal;
  nome: string;
  ativa: boolean;
  ordem: number;
  /** lançamentos + recorrentes (com uso, só desativa) */
  usos: number;
}

export interface VeiculoPessoalRef {
  id: number;
  descricao: string;
  tipo: TipoVeiculoPessoal;
}

export interface LancamentoPessoal {
  id: number;
  tipo: TipoPessoal;
  categoria: PessoaRef;
  veiculo: VeiculoPessoalRef | null;
  item_veiculo: ItemVeiculoPessoal | null;
  descricao: string;
  valor: string;
  /** AAAA-MM */
  competencia: string;
  vencimento: string | null;
  /** pago / recebido em */
  data_pagamento: string | null;
  quitado: boolean;
  /** pendente e com vencimento antes de hoje */
  atrasado: boolean;
  /** pendente com vencimento: negativo = vencido há N dias */
  dias_para_vencer: number | null;
  observacao: string | null;
  comprovante: boolean;
  comprovante_nome: string | null;
  recorrente_id: number | null;
}

export interface RecorrentePessoal {
  id: number;
  tipo: TipoPessoal;
  categoria: PessoaRef;
  veiculo: VeiculoPessoalRef | null;
  item_veiculo: ItemVeiculoPessoal | null;
  descricao: string;
  valor: string;
  dia: number;
  observacao: string | null;
  inicio: string;
  fim: string | null;
  ativa: boolean;
  /** próximo mês que será lançado (null = pausada ou encerrada) */
  proxima: string | null;
}

export interface TotaisPessoais {
  entradas: string;
  recebido: string;
  a_receber: string;
  saidas: string;
  pago: string;
  a_pagar: string;
  vencido: string;
  saldo_previsto: string;
  saldo_realizado: string;
}

export interface LancamentosPessoais {
  mes: string;
  hoje: string;
  itens: LancamentoPessoal[];
  /** do mês inteiro, sem filtro */
  totais: TotaisPessoais;
}

export type GravidadePessoal = "vencido" | "hoje" | "semana" | "quinzena";

export interface AlertaPessoal {
  lancamento: LancamentoPessoal;
  /** negativo = vencido há N dias */
  dias: number;
  gravidade: GravidadePessoal;
}

export interface AlertasPessoais {
  /** o número do menu */
  quantidade: number;
  /** vencidos e de hoje */
  urgentes: number;
  itens: AlertaPessoal[];
}

export interface TotalCategoriaPessoal {
  categoria: PessoaRef;
  total: string;
  quantidade: number;
}

export interface MesPessoal {
  mes: string;
  entradas: string;
  saidas: string;
}

export interface VeiculoResumoPessoal {
  veiculo: VeiculoPessoalRef;
  gasto_no_ano: string;
  proximo: LancamentoPessoal | null;
}

export interface ResumoPessoal {
  mes: string;
  hoje: string;
  totais: TotaisPessoais;
  anterior: TotaisPessoais;
  saidas_por_categoria: TotalCategoriaPessoal[];
  entradas_por_categoria: TotalCategoriaPessoal[];
  /** últimos 6 meses */
  por_mes: MesPessoal[];
  alertas: AlertasPessoais;
  /** pendentes que vencem nos próximos 30 dias */
  proximos: LancamentoPessoal[];
  veiculos: VeiculoResumoPessoal[];
  /** ainda não lançou nada (primeira visita) */
  vazio: boolean;
}

export interface VeiculoPessoal {
  id: number;
  tipo: TipoVeiculoPessoal;
  descricao: string;
  placa: string | null;
  ano: number | null;
  cor: string | null;
  observacao: string | null;
  ativo: boolean;
  gasto_no_ano: string;
  gasto_total: string;
  pendentes: number;
}

export interface VeiculoPessoalDetalhe extends VeiculoPessoal {
  /** do mais novo para o mais antigo */
  lancamentos: LancamentoPessoal[];
  por_item_no_ano: { item: ItemVeiculoPessoal | null; total: string }[];
  proximos: LancamentoPessoal[];
}

export interface EventoPessoal {
  id: number;
  acao: string;
  entidade: string;
  entidade_id: number | null;
  resumo: string | null;
  alteracoes: Record<string, unknown> | null;
  criado_em: string;
}

// ---------- Avisos do sistema (sino) e resumo da semana ----------

export interface AvisoSistema {
  /** estável entre aberturas: a tela marca o que a pessoa já viu */
  chave: string;
  gravidade: "vermelho" | "amarelo" | "info";
  titulo: string;
  texto: string;
  link: string | null;
  pergunta: string | null;
}

export interface NumeroSemana {
  chave: string;
  rotulo: string;
  valor: string;
  formato: "moeda" | "numero";
  /** mesmo número nos 7 dias anteriores */
  anterior: string | null;
  link: string | null;
  detalhe: string | null;
}

export interface ResumoSemana {
  inicio: string;
  fim: string;
  nome: string;
  numeros: NumeroSemana[];
  destaques: string[];
  avisos: AvisoSistema[];
  perguntas: string[];
  ilustrativo: boolean;
}

// ---------- Histórico do Asaas (espelho da conta, só leitura) ----------

export type GrupoAsaas = "recebida" | "a_vencer" | "vencida" | "estornada" | "excluida" | "outra";

export interface AsaasSincronizacao {
  id: number;
  situacao: "rodando" | "ok" | "erro";
  iniciada_em: string;
  terminada_em: string | null;
  /** vazio = agendador */
  por_nome: string | null;
  clientes: number | null;
  cobrancas: number | null;
  erro: string | null;
}

export interface AsaasTotal {
  quantidade: number;
  valor: string;
}

export interface AsaasHistoricoResumo {
  configurado: boolean;
  sandbox: boolean;
  ultima: AsaasSincronizacao | null;
  ultima_ok: AsaasSincronizacao | null;
  clientes: number;
  cobrancas: number;
  por_grupo: Partial<Record<GrupoAsaas, AsaasTotal>>;
  /** cobranças que não são parcela de carnê criado pelo sistema */
  fora_do_sistema: AsaasTotal;
  primeira_cobranca: string | null;
  ultima_cobranca: string | null;
}

export interface AsaasClienteResumo {
  id: string;
  nome: string;
  cpf_cnpj: string | null;
  telefone: string | null;
  excluido: boolean;
  cobrancas: number;
  recebido: string;
  a_vencer: string;
  vencido: string;
  vencidas: number;
  ultimo_vencimento: string | null;
  cliente_sistema_id: number | null;
}

export interface AsaasClientesPagina {
  total: number;
  itens: AsaasClienteResumo[];
}

export interface AsaasCobranca {
  id: string;
  cliente_id: string | null;
  cliente_nome: string | null;
  parcelamento_id: string | null;
  numero_parcela: number | null;
  total_parcelas: number | null;
  valor: string | null;
  valor_liquido: string | null;
  status: string | null;
  status_texto: string;
  grupo: GrupoAsaas;
  forma: string | null;
  vencimento: string | null;
  pago_em: string | null;
  criada_em: string | null;
  descricao: string | null;
  link_fatura: string | null;
  excluida: boolean;
  /** parcela de carnê criado pelo sistema */
  venda_id: number | null;
}

export interface AsaasCarne {
  /** vazio = cobranças avulsas */
  parcelamento_id: string | null;
  descricao: string | null;
  parcelas: AsaasCobranca[];
  valor_total: string;
  recebido: string;
  em_aberto: string;
  vencido: string;
  venda_id: number | null;
}

export interface AsaasClienteDetalhe {
  id: string;
  nome: string;
  cpf_cnpj: string | null;
  email: string | null;
  telefone: string | null;
  celular: string | null;
  cadastrado_em: string | null;
  excluido: boolean;
  cliente_sistema_id: number | null;
  carnes: AsaasCarne[];
}

export interface AsaasCobrancasPagina {
  total: number;
  soma: string;
  itens: AsaasCobranca[];
}

export interface AsaasMes {
  /** AAAA-MM */
  mes: string;
  /** pago neste mês (data do pagamento) */
  recebido: string;
  /** vence neste mês e não foi pago */
  a_receber: string;
}

// ---------- Trazer para o sistema (vendas importadas do Asaas) ----------

export interface ImportacaoVeiculo {
  tipo: TipoVeiculo;
  marca: string;
  modelo: string;
  ano: number | null;
  placa: string | null;
  /** achou marca/modelo na descrição da cobrança */
  identificado: boolean;
}

export interface ImportacaoItem {
  /** id do parcelamento no Asaas, ou "avulsas:<cliente>" */
  chave: string;
  avulsas: boolean;
  cliente_nome: string;
  cpf_cnpj: string | null;
  /** o cliente já existe no sistema (fica o mesmo) */
  cliente_sistema_id: number | null;
  descricao: string | null;
  veiculo: ImportacaoVeiculo;
  parcelas: number;
  valor_total: string;
  recebido: string;
  em_aberto: string;
  vencido: string;
  primeiro_vencimento: string | null;
  ultimo_vencimento: string | null;
  /** carnê já importado: só entram as parcelas novas */
  acrescenta_venda_id: number | null;
}

export interface ImportacaoPrevia {
  carnes: number;
  parcelas: number;
  em_aberto: string;
  vencido: string;
  veiculos_identificados: number;
  /** vendas importadas que já estão no sistema */
  ja_importadas: number;
  pode_importar: boolean;
  /** quando as vendas importadas foram liberadas para a equipe (nulo = só a TI vê) */
  liberadas_em: string | null;
  liberadas_por: string | null;
  itens: ImportacaoItem[];
}

export interface ImportacaoResultado {
  vendas: number;
  acrescentadas: number;
  parcelas: number;
  /** compras do BNDV ligadas aos carnês (o veículo ganha placa e modelo do BNDV) */
  ligadas_bndv: number;
  erros: string[];
}

/** Painel: vendas de antes do sistema (BNDV) ao lado das do sistema, só quantidades */
export interface MesVendasHistorico {
  /** AAAA-MM */
  mes: string;
  bndv: number;
  sistema: number;
}

export interface PainelHistorico {
  bndv_total: number;
  bndv_primeira: string | null;
  bndv_ultima: string | null;
  bndv_12_meses: number;
  sistema_total: number;
  clientes: number;
  /** os 12 meses até o atual */
  meses: MesVendasHistorico[];
}
