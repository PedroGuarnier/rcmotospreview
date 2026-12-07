"use client";

import useSWR, { useSWRConfig } from "swr";
import { buscar } from "@/lib/api";
import type { CategoriaPessoal, VeiculoPessoal } from "@/lib/tipos";

/** Categorias e veículos da pessoa (para os formulários) e um "atualizar tudo" da Minha área:
 * resumo, lançamentos, veículos, avisos do menu e histórico. */
export function useBaseMinhaArea() {
  const { data: categorias, mutate: mutarCategorias } = useSWR<CategoriaPessoal[]>("/minha-area/categorias", buscar);
  const { data: veiculos } = useSWR<VeiculoPessoal[]>("/minha-area/veiculos", buscar);
  const { mutate } = useSWRConfig();
  const atualizarTudo = () =>
    Promise.all([
      mutate((chave) => typeof chave === "string" && chave.startsWith("/minha-area/")),
      // histórico pessoal (useSWRInfinite guarda com outra chave)
      mutate((chave) => typeof chave === "string" && chave.includes("/minha-area/historico")),
      mutarCategorias(),
    ]);
  return { categorias, veiculos, atualizarTudo };
}
