/** Rótulos e formatos dos interessados, dos documentos anexados e da FIPE. */
import { moeda } from "./formato";
import type {
  OrigemInteressado,
  SituacaoInteressado,
  StatusAvisoInteressado,
  TipoDocumento,
} from "./tipos";

export const ORIGEM: Record<OrigemInteressado, string> = {
  loja: "Loja",
  whatsapp: "WhatsApp",
  instagram: "Instagram",
  site: "Site",
  indicacao: "Indicação",
  outro: "Outro",
};

export const SITUACAO_INTERESSADO: Record<SituacaoInteressado, string> = {
  novo: "Novo",
  em_contato: "Em contato",
  negociando: "Negociando",
  comprou: "Comprou",
  desistiu: "Desistiu",
};

export const SITUACOES_INTERESSADO = Object.keys(SITUACAO_INTERESSADO) as SituacaoInteressado[];

export const COR_SITUACAO_INTERESSADO: Record<
  SituacaoInteressado,
  "azul" | "verde" | "amarelo" | "cinza" | "laranja"
> = {
  novo: "amarelo",
  em_contato: "azul",
  negociando: "laranja",
  comprou: "verde",
  desistiu: "cinza",
};

export const STATUS_AVISO: Record<StatusAvisoInteressado, string> = {
  pendente: "Falta avisar",
  enviado: "Avisado",
  descartado: "Descartado",
};

export const TIPO_DOCUMENTO: Record<TipoDocumento, string> = {
  crlv: "CRLV",
  nota_compra: "Nota / recibo de compra",
  vistoria: "Vistoria",
  cnh_rg: "CNH / RG",
  comprovante_residencia: "Comprovante de residência",
  contrato: "Contrato assinado",
  outro: "Outro",
};

export const DOCUMENTOS_DO_VEICULO: TipoDocumento[] = ["crlv", "nota_compra", "vistoria", "outro"];
export const DOCUMENTOS_DO_CLIENTE: TipoDocumento[] = ["cnh_rg", "comprovante_residencia", "contrato", "outro"];

/** Limite e tipos aceitos no envio (a API confere o conteúdo de verdade). */
export const DOCUMENTO_MAX_MB = 10;
export const DOCUMENTO_ACEITA = "application/pdf,image/jpeg,image/png,.pdf,.jpg,.jpeg,.png";

/** 2348 → "2,3 KB"; 1572864 → "1,5 MB" */
export function tamanhoArquivo(bytes: number): string {
  if (bytes >= 1024 * 1024) {
    return `${(bytes / 1024 / 1024).toLocaleString("pt-BR", { maximumFractionDigits: 1 })} MB`;
  }
  return `${Math.max(1, Math.round(bytes / 1024)).toLocaleString("pt-BR")} KB`;
}

/** Retorno: "hoje", "atrasado 1 dia", "em 3 dias", "amanhã". */
export function retornoRelativo(iso: string | null, hoje: Date = new Date()): string | null {
  if (!iso) return null;
  const [a, m, d] = iso.split("-").map(Number);
  const alvo = Date.UTC(a, m - 1, d);
  const local = new Date(hoje.toLocaleString("en-US", { timeZone: "America/Fortaleza" }));
  const base = Date.UTC(local.getFullYear(), local.getMonth(), local.getDate());
  const dias = Math.round((alvo - base) / 86_400_000);
  if (dias === 0) return "hoje";
  if (dias === 1) return "amanhã";
  if (dias > 1) return `em ${dias} dias`;
  return dias === -1 ? "atrasado 1 dia" : `atrasado ${-dias} dias`;
}

/** "Olá, Gesson! Aqui é da RC Motos." Só a saudação: a mensagem não fala de dívida, porque o
 * número pode não ser mais do cliente (nunca falar da dívida com terceiros; a pessoa confirma
 * com quem fala e escreve o resto). */
export function saudacaoDaLoja(nome: string): string {
  const primeiro = nome.trim().split(/\s+/)[0] ?? "";
  const bonito = primeiro ? primeiro.charAt(0).toUpperCase() + primeiro.slice(1).toLowerCase() : "";
  return bonito ? `Olá, ${bonito}! Aqui é da RC Motos.` : "Olá! Aqui é da RC Motos.";
}

/** wa.me para falar com o interessado (Brasil), com ou sem mensagem. */
export function linkConversa(telefone: string, mensagem?: string): string {
  const numero = telefone.replace(/\D/g, "");
  const destino = numero.startsWith("55") ? numero : `55${numero}`;
  return `https://wa.me/${destino}${mensagem ? `?text=${encodeURIComponent(mensagem)}` : ""}`;
}

/** Diferença para a FIPE: "R$ 1.200,00 acima da FIPE (8,1%)". */
export function diferencaFipe(valor: string | number | null, fipe: string | number | null): {
  texto: string;
  acima: boolean;
} | null {
  if (valor === null || fipe === null || valor === "" || Number(fipe) <= 0) return null;
  const dif = Number(valor) - Number(fipe);
  const pct = (Math.abs(dif) / Number(fipe)) * 100;
  if (Math.abs(dif) < 0.5) return { texto: "igual à FIPE", acima: false };
  const pctTexto = pct.toLocaleString("pt-BR", { maximumFractionDigits: 1 });
  return {
    texto: `${moeda(Math.abs(dif))} ${dif > 0 ? "acima" : "abaixo"} da FIPE (${pctTexto}%)`,
    acima: dif > 0,
  };
}
