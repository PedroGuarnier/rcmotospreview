"use client";

import Link from "next/link";
import { useState } from "react";
import useSWR from "swr";
import { RelatorioContador } from "@/components/gestao/RelatorioContador";
import { ResultadoDoMes } from "@/components/gestao/ResultadoDoMes";
import { Exigir, usePode } from "@/components/Sessao";
import { Aviso, Carregando, Cartao, Etiqueta, SeletorMes, Titulo } from "@/components/ui";
import { buscar, mensagemDe } from "@/lib/api";
import { data, mesAtual, mesLongo, mesVizinho, moeda } from "@/lib/formato";
import type { Financeiro, LinhaFinanceiro } from "@/lib/tipos";

function Numero({ rotulo, valor, detalhe, destaque }: { rotulo: string; valor: string; detalhe?: string; destaque?: boolean }) {
  return (
    <div className={`rounded-2xl border p-4 sm:p-5 ${destaque ? "border-tinta bg-tinta text-white" : "border-borda bg-white"}`}>
      <p className={`text-xs font-bold uppercase tracking-wider ${destaque ? "text-amarelo" : "text-suave"}`}>{rotulo}</p>
      <p className="num mt-2 text-xl font-bold sm:text-[26px]">{moeda(valor)}</p>
      {detalhe && <p className={`mt-1 text-xs ${destaque ? "text-nevoa" : "text-suave"}`}>{detalhe}</p>}
    </div>
  );
}

function Linhas({ linhas, vazio, recebido }: { linhas: LinhaFinanceiro[]; vazio: string; recebido?: boolean }) {
  if (linhas.length === 0) return <p className="px-5 pb-5 text-sm text-suave">{vazio}</p>;
  return (
    <ul className="divide-y divide-borda border-t border-borda">
      {linhas.map((l) => (
        <li key={l.venda_id}>
          <Link
            href={`/estoque/${l.veiculo_id}#parcelas`}
            className="flex items-center justify-between gap-3 px-4 py-3 hover:bg-gelo/60 sm:px-5"
          >
            <span className="min-w-0">
              <span className="flex flex-wrap items-center gap-2">
                <b className="truncate">{l.cliente}</b>
                {l.ilustrativa && <Etiqueta cor="amarelo">Ilustrativo</Etiqueta>}
                {recebido && !l.ilustrativa && (
                  <Etiqueta cor={l.conciliado ? "verde" : "laranja"}>
                    {l.conciliado ? "Confirmado no Asaas" : "A conferir"}
                  </Etiqueta>
                )}
              </span>
              <span className="block truncate text-sm text-suave">
                {l.veiculo} · venda nº {l.venda_id}
              </span>
            </span>
            <span className="shrink-0 text-right">
              <b className="num block">{moeda(l.valor)}</b>
              <span className="text-xs text-suave">
                {l.parcelas} {l.parcelas === 1 ? "parcela" : "parcelas"}
              </span>
            </span>
          </Link>
        </li>
      ))}
    </ul>
  );
}

function Conteudo() {
  const pode = usePode();
  const [mes, setMes] = useState(mesAtual());
  const { data: f, error } = useSWR<Financeiro>(`/cobranca/financeiro?mes=${mes}`, buscar, {
    keepPreviousData: true,
  });
  if (error) return <Aviso>{mensagemDe(error)}</Aviso>;
  if (!f) return <Carregando />;
  return (
    <>
      <Titulo sobre="Parcelado na loja">Financeiro</Titulo>
      {f.ilustrativo && (
        <p className="mb-4 rounded-xl bg-amarelo/30 px-4 py-2.5 text-sm">
          Inclui carnês ilustrativos (dados de demonstração), que não existem no Asaas.
        </p>
      )}
      <div className="grid grid-cols-2 gap-3 lg:grid-cols-4">
        <Numero
          destaque
          rotulo="A receber até o mês que vem"
          valor={f.a_receber_total}
          detalhe={`de hoje até ${data(f.ate)}`}
        />
        <Numero rotulo="Neste mês" valor={f.a_receber_mes_atual} detalhe="a vencer" />
        <Numero rotulo="No mês que vem" valor={f.a_receber_mes_que_vem} detalhe="a vencer" />
        <Numero rotulo="Em atraso" valor={f.em_atraso_total} detalhe="vencido e não pago" />
      </div>

      <div className="mt-4 grid gap-4 lg:grid-cols-2">
        <Cartao className="min-w-0">
          <div className="p-5 pb-3">
            <h2 className="text-lg font-bold">A receber, por venda</h2>
            <p className="text-xs text-suave">Parcelas que vencem de hoje até {data(f.ate)}.</p>
          </div>
          <Linhas linhas={f.a_receber} vazio="Nenhuma parcela a vencer no período." />
        </Cartao>
        <Cartao className="min-w-0">
          <div className="flex flex-wrap items-start justify-between gap-3 p-5 pb-3">
            <div>
              <h2 className="text-lg font-bold">Recebido</h2>
              <p className="text-xs text-suave">
                Confirmado pelo Asaas (webhook ou conferência): <b className="num">{moeda(f.recebido_total)}</b>
              </p>
            </div>
            <SeletorMes
              rotulo={mesLongo(mes)}
              aoAnterior={() => setMes(mesVizinho(mes, -1))}
              aoProximo={() => setMes(mesVizinho(mes, 1))}
              podeAvancar={mes < mesAtual()}
            />
          </div>
          <Linhas linhas={f.recebido} vazio={`Nada recebido em ${mesLongo(mes)}.`} recebido />
        </Cartao>
      </div>

      {/* ---------- Resultado do mês (quem vê custos) e relatório do contador */}
      {pode("custos.ver") && pode("despesas.ver") && (
        <div className="mt-4">
          <ResultadoDoMes comSeletor />
        </div>
      )}
      {pode("relatorio.contador") && (
        <div className="mt-4">
          <RelatorioContador />
        </div>
      )}
    </>
  );
}

export default function Pagina() {
  return (
    <Exigir permissao="cobranca.ver">
      <Conteudo />
    </Exigir>
  );
}
