import type {
  AcaoEtapa,
  FormaPagamento,
  Gravidade,
  Perfil,
  RegraComissao,
  Situacao,
  SituacaoGravame,
  CanalAceite,
  SituacaoParcela,
  StatusAcordo,
  StatusCobranca,
  StatusComissao,
  TipoCusto,
  TipoDebito,
  TipoVeiculo,
} from "./tipos";

const BRL = new Intl.NumberFormat("pt-BR", { style: "currency", currency: "BRL" });
const NUMERO = new Intl.NumberFormat("pt-BR");

/** "14900.00" → "R$ 14.900,00" */
export function moeda(valor: string | number | null | undefined): string {
  if (valor === null || valor === undefined || valor === "") return "—";
  return BRL.format(Number(valor));
}

/** Versão curta para eixos e cartões apertados: R$ 44,5 mil */
export function moedaCurta(valor: string | number): string {
  const n = Number(valor);
  if (Math.abs(n) >= 1_000_000) return `R$ ${(n / 1_000_000).toLocaleString("pt-BR", { maximumFractionDigits: 1 })} mi`;
  if (Math.abs(n) >= 1_000) return `R$ ${(n / 1_000).toLocaleString("pt-BR", { maximumFractionDigits: 1 })} mil`;
  return BRL.format(n);
}

export function numero(valor: number | null | undefined): string {
  return valor === null || valor === undefined ? "—" : NUMERO.format(valor);
}

/** "2026-11-10" → "10/11/2026" (sem passar por fuso horário) */
export function data(iso: string | null | undefined): string {
  if (!iso) return "—";
  const [ano, mes, dia] = iso.slice(0, 10).split("-");
  return `${dia}/${mes}/${ano}`;
}

/** Instante ISO → "10/11/2026 14:32" no horário do Piauí */
export function dataHora(iso: string): string {
  return new Date(iso).toLocaleString("pt-BR", {
    timeZone: "America/Fortaleza",
    day: "2-digit",
    month: "2-digit",
    year: "numeric",
    hour: "2-digit",
    minute: "2-digit",
  });
}

const MESES = ["jan", "fev", "mar", "abr", "mai", "jun", "jul", "ago", "set", "out", "nov", "dez"];
const MESES_LONGOS = [
  "janeiro", "fevereiro", "março", "abril", "maio", "junho",
  "julho", "agosto", "setembro", "outubro", "novembro", "dezembro",
];

/** "2026-11" → "nov/26" */
export function mesCurto(mes: string): string {
  const [ano, numeroMes] = mes.split("-");
  return `${MESES[Number(numeroMes) - 1]}/${ano.slice(2)}`;
}

/** "2026-11" → "novembro de 2026" */
export function mesLongo(mes: string): string {
  const [ano, numeroMes] = mes.split("-");
  return `${MESES_LONGOS[Number(numeroMes) - 1]} de ${ano}`;
}

export function mesAtual(): string {
  // Data de hoje no fuso da loja, no formato AAAA-MM
  return new Date().toLocaleDateString("sv-SE", { timeZone: "America/Fortaleza" }).slice(0, 7);
}

export function hojeIso(): string {
  return new Date().toLocaleDateString("sv-SE", { timeZone: "America/Fortaleza" });
}

export function mesVizinho(mes: string, passo: number): string {
  const [ano, numeroMes] = mes.split("-").map(Number);
  const d = new Date(Date.UTC(ano, numeroMes - 1 + passo, 1));
  return `${d.getUTCFullYear()}-${String(d.getUTCMonth() + 1).padStart(2, "0")}`;
}

export function placa(valor: string | null): string {
  if (!valor) return "sem placa";
  return `${valor.slice(0, 3)}-${valor.slice(3)}`;
}

export function telefone(valor: string | null): string {
  if (!valor) return "—";
  const ddd = valor.slice(0, 2);
  const resto = valor.slice(2);
  return `(${ddd}) ${resto.slice(0, resto.length - 4)}-${resto.slice(-4)}`;
}

export function cpfCnpj(valor: string | null): string {
  if (!valor) return "—";
  if (valor.length === 11) return valor.replace(/(.{3})(.{3})(.{3})(.{2})/, "$1.$2.$3-$4");
  return valor.replace(/(.{2})(.{3})(.{3})(.{4})(.{2})/, "$1.$2.$3/$4-$5");
}

/** Texto digitado ("14.900,50" ou "14900.5") → "14900.50" para a API; null se vazio/inválido. */
/**
 * Valor digitado em reais → número em texto com ponto decimal ("14.900,50" → "14900.50").
 * Sem vírgula, ponto seguido de 3 dígitos é separador de milhar ("14.900" → "14900"); senão é
 * o ponto decimal de um valor vindo da API ("14900.5"). Vazio → "".
 */
