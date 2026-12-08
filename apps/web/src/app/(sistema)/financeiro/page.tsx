"use client";

import Link from "next/link";
import { useState } from "react";
import useSWR from "swr";
import { RelatorioContador } from "@/components/gestao/RelatorioContador";
import { ResultadoDoMes } from "@/components/gestao/ResultadoDoMes";
import { Exigir, usePode } from "@/components/Sessao";
import { LINHA_CLICAVEL, Numero, TITULO_SECAO } from "@/components/gestao/visual";
import { Aviso, CLASSE_CAMPO, Carregando, Cartao, Etiqueta, SeletorMes, Titulo } from "@/components/ui";
import { buscar, mensagemDe } from "@/lib/api";
import { data, mesAtual, mesLongo, mesVizinho, moeda } from "@/lib/formato";
import type { Financeiro, LinhaFinanceiro } from "@/lib/tipos";

const PRIMEIRAS = 6;

function semAcento(texto: string): string {
  return texto
    .normalize("NFD")
    .replace(/[\u0300-\u036f]/g, "")
    .toLowerCase();
}

/** Lista por venda: as maiores primeiro, cada uma com a barrinha do quanto pesa perto da maior.
 * Mostra as 6 primeiras e "Ver todas" (com busca) para não virar uma lista sem fim. */
function Linhas({ linhas, vazio, recebido }: { linhas: LinhaFinanceiro[]; vazio: string; recebido?: boolean }) {
  const [todas, setTodas] = useState(false);
  const [busca, setBusca] = useState("");
  if (linhas.length === 0) return <p className="divisor pt-4 text-sm text-suave">{vazio}</p>;

  const maior = Math.max(...linhas.map((l) => Number(l.valor)), 1);
  const termo = semAcento(busca.trim());
  const filtradas = termo
    ? linhas.filter((l) => semAcento(`${l.cliente} ${l.veiculo} ${l.venda_id}`).includes(termo))
    : linhas;
  const visiveis = todas ? filtradas : linhas.slice(0, PRIMEIRAS);
  const resto = linhas.slice(PRIMEIRAS);
  const valorResto = resto.reduce((soma, l) => soma + Number(l.valor), 0);

  return (
    <div>
      {todas && linhas.length > PRIMEIRAS && (
        <input
          type="search"
          value={busca}
          onChange={(e) => setBusca(e.target.value)}
          placeholder="Buscar cliente, veículo ou nº da venda…"
          aria-label="Buscar na lista"
          className={`${CLASSE_CAMPO} mb-3`}
        />
      )}
      <ul className="lista-pontilhada divisor">
        {visiveis.map((l) => (
          <li key={l.venda_id}>
            <Link
              href={`/estoque/${l.veiculo_id}#parcelas`}
              className={`flex items-center justify-between gap-3 py-3 ${LINHA_CLICAVEL}`}
            >
              <span className="min-w-0 flex-1">
                <span className="flex min-w-0 items-center gap-2">
                  <span className="truncate font-semibold">{l.cliente}</span>
                  {l.ilustrativa && <Etiqueta cor="amarelo">Ilustrativo</Etiqueta>}
                  {recebido && !l.ilustrativa && !l.conciliado && <Etiqueta cor="laranja">A conferir</Etiqueta>}
                </span>
                <span className="block truncate text-xs text-suave">
                  {l.veiculo} · venda nº {l.venda_id} · {l.parcelas} {l.parcelas === 1 ? "parcela" : "parcelas"}
                </span>
                <span aria-hidden className="mt-1.5 block h-1 rounded-full bg-gelo">
                  <span
                    className={`block h-full rounded-full ${recebido ? "bg-azul" : "bg-tinta"}`}
                    style={{ width: `${Math.max((Number(l.valor) / maior) * 100, 2)}%` }}
                  />
                </span>
              </span>
              <b className="num w-24 shrink-0 text-right sm:w-28">{moeda(l.valor)}</b>
            </Link>
          </li>
        ))}
      </ul>
      {todas && termo && filtradas.length === 0 && (
        <p className="pt-3 text-sm text-suave">Nada com “{busca.trim()}”.</p>
      )}
      {resto.length > 0 && (
        <div className="divisor flex flex-wrap items-center justify-between gap-x-3 gap-y-1 pt-3 text-sm">
          {todas ? (
            <span className="text-suave">
              {termo ? `${filtradas.length} de ${linhas.length} vendas` : `${linhas.length} vendas`}
            </span>
          ) : (
            <span className="text-suave">
              Mais {resto.length} {resto.length === 1 ? "venda" : "vendas"}:{" "}
              <b className="num text-tinta">{moeda(valorResto)}</b>
            </span>
          )}
          <button
            type="button"
            onClick={() => {
              setTodas(!todas);
              setBusca("");
            }}
            className="-mx-3 inline-flex min-h-11 items-center rounded-full px-3 font-semibold text-azul hover:bg-azul/10 lg:min-h-9"
          >
            {todas ? "Mostrar só as maiores" : `Ver todas as ${linhas.length}`}
          </button>
        </div>
      )}
    </div>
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
        <p className="mb-4 rounded-bloco bg-amarelo/30 px-5 py-3.5 text-sm lg:mb-6">
          Inclui carnês ilustrativos (dados de demonstração), que não existem no Asaas.
        </p>
      )}
      <div className="grid grid-cols-2 gap-3 sm:gap-4 xl:grid-cols-4">
        <Numero
          destaque
          largo
          rotulo="A receber até o mês que vem"
          valor={moeda(f.a_receber_total)}
          detalhe={`de hoje até ${data(f.ate)}`}
        />
        <Numero rotulo="Neste mês" valor={moeda(f.a_receber_mes_atual)} detalhe="a vencer" />
        <Numero rotulo="No mês que vem" valor={moeda(f.a_receber_mes_que_vem)} detalhe="a vencer" />
        <Numero largo rotulo="Em atraso" valor={moeda(f.em_atraso_total)} detalhe="vencido e não pago" />
      </div>

      <div className="mt-4 grid items-start gap-4 lg:mt-6 lg:grid-cols-2 lg:gap-6">
        <Cartao className="pad-cartao min-w-0">
          <div className="pb-4">
            <h2 className={TITULO_SECAO}>A receber, por venda</h2>
            <p className="mt-1 text-xs text-suave">
              Parcelas que vencem de hoje até {data(f.ate)}: {f.a_receber.length}{" "}
              {f.a_receber.length === 1 ? "venda" : "vendas"}, as maiores primeiro.
            </p>
          </div>
          <Linhas linhas={f.a_receber} vazio="Nenhuma parcela a vencer no período." />
        </Cartao>
        <Cartao className="pad-cartao min-w-0">
          <div className="flex flex-wrap items-start justify-between gap-3 pb-4">
            <div>
              <h2 className={TITULO_SECAO}>Recebido</h2>
              <p className="mt-1 text-xs text-suave">
                Confirmado pelo Asaas: <b className="num">{moeda(f.recebido_total)}</b> de {f.recebido.length}{" "}
                {f.recebido.length === 1 ? "venda" : "vendas"}.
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
        <div className="mt-4 lg:mt-6">
          <ResultadoDoMes comSeletor />
        </div>
      )}
      {pode("relatorio.contador") && (
        <div className="mt-4 lg:mt-6">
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
