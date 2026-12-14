"use client";

import { useState } from "react";
import useSWR from "swr";
import { GraficoAsaas } from "@/components/asaas/historico";
import { usePode } from "@/components/Sessao";
import { Cartao } from "@/components/ui";
import { buscar } from "@/lib/api";
import { mesAtual, mesCurto, mesLongo, moeda, numero } from "@/lib/formato";
import type { AsaasMes, MesVendasHistorico, PainelHistorico } from "@/lib/tipos";
import { Numero, TITULO_SECAO } from "./visual";

const COR_BNDV = "var(--color-nevoa)";
const COR_SISTEMA = "var(--color-azul)";

/** Vendas por mês: colunas empilhadas, BNDV embaixo e o sistema por cima (só quantidades). */
function GraficoVendas({ meses }: { meses: MesVendasHistorico[] }) {
  const [foco, setFoco] = useState<number | null>(null);
  const maior = Math.max(...meses.map((m) => m.bndv + m.sistema), 1);
  const teto = maior <= 4 ? 4 : Math.ceil(maior / 4) * 4;
  const marcado = foco === null ? null : meses[foco];
  return (
    <figure>
      <figcaption className="mb-4 flex flex-wrap items-center gap-x-5 gap-y-1 text-xs text-suave">
        <span className="inline-flex items-center gap-1.5">
          <i className="inline-block size-2.5 rounded-full" style={{ background: COR_BNDV }} /> No BNDV (sistema
          antigo)
        </span>
        <span className="inline-flex items-center gap-1.5">
          <i className="inline-block size-2.5 rounded-full" style={{ background: COR_SISTEMA }} /> No sistema novo
        </span>
      </figcaption>
      <div className="flex gap-2">
        <div className="relative h-40 w-6 shrink-0 text-right text-xs text-suave" aria-hidden>
          {[teto, teto / 2, 0].map((v) => (
            <span key={v} className="num absolute right-0 -translate-y-1/2" style={{ top: `${100 - (v / teto) * 100}%` }}>
              {v}
            </span>
          ))}
        </div>
        <div className="relative h-40 flex-1">
          {[teto, teto / 2, 0].map((v) => (
            <i
              key={v}
              aria-hidden
              className={`absolute inset-x-0 block h-px ${v === 0 ? "bg-suave/50" : "bg-borda"}`}
              style={{ top: `${100 - (v / teto) * 100}%` }}
            />
          ))}
          <div className="absolute inset-0 flex">
            {meses.map((m, i) => (
              <button
                key={m.mes}
                type="button"
                onMouseEnter={() => setFoco(i)}
                onMouseLeave={() => setFoco(null)}
                onFocus={() => setFoco(i)}
                onBlur={() => setFoco(null)}
                aria-label={`${mesLongo(m.mes)}: ${m.bndv} no BNDV, ${m.sistema} no sistema`}
                className={`relative min-w-0 flex-1 rounded-bloco ${foco === i ? "bg-azul/5" : ""}`}
              >
                <span className="absolute bottom-0 left-1/2 flex w-[60%] max-w-6 -translate-x-1/2 flex-col-reverse overflow-hidden rounded-t">
                  <i className="block" style={{ height: `${(m.bndv / teto) * 10}rem`, background: COR_BNDV }} />
                  <i className="block" style={{ height: `${(m.sistema / teto) * 10}rem`, background: COR_SISTEMA }} />
                </span>
              </button>
            ))}
          </div>
        </div>
      </div>
      <div className="ml-8 mt-1.5 flex text-[11px] text-suave" aria-hidden>
        {meses.map((m, i) => (
          <span key={m.mes} className={`min-w-0 flex-1 text-center ${i % 2 ? "max-sm:invisible" : ""}`}>
            {mesCurto(m.mes).split("/")[0]}
          </span>
        ))}
      </div>
      <p className="num mt-3 min-h-5 text-sm">
        {marcado ? (
          <>
            <b>{mesLongo(marcado.mes)}</b>: {marcado.bndv} no BNDV · {marcado.sistema} no sistema
          </>
        ) : (
          <span className="text-suave">Toque numa coluna para ver o mês.</span>
        )}
      </p>
    </figure>
  );
}