export function normalizarValor(texto: string): string {
  const limpo = texto.replace(/[R$\s]/g, "");
  if (limpo.includes(",")) return limpo.replace(/\./g, "").replace(",", ".");
  if (/^\d{1,3}(\.\d{3})+$/.test(limpo)) return limpo.replace(/\./g, "");
  return limpo;
}

export function valorParaApi(texto: string): string | null {
  const normal = normalizarValor(texto);
  if (!normal) return null;
  const n = Number(normal);
  return Number.isFinite(n) ? n.toFixed(2) : null;
}

/** "6.50" → "6,5%" */
export function percentual(valor: string | number): string {
  return `${Number(valor).toLocaleString("pt-BR", { maximumFractionDigits: 2 })}%`;
}

/** Percentual digitado ("6,5") → "6.50" para a API; null se vazio, fora de 0–100 ou com mais de 2 casas. */
export function percentualParaApi(texto: string): string | null {
  const normal = texto.trim().replace(",", ".");
  if (!/^\d{1,3}(\.\d{1,2})?$/.test(normal)) return null;
  const n = Number(normal);
  return n <= 100 ? n.toFixed(2) : null;
}

/** "14900.00" → "14.900,00" para preencher o campo */
export function valorParaCampo(valor: string | number | null | undefined): string {
  if (valor === null || valor === undefined || valor === "") return "";
  return Number(valor).toLocaleString("pt-BR", { minimumFractionDigits: 2, maximumFractionDigits: 2 });
}

export const SITUACAO: Record<Situacao, string> = {
  compra: "Compra",
  documentacao: "Documentação",
  preparacao: "Preparação",
  a_venda: "À venda",
  vendido: "Vendido",
  pos_venda: "Pós-venda",
  concluido: "Concluído",
};
export const SITUACOES_ESTOQUE: Situacao[] = ["compra", "documentacao", "preparacao", "a_venda"];
export const SITUACOES_VENDIDO: Situacao[] = ["vendido", "pos_venda", "concluido"];

export const TIPO: Record<TipoVeiculo, string> = { moto: "Moto", carro: "Carro" };
export const TIPO_CUSTO: Record<TipoCusto, string> = {
  manutencao: "Manutenção",
  documentacao: "Documentação",
  debito: "Débito pago (IPVA, multa…)",
  outro: "Outro",
};
export const FORMA: Record<FormaPagamento, string> = {
  a_vista: "À vista",
  financiado_banco: "Financiado (banco)",
  parcelado_loja: "Parcelado na loja",
};
export const PERFIL: Record<Perfil, string> = {
  dono: "Dono",
  gerente: "Gerente",
  financeiro: "Financeiro",
  vendedor: "Vendedor",
};
export const REGRA: Record<RegraComissao, string> = {
  percentual_lucro: "% do lucro",
  percentual_venda: "% do valor da venda",
  valor_fixo: "Valor fixo por venda",
};
export const STATUS_COMISSAO: Record<StatusComissao, string> = {
  pendente: "Pendente",
  paga: "Paga",
  cancelada: "Cancelada",
};

export function regraDescrita(regra: RegraComissao, valor: string): string {
  if (regra === "valor_fixo") return `${moeda(valor)} por venda`;
  const pct = Number(valor).toLocaleString("pt-BR");
  return regra === "percentual_lucro" ? `${pct}% do lucro` : `${pct}% da venda`;
}

export const COR_SITUACAO: Record<Situacao, "azul" | "verde" | "amarelo" | "cinza" | "laranja"> = {
  compra: "cinza",
  documentacao: "laranja",
  preparacao: "amarelo",
  a_venda: "azul",
  vendido: "verde",
  pos_venda: "verde",
  concluido: "cinza",
};

export const SITUACAO_PARCELA: Record<SituacaoParcela, string> = {
  aberta: "A vencer",
  vencida: "Vencida",
  paga: "Paga",
  estornada: "Estornada",
  cancelada: "Cancelada",
};
export const COR_PARCELA: Record<SituacaoParcela, "azul" | "verde" | "vermelho" | "cinza" | "laranja"> = {
  aberta: "azul",
  vencida: "vermelho",
  paga: "verde",
  estornada: "laranja",
  cancelada: "cinza",
};

export const STATUS_COBRANCA: Record<StatusCobranca, string> = {
  aguardando: "Criando no Asaas",
  pendente_dados: "Falta o CPF/CNPJ",
  erro: "Erro no Asaas",
  criada: "Carnê no Asaas",
  cancelada: "Cancelado",
};

