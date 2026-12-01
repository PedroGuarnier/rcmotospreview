/**
 * Venda nova: contas da tela de venda. A API confere tudo de novo (app/venda_pagamentos.py);
 * aqui é só para a tela mostrar o "falta / sobra" e a parcela enquanto a pessoa digita.
 *
 * Regra dos centavos (a mesma da API): as partes somam EXATAMENTE o valor da venda; no
 * parcelado na loja todas as parcelas são iguais e a parcela é arredondada PARA CIMA no
 * centavo, então o carnê nunca recebe menos que o valor parcelado. A sobra do arredondamento
 * (menos de 1 centavo por parcela) fica no total do carnê e não entra na soma das partes.
 */
import type { MeioPagamento, TipoPagamento } from "./tipos";

export const TIPO_PAGAMENTO: Record<TipoPagamento, string> = {
  entrada: "Entrada",
  troca: "Troca",
  financiamento: "Financiamento (banco)",
  parcelado_loja: "Parcelado na loja",
};

export const MEIO: Record<MeioPagamento, string> = {
  pix: "Pix",
  dinheiro: "Dinheiro",
  debito: "Cartão de débito",
  credito: "Cartão de crédito",
  transferencia: "Transferência",
};

/** "14.900,50" ou "14900.5" → centavos (inteiro); null se vazio ou inválido. */
export function centavos(texto: string | null | undefined): number | null {
  if (texto === null || texto === undefined) return null;
  const limpo = String(texto).replace(/[R$\s]/g, "");
  if (!limpo) return null;
  const normal = limpo.includes(",") ? limpo.replace(/\./g, "").replace(",", ".") : limpo;
  const n = Number(normal);
  return Number.isFinite(n) ? Math.round(n * 100) : null;
}

/** centavos → "14900.50" para a API */
export function paraApi(valor: number): string {
  return (valor / 100).toFixed(2);
}

/** centavos → "14.900,50" para o campo */
export function paraCampo(valor: number): string {
  return (valor / 100).toLocaleString("pt-BR", { minimumFractionDigits: 2, maximumFractionDigits: 2 });
}

/**
 * Parcela da Tabela Price em centavos, arredondada para cima: PMT = P·i ÷ (1 − (1+i)^−n);
 * com taxa 0, P ÷ n. `taxaMes` em % ao mês.
 */
export function parcelaPrice(principal: number, taxaMes: number, parcelas: number): number {
  if (parcelas < 1 || principal <= 0) return 0;
  if (taxaMes <= 0) return Math.ceil(principal / parcelas);
  const i = taxaMes / 100;
  const bruto = (principal * i) / (1 - Math.pow(1 + i, -parcelas));
  // tolerância de ponto flutuante: 333333.00000001 não vira 333334
  return Math.ceil(bruto - 1e-6);
}

/** Valida CPF ou CNPJ (só dígitos; o CNPJ alfanumérico também). */
export function documentoValido(texto: string): boolean {
  const doc = texto.toUpperCase().replace(/[^0-9A-Z]/g, "");
  const dv = (valores: number[], pesos: number[]) => {
    const resto = valores.reduce((s, v, k) => s + v * pesos[k], 0) % 11;
    return resto < 2 ? 0 : 11 - resto;
  };
  if (doc.length === 11 && /^\d+$/.test(doc) && !/^(\d)\1{10}$/.test(doc)) {
    const n = [...doc].map(Number);
    return (
      n[9] === dv(n.slice(0, 9), [10, 9, 8, 7, 6, 5, 4, 3, 2]) &&
      n[10] === dv(n.slice(0, 10), [11, 10, 9, 8, 7, 6, 5, 4, 3, 2])
    );
  }
  if (doc.length === 14 && /^[0-9A-Z]{12}\d{2}$/.test(doc) && !/^(.)\1{13}$/.test(doc)) {
    const v = [...doc].map((c) => c.charCodeAt(0) - 48);
    const p1 = [5, 4, 3, 2, 9, 8, 7, 6, 5, 4, 3, 2];
    const p2 = [6, ...p1];
    return v[12] === dv(v.slice(0, 12), p1) && v[13] === dv(v.slice(0, 13), p2);
  }
  return false;
}

export const UFS = [
  "AC", "AL", "AP", "AM", "BA", "CE", "DF", "ES", "GO", "MA", "MT", "MS", "MG", "PA",
  "PB", "PR", "PE", "PI", "RJ", "RN", "RS", "RO", "RR", "SC", "SP", "SE", "TO",
];

/** "64000100" → "64000-100" enquanto digita */
export function mascaraCep(texto: string): string {
  const d = texto.replace(/\D/g, "").slice(0, 8);
  return d.length > 5 ? `${d.slice(0, 5)}-${d.slice(5)}` : d;
}

/** CPF/CNPJ formatado enquanto digita */
export function mascaraDocumento(texto: string): string {
  const d = texto.replace(/[^0-9A-Za-z]/g, "").toUpperCase().slice(0, 14);
  if (d.length <= 11) {
    return d
      .replace(/^(\w{3})(\w)/, "$1.$2")
      .replace(/^(\w{3})\.(\w{3})(\w)/, "$1.$2.$3")
      .replace(/^(\w{3})\.(\w{3})\.(\w{3})(\w)/, "$1.$2.$3-$4");
  }
  return d
    .replace(/^(\w{2})(\w)/, "$1.$2")
    .replace(/^(\w{2})\.(\w{3})(\w)/, "$1.$2.$3")
    .replace(/^(\w{2})\.(\w{3})\.(\w{3})(\w)/, "$1.$2.$3/$4")
    .replace(/^(\w{2})\.(\w{3})\.(\w{3})\/(\w{4})(\w)/, "$1.$2.$3/$4-$5");
}
