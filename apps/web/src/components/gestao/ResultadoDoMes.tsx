"use client";

import Link from "next/link";
import { useState } from "react";
import useSWR from "swr";
import { Aviso, Carregando, Cartao, SeletorMes } from "@/components/ui";
import { TITULO_SECAO } from "./visual";
import { buscar, mensagemDe } from "@/lib/api";
import { diferenca } from "@/lib/gestao";
import { mesAtual, mesCurto, mesLongo, mesVizinho, moeda, moedaCurta } from "@/lib/formato";
import type { Resultado, ResultadoMes } from "@/lib/tipos";

type Chave = "lucro_bruto" | "imposto" | "comissoes" | "despesas";

const LINHAS: { chave: Chave; rotulo: string; sinal: "" | "−" }[] = [
  { chave: "lucro_bruto", rotulo: "Lucro bruto das vendas", sinal: "" },
  { chave: "imposto", rotulo: "Imposto estimado", sinal: "−" },
  { chave: "comissoes", rotulo: "Comissões", sinal: "−" },
  { chave: "despesas", rotulo: "Despesas da loja", sinal: "−" },
];

const corDo = (valor: string | number) => (Number(valor) < 0 ? "text-vermelho" : "text-verde");

/** Evolução do resultado: uma barra por mês (acima de zero em azul, abaixo em vermelho). */
function Evolucao({ serie, mes }: { serie: ResultadoMes[]; mes: string }) {
  const valores = serie.map((m) => Number(m.resultado));
  const maximo = Math.max(...valores, 0);
  const minimo = Math.min(...valores, 0);
  const amplitude = maximo - minimo || 1;
  const zero = (maximo / amplitude) * 100; // % do topo até a linha do zero
  const descricao = serie.map((m) => `${mesLongo(m.mes)}: ${moeda(m.resultado)}`).join("; ");

  return (
    <figure>
      <div role="img" aria-label={`Resultado por mês. ${descricao}`} className="relative h-40">
        <i aria-hidden className="absolute inset-x-0 block h-px bg-suave/50" style={{ top: `${zero}%` }} />
        <div className="absolute inset-0 flex gap-1.5 sm:gap-2.5">
          {serie.map((m) => {
            const valor = Number(m.resultado);
            const altura = (Math.abs(valor) / amplitude) * 100;
            const topo = valor >= 0 ? zero - altura : zero;
            return (
              <div key={m.mes} className="relative flex-1" title={`${mesLongo(m.mes)}: ${moeda(m.resultado)}`}>
                <i
                  className={`absolute inset-x-0 block ${valor >= 0 ? "rounded-t bg-azul" : "rounded-b bg-vermelho"} ${
                    m.mes === mes ? "" : "opacity-50"
                  }`}
                  style={{ top: `${topo}%`, height: `${Math.max(altura, valor === 0 ? 0 : 1)}%` }}
                />
              </div>
            );
          })}
        </div>
      </div>
      <div className="mt-1.5 flex gap-1.5 text-center text-[11px] text-suave sm:gap-2.5" aria-hidden>
        {serie.map((m) => (
          <span key={m.mes} className={`num flex-1 ${m.mes === mes ? "font-semibold text-tinta" : ""}`}>
            {mesCurto(m.mes)}
            <span className="block">
              {Number(m.resultado) < 0 ? "−" : ""}
              {moedaCurta(Math.abs(Number(m.resultado))).replace(/R\$\s/, "")}
            </span>
          </span>
        ))}
      </div>
      <details className="mt-4 text-sm">
        <summary className="cursor-pointer py-1.5 font-medium text-azul">Ver em tabela</summary>
        {/* w-0 + min-w-full: a tabela larga rola só aqui dentro, sem alargar o cartão */}
        <div className="mt-2 w-0 min-w-full overflow-x-auto">
          <table className="num w-full min-w-[560px] text-left text-sm">
            <thead className="text-xs uppercase text-suave">
              <tr className="divisor-baixo">
                <th className="py-1.5 font-semibold">Mês</th>
                <th className="py-1.5 text-right font-semibold">Lucro bruto</th>
                <th className="py-1.5 text-right font-semibold">Imposto</th>
                <th className="py-1.5 text-right font-semibold">Comissões</th>
                <th className="py-1.5 text-right font-semibold">Despesas</th>
                <th className="py-1.5 text-right font-semibold">Resultado</th>
              </tr>
            </thead>
            <tbody className="lista-pontilhada">
              {serie.map((m) => (
                <tr key={m.mes}>
                  <td className="py-1.5">{mesCurto(m.mes)}</td>
                  <td className="py-1.5 text-right">{moeda(m.lucro_bruto)}</td>
                  <td className="py-1.5 text-right">{moeda(m.imposto)}</td>
                  <td className="py-1.5 text-right">{moeda(m.comissoes)}</td>
                  <td className="py-1.5 text-right">{moeda(m.despesas)}</td>
                  <td className={`py-1.5 text-right font-semibold ${corDo(m.resultado)}`}>{moeda(m.resultado)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </details>
    </figure>
  );
}

/**
 * Resultado (lucro real) do mês: lucro bruto das vendas − imposto estimado − comissões −
 * despesas da loja, comparado com o mês anterior, e a evolução dos últimos 6 meses.
 * Só para quem vê custos e despesas (a API também confere).
 */
export function ResultadoDoMes({ comSeletor = false }: { comSeletor?: boolean }) {
  const [mes, setMes] = useState(mesAtual());
  const { data: r, error } = useSWR<Resultado>(`/resultado?mes=${mes}`, buscar, {
    keepPreviousData: true,
    refreshInterval: comSeletor ? 0 : 60_000,
  });

  return (
    <Cartao className="pad-cartao">
      <div className="mb-6 flex flex-wrap items-start justify-between gap-3">
        <div>
          <h2 className={TITULO_SECAO}>Resultado do mês</h2>
          <p className="mt-1 text-xs text-suave">Lucro real: o lucro das vendas menos imposto, comissões e despesas da loja.</p>
        </div>
        {comSeletor && (
          <SeletorMes
            rotulo={mesLongo(mes)}
            aoAnterior={() => setMes(mesVizinho(mes, -1))}
            aoProximo={() => setMes(mesVizinho(mes, 1))}
            podeAvancar={mes < mesAtual()}
          />
        )}
      </div>

      {error ? (
        <Aviso>{mensagemDe(error)}</Aviso>
      ) : !r ? (
        <Carregando />
      ) : (
        <div className="grid grid-cols-1 gap-8 lg:grid-cols-2 lg:gap-10">
          <div className="min-w-0">
            <p className="sobre text-suave">Resultado de {mesLongo(r.atual.mes)}</p>
            <p className={`titulo-display mt-2 text-[36px] leading-none sm:text-[44px] ${corDo(r.atual.resultado)}`}>
              {moeda(r.atual.resultado)}
            </p>
            <p className="mt-2 text-xs text-suave">
              {diferenca(r.atual.resultado, r.anterior.resultado)} em relação a {mesLongo(r.anterior.mes)} (
              <span className="num">{moeda(r.anterior.resultado)}</span>)
            </p>

            <table className="num mt-5 w-full text-sm">
              <thead className="text-xs text-suave">
                <tr className="divisor-baixo">
                  <th className="py-1.5 text-left font-semibold">
                    <span className="sr-only">Linha</span>
                  </th>
                  <th className="py-1.5 text-right font-semibold">{mesCurto(r.atual.mes)}</th>
                  <th className="hidden py-1.5 pl-3 text-right font-semibold sm:table-cell">
                    {mesCurto(r.anterior.mes)}
                  </th>
                </tr>
              </thead>
              <tbody className="lista-pontilhada">
                {LINHAS.map(({ chave, rotulo, sinal }) => (
                  <tr key={chave}>
                    <td className="py-2 pr-2 align-top">
                      {chave === "despesas" ? (
                        <Link href="/despesas" className="font-medium hover:text-azul hover:underline">
                          {sinal} {rotulo}
                        </Link>
                      ) : (
                        <span className="font-medium">
                          {sinal} {rotulo}
                        </span>
                      )}
                      {chave === "lucro_bruto" && (
                        <span className="block text-xs text-suave">
                          {r.atual.vendas} {r.atual.vendas === 1 ? "venda" : "vendas"} · faturamento{" "}
                          {moeda(r.atual.faturamento)}
                        </span>
                      )}
                      {chave === "despesas" && Number(r.despesas_a_pagar) > 0 && (
                        <span className="block text-xs text-suave">{moeda(r.despesas_a_pagar)} ainda a pagar</span>
                      )}
                    </td>
                    <td className="whitespace-nowrap py-2 text-right align-top">{moeda(r.atual[chave])}</td>
                    <td className="hidden whitespace-nowrap py-2 pl-3 text-right align-top text-suave sm:table-cell">
                      {moeda(r.anterior[chave])}
                    </td>
                  </tr>
                ))}
                <tr className="border-t-[1.5px] border-tinta/40">
                  <td className="py-2.5 font-semibold">= Resultado</td>
                  <td className={`whitespace-nowrap py-2.5 text-right font-semibold ${corDo(r.atual.resultado)}`}>
                    {moeda(r.atual.resultado)}
                  </td>
                  <td className="hidden whitespace-nowrap py-2.5 pl-3 text-right font-semibold text-suave sm:table-cell">
                    {moeda(r.anterior.resultado)}
                  </td>
                </tr>
              </tbody>
            </table>

            {(r.despesas_por_categoria.length > 0 || r.comissoes_por_vendedor.length > 0) && (
              <details className="mt-4 text-sm">
                <summary className="cursor-pointer py-1.5 font-medium text-azul">Detalhe das despesas e comissões</summary>
                <div className="mt-3 grid gap-5 sm:grid-cols-2">
                  <div>
                    <p className="sobre mb-1.5 text-suave">Despesas por categoria</p>
                    {r.despesas_por_categoria.length === 0 ? (
                      <p className="text-suave">Nenhuma despesa no mês.</p>
                    ) : (
                      <ul className="num lista-pontilhada">
                        {r.despesas_por_categoria.map((l) => (
                          <li key={l.nome} className="flex justify-between gap-3 py-2">
                            <span className="min-w-0 truncate">{l.nome}</span>
                            <span className="shrink-0 font-semibold">{moeda(l.valor)}</span>
                          </li>
                        ))}
                      </ul>
                    )}
                  </div>
                  <div>
                    <p className="sobre mb-1.5 text-suave">Comissões por vendedor</p>
                    {r.comissoes_por_vendedor.length === 0 ? (
                      <p className="text-suave">Nenhuma comissão no mês.</p>
                    ) : (
                      <ul className="num lista-pontilhada">
                        {r.comissoes_por_vendedor.map((l) => (
                          <li key={l.nome} className="flex justify-between gap-3 py-2">
                            <span className="min-w-0 truncate">{l.nome}</span>
                            <span className="shrink-0 font-semibold">{moeda(l.valor)}</span>
                          </li>
                        ))}
                      </ul>
                    )}
                  </div>
                </div>
              </details>
            )}
          </div>

          <div className="min-w-0">
            <p className="sobre mb-4 text-suave">Últimos {r.serie.length} meses</p>
            <Evolucao serie={r.serie} mes={r.atual.mes} />
          </div>
        </div>
      )}
    </Cartao>
  );
}
