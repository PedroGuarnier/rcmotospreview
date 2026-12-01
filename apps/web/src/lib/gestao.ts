/** Rótulos e contas das despesas, do resultado do mês, do relatório do contador e das metas. */
import { ErroApi } from "./api";
import { moeda } from "./formato";
import type { CampoMeta, FormaDespesa, Meta } from "./tipos";

export const FORMA_DESPESA: Record<FormaDespesa, string> = {
  pix: "Pix",
  dinheiro: "Dinheiro",
  boleto: "Boleto",
  transferencia: "Transferência",
  cartao_debito: "Cartão de débito",
  cartao_credito: "Cartão de crédito",
  debito_automatico: "Débito automático",
  outra: "Outra",
};

/** Diferença entre dois valores em R$: "+R$ 1.200,00", "−R$ 300,00" ou "igual". */
export function diferenca(atual: string | number, anterior: string | number): string {
  const d = Math.round((Number(atual) - Number(anterior)) * 100) / 100;
  if (d === 0) return "igual";
  return `${d > 0 ? "+" : "−"}${moeda(Math.abs(d))}`;
}

/** Campos de meta na ordem da tela, com o rótulo e se é dinheiro. */
export const CAMPOS_META: { campo: CampoMeta; rotulo: string; dinheiro: boolean }[] = [
  { campo: "quantidade", rotulo: "Veículos", dinheiro: false },
  { campo: "faturamento", rotulo: "Faturamento", dinheiro: true },
  { campo: "quantidade_moto", rotulo: "Motos", dinheiro: false },
  { campo: "quantidade_carro", rotulo: "Carros", dinheiro: false },
  { campo: "faturamento_moto", rotulo: "Faturamento em motos", dinheiro: true },
  { campo: "faturamento_carro", rotulo: "Faturamento em carros", dinheiro: true },
];

/** O que o vendedor já fez em cada campo da meta. */
export function realizadoDe(meta: Meta, campo: CampoMeta): number {
  switch (campo) {
    case "quantidade":
      return meta.realizado.quantidade;
    case "faturamento":
      return Number(meta.realizado.faturamento);
    case "quantidade_moto":
      return meta.realizado_moto.quantidade;
    case "quantidade_carro":
      return meta.realizado_carro.quantidade;
    case "faturamento_moto":
      return Number(meta.realizado_moto.faturamento);
    case "faturamento_carro":
      return Number(meta.realizado_carro.faturamento);
  }
}

/** "52,5%" */
export function pct(valor: string | number | null | undefined): string {
  if (valor === null || valor === undefined) return "—";
  return `${Number(valor).toLocaleString("pt-BR", { maximumFractionDigits: 1 })}%`;
}

/**
 * Baixa um arquivo da API (planilha, csv, comprovante) sem sair da página. Erros (sem
 * permissão, mês inválido…) voltam como ErroApi, com a mensagem pronta para a tela.
 */
export async function baixarArquivo(caminho: string, nomePadrao: string): Promise<void> {
  let resposta: Response;
  try {
    resposta = await fetch(`/api${caminho}`);
  } catch {
    throw new ErroApi(0, "Sem conexão. Confira a internet e tente de novo.");
  }
  if (!resposta.ok) {
    const dados = await resposta.json().catch(() => null);
    throw new ErroApi(resposta.status, typeof dados?.detail === "string" ? dados.detail : "Não foi possível baixar.");
  }
  const disposicao = resposta.headers.get("content-disposition") ?? "";
  const nome = /filename="?([^";]+)"?/.exec(disposicao)?.[1] ?? nomePadrao;
  const url = URL.createObjectURL(await resposta.blob());
  const link = document.createElement("a");
  link.href = url;
  link.download = nome;
  document.body.appendChild(link);
  link.click();
  link.remove();
  setTimeout(() => URL.revokeObjectURL(url), 10_000);
}
