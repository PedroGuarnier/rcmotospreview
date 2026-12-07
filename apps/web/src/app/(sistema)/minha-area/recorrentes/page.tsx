"use client";

import { useState } from "react";
import useSWR from "swr";
import { useBaseMinhaArea } from "@/components/minha-area/dados";
import { FormRecorrentePessoal } from "@/components/minha-area/Formularios";
import { TITULO_SECAO } from "@/components/gestao/visual";
import { Aviso, Botao, Carregando, Cartao, Etiqueta, Vazio } from "@/components/ui";
import { buscar, mensagemDe } from "@/lib/api";
import { mesCurto, moeda } from "@/lib/formato";
import type { RecorrentePessoal, TipoPessoal } from "@/lib/tipos";

function Lista({ itens, aoAbrir }: { itens: RecorrentePessoal[]; aoAbrir: (r: RecorrentePessoal) => void }) {
  return (
    <ul className="lista-pontilhada">
      {itens.map((r) => (
        <li key={r.id} className="py-1.5">
          <button
            type="button"
            onClick={() => aoAbrir(r)}
            className="-mx-3 flex w-[calc(100%+1.5rem)] items-center gap-3 rounded-bloco px-3 py-2.5 text-left transition-colors hover:bg-gelo"
          >
            <span className="min-w-0 flex-1">
              <span className="flex flex-wrap items-center gap-2">
                <span className="min-w-0 truncate font-semibold">{r.descricao}</span>
                {!r.ativa && <Etiqueta cor="cinza">Pausada</Etiqueta>}
                {r.ativa && !r.proxima && <Etiqueta cor="cinza">Encerrada</Etiqueta>}
              </span>
              <span className="block truncate text-sm text-suave">
                {r.categoria.nome} · todo dia {r.dia}
                {r.veiculo && ` · ${r.veiculo.descricao}`}
                {r.proxima && ` · próximo: ${mesCurto(r.proxima)}`}
                {r.fim && ` · até ${mesCurto(r.fim)}`}
              </span>
            </span>
            <b className={`num shrink-0 ${r.tipo === "receita" ? "text-verde" : ""}`}>{moeda(r.valor)}</b>
          </button>
        </li>
      ))}
    </ul>
  );
}

export default function RecorrentesPessoais() {
  const { data: lista, error, mutate } = useSWR<RecorrentePessoal[]>("/minha-area/recorrentes", buscar);
  const { categorias, veiculos, atualizarTudo } = useBaseMinhaArea();
  const [aberto, setAberto] = useState<RecorrentePessoal | TipoPessoal | null>(null);

  const entradas = (lista ?? []).filter((r) => r.tipo === "receita");
  const saidas = (lista ?? []).filter((r) => r.tipo === "despesa");
  const total = (itens: RecorrentePessoal[]) =>
    itens.filter((r) => r.ativa && r.proxima).reduce((soma, r) => soma + Number(r.valor), 0);

  return (
    <>
      <div className="mb-4 flex flex-wrap items-end justify-between gap-3 lg:mb-6">
        <p className="max-w-xl text-sm text-suave">
          O que se repete todo mês: aluguel, escola, plano de saúde, salário. O sistema lança sozinho no começo do mês e
          avisa perto do dia.
        </p>
        <div className="flex flex-wrap gap-2">
          <Botao disabled={!categorias || !veiculos} onClick={() => setAberto("despesa")}>
            + Conta fixa
          </Botao>
          <Botao tom="secundario" disabled={!categorias || !veiculos} onClick={() => setAberto("receita")}>
            + Receita fixa
          </Botao>
        </div>
      </div>
      {error && <Aviso>{mensagemDe(error)}</Aviso>}
      {!lista && !error && <Carregando />}
      {lista && lista.length === 0 && <Vazio>Nada que se repete todo mês ainda.</Vazio>}
      {lista && lista.length > 0 && (
        <div className="grid gap-4 lg:grid-cols-2 lg:gap-6 [&>*]:min-w-0">
          <Cartao className="pad-cartao">
            <div className="flex flex-wrap items-baseline justify-between gap-2 pb-2">
              <h2 className={TITULO_SECAO}>Contas fixas</h2>
              <span className="num text-sm text-suave">{moeda(total(saidas))} por mês</span>
            </div>
            {saidas.length ? <Lista itens={saidas} aoAbrir={setAberto} /> : <p className="text-sm text-suave">Nenhuma.</p>}
          </Cartao>
          <Cartao className="pad-cartao">
            <div className="flex flex-wrap items-baseline justify-between gap-2 pb-2">
              <h2 className={TITULO_SECAO}>Receitas fixas</h2>
              <span className="num text-sm text-suave">{moeda(total(entradas))} por mês</span>
            </div>
            {entradas.length ? <Lista itens={entradas} aoAbrir={setAberto} /> : <p className="text-sm text-suave">Nenhuma.</p>}
          </Cartao>
        </div>
      )}
      {aberto && categorias && veiculos && (
        <FormRecorrentePessoal
          recorrente={typeof aberto === "string" ? undefined : aberto}
          tipoInicial={typeof aberto === "string" ? aberto : undefined}
          categorias={categorias}
          veiculos={veiculos}
          aoFechar={() => setAberto(null)}
          aoSalvar={() => Promise.all([mutate(), atualizarTudo()])}
        />
      )}
    </>
  );
}
