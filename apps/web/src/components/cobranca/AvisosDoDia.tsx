"use client";

import Link from "next/link";
import useSWR from "swr";
import { LINHA_CLICAVEL, LINK_CANTO, TITULO_SECAO } from "@/components/gestao/visual";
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
    <Cartao className="pad-cartao">
      <div className="mb-5 flex flex-wrap items-start justify-between gap-2">
        <h2 className={TITULO_SECAO}>
          Cobrança de hoje
          {r && <span className="num ml-2 align-middle font-sans text-base normal-case tracking-normal text-suave">{data(r.hoje)}</span>}
        </h2>
        <span className="flex items-center gap-2">
          {r?.ilustrativo && <Etiqueta cor="amarelo">Ilustrativo</Etiqueta>}
          {comLink && (
            <Link href="/cobranca" className={LINK_CANTO}>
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
        <div className="grid gap-8 lg:grid-cols-2 lg:gap-10">
          <div className="min-w-0">
            <p className="sobre text-suave">Vence hoje</p>
            <p className="titulo-display mt-2 text-[32px] leading-none sm:text-[36px]">{moeda(r.valor_vence_hoje)}</p>
            {r.vencem_hoje.length === 0 ? (
              <p className="mt-1 text-sm text-suave">Nenhuma parcela vence hoje.</p>
            ) : (
              <ul className="lista-pontilhada mt-3 text-sm">
                {r.vencem_hoje.map((p) => (
                  <li key={p.parcela_id}>
                    <Link
                      href={`/estoque/${p.veiculo_id}#parcelas`}
                      className={`flex items-center justify-between gap-3 py-2.5 ${LINHA_CLICAVEL}`}
                    >
                      <span className="min-w-0 truncate">
                        <span className="font-semibold">{p.cliente}</span>{" "}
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
            <p className="divisor mt-3 pt-3 text-sm">
              Em atraso: <b className="num text-vermelho">{moeda(r.em_atraso_valor)}</b>{" "}
              <span className="text-suave">
                ({r.em_atraso_clientes} {r.em_atraso_clientes === 1 ? "cliente" : "clientes"})
              </span>
            </p>
          </div>
          <div className="min-w-0">
            <p className="sobre text-suave">Precisa de atenção</p>
            {r.alertas.length === 0 ? (
              <p className="mt-2 text-sm text-suave">Nenhum alerta da régua.</p>
            ) : (
              <ul className="lista-pontilhada mt-2 text-sm">
                {r.alertas.slice(0, 8).map((a, i) => (
                  <li key={`${a.tipo}-${a.venda_id}-${i}`}>
                    <Link href={`/estoque/${a.veiculo_id}#parcelas`} className={`flex gap-2.5 py-2.5 ${LINHA_CLICAVEL}`}>
                      <span className="shrink-0">
                        <Etiqueta cor={ALERTA[a.tipo].cor}>{ALERTA[a.tipo].rotulo}</Etiqueta>
                      </span>
                      <span className="min-w-0">
                        {a.tipo === "alerta_interno" ? (
                          a.texto
                        ) : (
                          <>
                            <span className="font-semibold">{a.cliente}</span> — <span className="text-suave">{a.texto}</span>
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
