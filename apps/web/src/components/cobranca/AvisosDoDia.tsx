"use client";

import Link from "next/link";
import useSWR from "swr";
import { Aviso, Carregando, Cartao, Etiqueta } from "@/components/ui";
import { buscar, mensagemDe } from "@/lib/api";
import { data, moeda } from "@/lib/formato";
import type { ResumoCobranca } from "@/lib/tipos";

const ALERTA = {
  alerta_interno: { rotulo: "Alerta", cor: "vermelho" },
  ligacao: { rotulo: "Ligar", cor: "laranja" },
  carne: { rotulo: "Carnê", cor: "amarelo" },
  acordo: { rotulo: "Acordo", cor: "vermelho" },
} as const;

/** Avisos do dia da cobrança: o que vence hoje, o atraso e os alertas da régua. */
export function AvisosDoDia({ comLink = true }: { comLink?: boolean }) {
  const { data: r, error } = useSWR<ResumoCobranca>("/cobranca/resumo", buscar, { refreshInterval: 60_000 });
  return (
    <Cartao className="p-5 sm:p-6">
      <div className="mb-4 flex flex-wrap items-center justify-between gap-2">
        <h2 className="text-lg font-bold">
          Cobrança de hoje{r && <span className="num font-normal text-suave"> · {data(r.hoje)}</span>}
        </h2>
        <span className="flex items-center gap-2">
          {r?.ilustrativo && <Etiqueta cor="amarelo">Ilustrativo</Etiqueta>}
          {comLink && (
            <Link href="/cobranca" className="text-sm font-semibold text-azul hover:underline">
              Inadimplência
            </Link>
          )}
        </span>
      </div>
      {error ? (
        <Aviso>{mensagemDe(error)}</Aviso>
      ) : !r ? (
        <Carregando />
      ) : (
        <div className="grid gap-5 lg:grid-cols-2">
          <div>
            <p className="text-xs font-bold uppercase tracking-wider text-suave">Vence hoje</p>
            <p className="num mt-1 text-2xl font-bold">{moeda(r.valor_vence_hoje)}</p>
            {r.vencem_hoje.length === 0 ? (
              <p className="mt-1 text-sm text-suave">Nenhuma parcela vence hoje.</p>
            ) : (
              <ul className="mt-2 divide-y divide-borda text-sm">
                {r.vencem_hoje.map((p) => (
                  <li key={p.parcela_id}>
                    <Link
                      href={`/estoque/${p.veiculo_id}#parcelas`}
                      className="flex items-center justify-between gap-3 py-2 hover:text-azul"
                    >
                      <span className="min-w-0 truncate">
                        <b>{p.cliente}</b>{" "}
                        <span className="text-suave">
                          · parcela {p.numero}/{p.total_parcelas}
                        </span>
                      </span>
                      <b className="num shrink-0">{moeda(p.valor)}</b>
                    </Link>
                  </li>
                ))}
              </ul>
            )}
            <p className="mt-3 text-sm">
              Em atraso: <b className="num text-vermelho">{moeda(r.em_atraso_valor)}</b>{" "}
              <span className="text-suave">
                ({r.em_atraso_clientes} {r.em_atraso_clientes === 1 ? "cliente" : "clientes"})
              </span>
            </p>
          </div>
          <div>
            <p className="text-xs font-bold uppercase tracking-wider text-suave">Precisa de atenção</p>
            {r.alertas.length === 0 ? (
              <p className="mt-2 text-sm text-suave">Nenhum alerta da régua.</p>
            ) : (
              <ul className="mt-2 space-y-2 text-sm">
                {r.alertas.slice(0, 8).map((a, i) => (
                  <li key={`${a.tipo}-${a.venda_id}-${i}`}>
                    <Link href={`/estoque/${a.veiculo_id}#parcelas`} className="flex gap-2 hover:text-azul">
                      <span className="shrink-0">
                        <Etiqueta cor={ALERTA[a.tipo].cor}>{ALERTA[a.tipo].rotulo}</Etiqueta>
                      </span>
                      <span className="min-w-0">
                        {a.tipo === "alerta_interno" ? (
                          a.texto
                        ) : (
                          <>
                            <b>{a.cliente}</b> — <span className="text-suave">{a.texto}</span>
                          </>
                        )}
                      </span>
                    </Link>
                  </li>
                ))}
              </ul>
            )}
          </div>
        </div>
      )}
    </Cartao>
  );
}
