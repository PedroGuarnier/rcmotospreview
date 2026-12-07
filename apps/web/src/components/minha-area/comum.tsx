"use client";

/*
 * Minha área (área pessoal): peças repetidas nas telas. Tudo aqui é da pessoa logada; a API só
 * devolve o que é dela (nem o dono vê a área de outra pessoa).
 */

import Link from "next/link";
import { usePathname } from "next/navigation";
import { Botao, Etiqueta, classeChip } from "@/components/ui";
import { LINHA_CLICAVEL } from "@/components/gestao/visual";
import { data, moeda, prazoRelativo } from "@/lib/formato";
import type {
  GravidadePessoal,
  ItemVeiculoPessoal,
  LancamentoPessoal,
  TipoVeiculoPessoal,
} from "@/lib/tipos";

export const ITEM_VEICULO: Record<ItemVeiculoPessoal, string> = {
  ipva: "IPVA",
  licenciamento: "Licenciamento",
  seguro: "Seguro",
  revisao: "Revisão",
  manutencao: "Manutenção",
  multa: "Multa",
  financiamento: "Financiamento",
  combustivel: "Combustível",
  outro: "Outro gasto",
};

export const TIPO_VEICULO_PESSOAL: Record<TipoVeiculoPessoal, string> = {
  carro: "Carro",
  moto: "Moto",
  outro: "Outro",
};

export const COR_GRAVIDADE_PESSOAL: Record<GravidadePessoal, "vermelho" | "laranja" | "amarelo"> = {
  vencido: "vermelho",
  hoje: "vermelho",
  semana: "laranja",
  quinzena: "amarelo",
};

const ABAS = [
  { href: "/minha-area", rotulo: "Resumo" },
  { href: "/minha-area/lancamentos", rotulo: "Lançamentos" },
  { href: "/minha-area/recorrentes", rotulo: "Todo mês" },
  { href: "/minha-area/veiculos", rotulo: "Veículos" },
  { href: "/minha-area/historico", rotulo: "Histórico" },
  { href: "/minha-area/ajustes", rotulo: "Privacidade e ajustes" },
];

/** Abas da Minha área (rolam de lado no celular). */
export function AbasMinhaArea() {
  const caminho = usePathname();
  const ativa = ABAS.map((a) => a.href)
    .filter((href) => caminho === href || caminho.startsWith(`${href}/`))
    .sort((a, b) => b.length - a.length)[0];
  return (
    <nav aria-label="Minha área" className="-mx-4 mb-6 overflow-x-auto px-4 sm:-mx-6 sm:px-6 lg:mx-0 lg:mb-8 lg:px-0">
      <div className="flex w-max gap-2">
        {ABAS.map((a) => (
          <Link key={a.href} href={a.href} aria-current={a.href === ativa ? "page" : undefined} className={classeChip(a.href === ativa)}>
            {a.rotulo}
          </Link>
        ))}
      </div>
    </nav>
  );
}

/** Selo "Só você vê" (com o cadeado), para lembrar a pessoa em cada tela. */
export function SoVoce({ className = "" }: { className?: string }) {
  return (
    <span className={`inline-flex items-center gap-1.5 text-xs font-semibold text-verde ${className}`}>
      <svg aria-hidden viewBox="0 0 24 24" className="size-4" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round">
        <rect x="5" y="10.5" width="14" height="10" rx="2" />
        <path d="M8 10.5V7.5a4 4 0 0 1 8 0v3" />
      </svg>
      Só você vê
    </span>
  );
}

/** "vence em 3 dias", "pago em 02/12/2026", "recebido em…", "previsto para…" */
export function quandoLancamento(l: LancamentoPessoal): string {
  const receita = l.tipo === "receita";
  if (l.quitado) return `${receita ? "recebido" : "pago"} em ${data(l.data_pagamento)}`;
  if (l.dias_para_vencer !== null) {
    if (receita) {
      return l.dias_para_vencer < 0
        ? `não recebido · previsto para ${data(l.vencimento)}`
        : `previsto para ${data(l.vencimento)}`;
    }
    return `${prazoRelativo(l.dias_para_vencer)} · ${data(l.vencimento)}`;
  }
  return receita ? "a receber" : "a pagar";
}

/** Uma linha de lançamento: descrição, categoria, situação, valor (+ ação de pagar/receber). */
export function LinhaLancamento({
  l,
  aoAbrir,
  aoQuitar,
  ocupado,
  semVeiculo,
}: {
  l: LancamentoPessoal;
  aoAbrir: () => void;
  aoQuitar?: () => void;
  ocupado?: boolean;
  /** já está na tela do veículo: não repete o nome dele */
  semVeiculo?: boolean;
}) {
  const receita = l.tipo === "receita";
  return (
    <li className="flex items-center gap-3 py-1.5">
      <button type="button" onClick={aoAbrir} className={`min-w-0 flex-1 py-2.5 text-left ${LINHA_CLICAVEL}`}>
        <span className="flex flex-wrap items-center gap-x-2 gap-y-1">
          <span className="min-w-0 truncate font-semibold">{l.descricao}</span>
          {!l.quitado && l.atrasado && <Etiqueta cor="vermelho">{receita ? "Atrasada" : "Vencida"}</Etiqueta>}
          {!l.quitado && !l.atrasado && l.dias_para_vencer === 0 && <Etiqueta cor="vermelho">Hoje</Etiqueta>}
          {!l.quitado && !l.atrasado && l.dias_para_vencer !== 0 && (
            <Etiqueta cor={receita ? "azul" : "amarelo"}>{receita ? "A receber" : "A pagar"}</Etiqueta>
          )}
          {l.recorrente_id && <Etiqueta cor="cinza">Todo mês</Etiqueta>}
          {l.comprovante && <Etiqueta cor="azul">Comprovante</Etiqueta>}
        </span>
        <span className="block truncate text-sm text-suave">
          {l.categoria.nome}
          {!semVeiculo && l.veiculo && ` · ${l.veiculo.descricao}`}
          {l.item_veiculo && l.item_veiculo !== "outro" && semVeiculo ? ` · ${ITEM_VEICULO[l.item_veiculo]}` : ""}
          {" · "}
          {quandoLancamento(l)}
        </span>
      </button>
      <span className="flex shrink-0 flex-col items-end gap-1">
        <b className={`num ${receita ? "text-verde" : ""}`}>
          {receita ? "+" : "−"}
          {moeda(l.valor)}
        </b>
        {aoQuitar && !l.quitado && (
          <Botao
            tom="fantasma"
            pequeno
            disabled={ocupado}
            onClick={aoQuitar}
            aria-label={`Marcar ${l.descricao} como ${receita ? "recebida" : "paga"} hoje`}
          >
            {receita ? "Recebi" : "Paguei"}
          </Botao>
        )}
      </span>
    </li>
  );
}
