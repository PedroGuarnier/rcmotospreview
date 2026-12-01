"use client";

import { useState } from "react";
import useSWR from "swr";
import { Aviso, Botao, Cartao, SeletorMes, useAcao } from "@/components/ui";
import { buscar, mensagemDe } from "@/lib/api";
import { baixarArquivo } from "@/lib/gestao";
import { mesAtual, mesLongo, mesVizinho } from "@/lib/formato";
import type { RelatorioContador as Relatorio } from "@/lib/tipos";

/**
 * Relatório mensal para o contador: planilha .xlsx com todas as abas (resumo, vendas, custos,
 * despesas, comissões, recebimentos e, para quem tem acesso, aportes) ou uma aba em .csv.
 * Começa no mês passado, o último fechado.
 */
export function RelatorioContador() {
  const [mes, setMes] = useState(() => mesVizinho(mesAtual(), -1));
  const { data: r, error } = useSWR<Relatorio>(`/relatorios/contador/abas?mes=${mes}`, buscar, {
    keepPreviousData: true,
  });
  const { ocupado, erro, executar } = useAcao();
  const [baixando, setBaixando] = useState("");

  function baixar(formato: "xlsx" | "csv", aba?: string) {
    const params = new URLSearchParams({ mes, formato });
    if (aba) params.set("aba", aba);
    setBaixando(aba ?? formato);
    executar(() => baixarArquivo(`/relatorios/contador?${params}`, `rcmotos-${mes}.${formato}`)).finally(() =>
      setBaixando(""),
    );
  }

  return (
    <Cartao className="p-5 sm:p-6">
      <div className="mb-4 flex flex-wrap items-start justify-between gap-3">
        <div>
          <h2 className="text-lg font-bold">Relatório do contador</h2>
          <p className="text-xs text-suave">Tudo do mês numa planilha: valores em R$ e datas DD/MM/AAAA.</p>
        </div>
        <SeletorMes
          rotulo={mesLongo(mes)}
          aoAnterior={() => setMes(mesVizinho(mes, -1))}
          aoProximo={() => setMes(mesVizinho(mes, 1))}
          podeAvancar={mes < mesAtual()}
        />
      </div>

      {error && <Aviso>{mensagemDe(error)}</Aviso>}
      <div className="flex flex-wrap items-center gap-x-4 gap-y-2">
        <Botao ocupado={ocupado && baixando === "xlsx"} disabled={ocupado} onClick={() => baixar("xlsx")}>
          Baixar planilha (.xlsx)
        </Botao>
        <span className="num text-sm text-suave">{r?.arquivo ?? `rcmotos-${mes}.xlsx`}</span>
      </div>

      {r && (
        <div className="mt-4">
          <p className="mb-2 text-xs font-bold uppercase tracking-wider text-suave">Abas · ou baixe uma em .csv</p>
          <ul className="grid gap-x-4 sm:grid-cols-2">
            {r.abas.map((a) => (
              <li key={a.slug} className="flex items-center justify-between gap-3 border-b border-borda py-1.5 text-sm">
                <span className="min-w-0 truncate">
                  {a.nome}
                  {a.slug !== "resumo" && (
                    <span className="num text-suave">
                      {" "}
                      · {a.linhas} {a.linhas === 1 ? "linha" : "linhas"}
                    </span>
                  )}
                </span>
                <Botao
                  tom="fantasma"
                  pequeno
                  ocupado={ocupado && baixando === a.slug}
                  disabled={ocupado}
                  onClick={() => baixar("csv", a.slug)}
                  aria-label={`Baixar a aba ${a.nome} em CSV`}
                >
                  .csv
                </Botao>
              </li>
            ))}
          </ul>
        </div>
      )}
      <div className="mt-3 empty:hidden">
        <Aviso>{erro}</Aviso>
      </div>
    </Cartao>
  );
}