/**
 * "Antes do sistema" no painel: o que veio do BNDV (vendas, só quantidade: o BNDV não trouxe
 * valores) e, para quem vê o histórico do Asaas, o que entrou e o que vai entrar pelo Asaas.
 * Fica separado do faturamento e do lucro do mês, que contam só as vendas registradas no sistema.
 */
export function AntesDoSistema() {
  const pode = usePode();
  const { data: h } = useSWR<PainelHistorico>("/painel/historico", buscar);
  const { data: asaas } = useSWR<AsaasMes[]>(pode("asaas.historico") ? "/asaas-historico/meses" : null, buscar);
  if (!h) return null;
  const atual = mesAtual();
  const recebido = asaas?.filter((m) => m.mes < atual).reduce((s, m) => s + Number(m.recebido), 0) ?? 0;
  const aReceber = asaas?.filter((m) => m.mes >= atual).reduce((s, m) => s + Number(m.a_receber), 0) ?? 0;
  const temAsaas = recebido > 0 || aReceber > 0;
  if (h.bndv_total === 0 && !temAsaas) return null;
  const sistema12 = h.meses.reduce((s, m) => s + m.sistema, 0);
  const desde = h.bndv_primeira ? mesCurto(h.bndv_primeira.slice(0, 7)) : null;

  return (
    <Cartao className="pad-cartao">
      <div className="mb-5">
        <h2 className={TITULO_SECAO}>Antes do sistema</h2>
        <p className="mt-1 text-sm text-suave">
          {[h.bndv_total > 0 && "Vendas do BNDV (sistema antigo)", temAsaas && "o que passou pelo Asaas"]
            .filter(Boolean)
            .join(" e ")}
          . Fica à parte do faturamento e do lucro acima, que contam só as vendas registradas aqui
          {h.bndv_total > 0 && ": o BNDV não trouxe valores"}.
        </p>
      </div>
      <div className="grid grid-cols-2 gap-3 sm:gap-4 xl:grid-cols-4">
        {h.bndv_total > 0 && (
          <Numero
            rotulo="Vendidos no BNDV"
            valor={numero(h.bndv_total)}
            detalhe={desde ? `desde ${desde}` : undefined}
            className="bg-gelo"
          />
        )}
        {h.bndv_total > 0 && (
          <Numero
            rotulo="Vendas · 12 meses"
            valor={numero(h.bndv_12_meses + sistema12)}
            detalhe={`${h.bndv_12_meses} no BNDV · ${sistema12} no sistema`}
            className="bg-gelo"
          />
        )}
        {temAsaas && (
          <Numero
            rotulo="Recebido no Asaas · 12 meses"
            valor={moeda(recebido)}
            detalhe="pela data do pagamento"
            className="bg-gelo"
          />
        )}
        {temAsaas && (
          <Numero
            rotulo="A receber no Asaas"
            valor={moeda(aReceber)}
            detalhe="próximos 12 meses"
            className="bg-gelo"
          />
        )}
      </div>
      <div className={`mt-6 grid gap-6 ${h.bndv_total > 0 && temAsaas ? "lg:grid-cols-2" : ""}`}>
        {h.bndv_total > 0 && (
          <div className="min-w-0">
            <h3 className="mb-3 text-sm font-semibold">Vendas por mês</h3>
            <GraficoVendas meses={h.meses} />
          </div>
        )}
        {temAsaas && asaas && (
          <div className="min-w-0">
            <h3 className="mb-3 text-sm font-semibold">Asaas mês a mês</h3>
            <GraficoAsaas meses={asaas} mesAtual={atual} />
          </div>
        )}
      </div>
    </Cartao>
  );
}
