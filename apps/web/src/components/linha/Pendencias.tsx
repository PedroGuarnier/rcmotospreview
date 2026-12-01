"use client";

import Link from "next/link";
import useSWR from "swr";
import { usePode } from "@/components/Sessao";
import { Aviso, Carregando, Cartao, Etiqueta } from "@/components/ui";
import { LINK_CANTO } from "@/components/gestao/visual";
import { buscar, mensagemDe } from "@/lib/api";
import { STATUS_AVISO, data } from "@/lib/formato";
import type { Gravidade, Pendencia, Pendencias, TipoPendencia } from "@/lib/tipos";

export const PONTO: Record<Gravidade, string> = {
  vermelho: "bg-vermelho",
  laranja: "bg-laranja",
  amarelo: "bg-amarelo-escuro",
  cinza: "bg-suave/50",
};

const GRUPOS: { titulo: string; tipos: TipoPendencia[]; vazio: string }[] = [
  { titulo: "Débitos vencendo", tipos: ["debito_a_venda", "debito"], vazio: "Nenhum débito vencendo em 15 dias." },
  { titulo: "Transferência", tipos: ["transferencia"], vazio: "Nenhuma transferência perto do prazo." },
  { titulo: "Gravame para baixar", tipos: ["gravame"], vazio: "Nenhum gravame para baixar." },
  { titulo: "RENAVE", tipos: ["renave_saida", "renave_entrada"], vazio: "Nada pendente no RENAVE." },
];

const MAXIMO_POR_GRUPO = 5;

/** Link para a parte certa da página do veículo. */
export function linkDaPendencia(p: Pendencia): string {
  return `/estoque/${p.veiculo_id}#linha`;
}

function Item({ p }: { p: Pendencia }) {
  return (
    <li>
      <Link href={linkDaPendencia(p)} className="flex gap-2.5 py-2.5 hover:text-azul">
        <i aria-hidden className={`mt-1.5 size-2.5 shrink-0 rounded-full ${PONTO[p.gravidade]}`} />
        <span className="min-w-0">
          <b className="block text-sm font-semibold leading-snug">{p.titulo}</b>
          <span className="mt-0.5 block truncate text-xs text-suave">{p.veiculo}</span>
        </span>
      </Link>
    </li>
  );
}

/**
 * "Pendências da linha do veículo": débitos vencendo, transferências vencendo ou vencidas,
 * gravames para baixar e RENAVE, mais os últimos avisos do agendador. Cada perfil vê o que
 * pode (transferência e gravame só com linha.pos_venda: a API já filtra).
 */
export function PendenciasLinha({ comLinkQuadro = true }: { comLinkQuadro?: boolean }) {
  const posVenda = usePode()("linha.pos_venda");
  const { data: r, error } = useSWR<Pendencias>("/linha/pendencias", buscar, { refreshInterval: 60_000 });
  const grupos = r
    ? GRUPOS.filter((g) => posVenda || !g.tipos.some((t) => t === "transferencia" || t === "gravame")).map((g) => ({
        ...g,
        itens: r.pendencias.filter((p) => g.tipos.includes(p.tipo)),
      }))
    : [];
  return (
    <Cartao className="pad-cartao">
      <div className="mb-6 flex flex-wrap items-center justify-between gap-x-4 gap-y-2">
        <h2 className="titulo-display text-[26px] sm:text-[28px]">Pendências da linha do veículo</h2>
        {comLinkQuadro && (
          <Link href="/quadro" className={LINK_CANTO}>
            Abrir o quadro
          </Link>
        )}
      </div>
      {error ? (
        <Aviso>{mensagemDe(error)}</Aviso>
      ) : !r ? (
        <Carregando />
      ) : (
        <>
          <div className="grid gap-x-8 gap-y-6 sm:grid-cols-2 xl:grid-cols-4">
            {grupos.map((g) => (
              <section key={g.titulo} aria-label={g.titulo}>
                <h3 className="sobre flex items-center justify-between gap-2 text-suave">
                  {g.titulo}
                  {g.itens.length > 0 && (
                    <span className="num rounded-full bg-gelo px-2.5 py-0.5 tracking-normal">{g.itens.length}</span>
                  )}
                </h3>
                {g.itens.length === 0 ? (
                  <p className="mt-2 text-sm text-suave">{g.vazio}</p>
                ) : (
                  <ul className="lista-pontilhada mt-1">
                    {g.itens.slice(0, MAXIMO_POR_GRUPO).map((p) => (
                      <Item key={`${p.tipo}-${p.veiculo_id}-${p.titulo}`} p={p} />
                    ))}
                  </ul>
                )}
                {g.itens.length > MAXIMO_POR_GRUPO && (
                  <Link
                    href="/quadro?pendentes=1"
                    className="-ml-3 mt-1 inline-flex min-h-11 items-center rounded-full px-3 text-xs font-semibold text-azul hover:bg-azul/10 lg:min-h-8"
                  >
                    e mais {g.itens.length - MAXIMO_POR_GRUPO} no quadro
                  </Link>
                )}
              </section>
            ))}
          </div>
          {r.avisos.length > 0 && (
            <details className="group divisor mt-6 pt-2">
              <summary className="-mx-3 flex min-h-11 cursor-pointer list-none items-center justify-between rounded-full px-3 text-sm font-semibold hover:bg-gelo [&::-webkit-details-marker]:hidden">
                Avisos dos últimos dias ({r.avisos.length})
                <span aria-hidden className="text-suave transition-transform group-open:rotate-180">
                  ▾
                </span>
              </summary>
              <ul className="lista-pontilhada mt-1 text-sm">
                {r.avisos.slice(0, 12).map((a) => (
                  <li key={a.id} className="flex gap-3 py-2.5">
                    <span className="num w-20 shrink-0 text-xs text-suave">{data(a.dia)}</span>
                    <span className="min-w-0">
                      <span className="mr-1.5 inline-flex">
                        <Etiqueta cor={a.para === "comprador" ? "azul" : "laranja"}>
                          {a.para === "comprador" ? "Ao comprador" : "Equipe"}
                        </Etiqueta>
                      </span>
                      {a.veiculo_id ? (
                        <Link href={`/estoque/${a.veiculo_id}#linha`} className="hover:text-azul">
                          {a.texto}
                        </Link>
                      ) : (
                        a.texto
                      )}
                      {a.para === "comprador" && (
                        <span className="mt-0.5 block text-xs text-suave">{STATUS_AVISO[a.status] ?? a.status}</span>
                      )}
                    </span>
                  </li>
                ))}
              </ul>
            </details>
          )}
        </>
      )}
    </Cartao>
  );
}