export const ACAO_ETAPA: Record<AcaoEtapa, string> = {
  mensagem: "Mensagem ao cliente",
  ligacao: "Ligação (marca pendente)",
  alerta_interno: "Alerta interno",
};

/** Situação de um disparo da régua, para a tela. */
export const STATUS_DISPARO: Record<string, string> = {
  registrado: "Registrada (WhatsApp ainda não ligado)",
  enviado: "Enviada",
  falhou: "Falhou",
  sem_telefone: "Sem telefone",
  ligacao_pendente: "Ligação pendente",
  alerta: "Alerta interno",
  simulado: "Seria enviada",
  pausada: "Pausada",
};

/** Versão curta, para listas: "só registrada", "enviada"… */
export const STATUS_DISPARO_CURTO: Record<string, string> = {
  registrado: "só registrada",
  enviado: "enviada",
  falhou: "falhou",
  sem_telefone: "sem telefone",
};

/** -3 → "D−3", 0 → "D0", 2 → "D+2" */
export function rotuloDia(dias: number): string {
  if (dias === 0) return "D0";
  return dias < 0 ? `D−${-dias}` : `D+${dias}`;
}

export const DIAS_SEMANA = ["Seg", "Ter", "Qua", "Qui", "Sex", "Sáb", "Dom"];

/** "2026-11-30" + n dias → "2026-12-03" (sem fuso) */
export function somarDias(iso: string, dias: number): string {
  const [ano, mes, dia] = iso.split("-").map(Number);
  const d = new Date(Date.UTC(ano, mes - 1, dia + dias));
  return d.toISOString().slice(0, 10);
}

// ---------- Linha do veículo

export const TIPO_DEBITO: Record<TipoDebito, string> = {
  ipva: "IPVA",
  licenciamento: "Licenciamento",
  multa: "Multa",
  outro: "Outro",
};

export const SITUACAO_GRAVAME: Record<SituacaoGravame, string> = {
  sem_gravame: "Sem gravame",
  registrado: "Registrado",
  baixa_pendente: "Baixa pendente",
  baixado: "Baixado",
};

export const COR_GRAVIDADE: Record<Gravidade, "vermelho" | "laranja" | "amarelo" | "cinza"> = {
  vermelho: "vermelho",
  laranja: "laranja",
  amarelo: "amarelo",
  cinza: "cinza",
};

/** Situação de um aviso da linha do veículo, para a tela. */
export const STATUS_AVISO: Record<string, string> = {
  alerta: "aviso interno",
  registrado: "só registrada (WhatsApp ainda não ligado)",
  enviado: "enviada",
  falhou: "falhou",
  sem_telefone: "sem telefone",
};

/** dias até o prazo → "vence em 3 dias", "vence hoje", "venceu há 2 dias" */
export function prazoRelativo(dias: number, verbo = "vence"): string {
  if (dias > 1) return `${verbo} em ${dias} dias`;
  if (dias === 1) return `${verbo} amanhã`;
  if (dias === 0) return `${verbo} hoje`;
  return `venceu há ${-dias} ${dias === -1 ? "dia" : "dias"}`;
}

// ---------- Renegociação (acordos)

export const STATUS_ACORDO: Record<StatusAcordo, string> = {
  aguardando_aprovacao: "Aguardando o dono",
  aguardando_aceite: "Aguardando o aceite",
  efetivando: "Efetivando no Asaas",
  erro: "Erro no Asaas",
  ativo: "Ativo",
  quitado: "Quitado",
  quebrado: "Quebrado",
  recusado: "Recusado",
  contraproposta: "Substituído",
  cancelado: "Cancelado",
};

export const COR_ACORDO: Record<StatusAcordo, "azul" | "verde" | "vermelho" | "cinza" | "laranja" | "amarelo"> = {
  aguardando_aprovacao: "amarelo",
  aguardando_aceite: "amarelo",
  efetivando: "azul",
  erro: "vermelho",
  ativo: "azul",
  quitado: "verde",
  quebrado: "vermelho",
  recusado: "cinza",
  contraproposta: "cinza",
  cancelado: "cinza",
};

export const CANAL_ACEITE: Record<CanalAceite, string> = {
  whatsapp: "WhatsApp",
  telefone: "Telefone",
  presencial: "Na loja",
  outro: "Outro",
};

export const ORIGEM_ENCARGOS: Record<string, string> = {
  asaas: "calculados pelo Asaas",
  estimado: "estimativa pelas regras do carnê (o Asaas ainda não informou)",
  sem: "sem juros e multa",
};
