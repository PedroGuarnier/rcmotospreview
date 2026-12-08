"use client";

import { useState } from "react";
import useSWR from "swr";
import { LinhaLancamento } from "@/components/minha-area/comum";
import { useBaseMinhaArea } from "@/components/minha-area/dados";
import { FormLancamento } from "@/components/minha-area/Formularios";
import { Numero } from "@/components/gestao/visual";
import { Aviso, Botao, Campo, Carregando, Cartao, Chip, SeletorMes, Selecao, Vazio, useAcao } from "@/components/ui";
import { api, buscar, mensagemDe } from "@/lib/api";
import { hojeIso, mesAtual, mesLongo, mesVizinho, moeda } from "@/lib/formato";
import type { LancamentoPessoal, LancamentosPessoais, TipoPessoal } from "@/lib/tipos";

type Filtro = "tudo" | "despesa" | "receita" | "pendentes";

export default function LancamentosPessoais() {
  const [mes, setMes] = useState(mesAtual());
  const [filtro, setFiltro] = useState<Filtro>("tudo");
  const [categoria, setCategoria] = useState("");
  const [busca, setBusca] = useState("");
  const params = new URLSearchParams({ mes });
  if (filtro === "despesa" || filtro === "receita") params.set("tipo", filtro);
  if (filtro === "pendentes") params.set("pendentes", "true");
  if (categoria) params.set("categoria_id", categoria);
  if (busca.trim()) params.set("busca", busca.trim());
  const { data: r, error, mutate } = useSWR<LancamentosPessoais>(`/minha-area/lancamentos?${params}`, buscar, {
    keepPreviousData: true,
  });
  const { categorias, veiculos, atualizarTudo } = useBaseMinhaArea();
  const [aberto, setAberto] = useState<LancamentoPessoal | TipoPessoal | null>(null);
  const { ocupado, erro, executar } = useAcao();

  const tipoDaCategoria = filtro === "receita" ? "receita" : filtro === "despesa" ? "despesa" : null;
  const opcoesCategoria = [
    { valor: "", rotulo: "Todas" },
    ...(categorias ?? [])
      .filter((c) => !tipoDaCategoria || c.tipo === tipoDaCategoria)
      .map((c) => ({ valor: String(c.id), rotulo: `${c.nome}${tipoDaCategoria ? "" : c.tipo === "receita" ? " (receita)" : ""}` })),
  ];

  return (
    <>
      <div className="mb-4 flex flex-wrap items-center justify-between gap-3">
        <SeletorMes
          rotulo={mesLongo(mes)}
          aoAnterior={() => setMes(mesVizinho(mes, -1))}
          aoProximo={() => setMes(mesVizinho(mes, 1))}
          podeAvancar={mes < mesVizinho(mesAtual(), 12)}
        />
        <div className="flex flex-wrap gap-2">
          <Botao disabled={!categorias || !veiculos} onClick={() => setAberto("despesa")}>
            + Despesa
          </Botao>
          <Botao tom="secundario" disabled={!categorias || !veiculos} onClick={() => setAberto("receita")}>
            + Receita
          </Botao>
        </div>
      </div>

      <div className="mb-4 flex flex-wrap gap-2 lg:mb-6" role="group" aria-label="Mostrar">
        {(
          [
            ["tudo", "Tudo"],
            ["despesa", "Saídas"],
            ["receita", "Entradas"],
            ["pendentes", "A pagar / receber"],
          ] as [Filtro, string][]
        ).map(([valor, rotulo]) => (
          <Chip
            key={valor}
            ativo={filtro === valor}
            onClick={() => {
              setFiltro(valor);
              setCategoria("");
            }}
          >
            {rotulo}
          </Chip>
        ))}
      </div>
      <div className="mb-4 grid gap-3 sm:grid-cols-2 lg:mb-6 lg:max-w-2xl">
        <Campo rotulo="Buscar" type="search" placeholder="Ex.: escola" value={busca} onChange={(e) => setBusca(e.target.value)} />
        <Selecao rotulo="Categoria" valor={categoria} aoMudar={setCategoria} opcoes={opcoesCategoria} />
      </div>

      {error && <Aviso>{mensagemDe(error)}</Aviso>}
      {!r && !error && <Carregando />}
      {r && (
        <>
          <div className="grid grid-cols-2 gap-3 sm:gap-4 xl:grid-cols-4">
            <Numero rotulo="Entradas" valor={moeda(r.totais.entradas)} detalhe={`${moeda(r.totais.a_receber)} a receber`} />
            <Numero rotulo="Saídas" valor={moeda(r.totais.saidas)} detalhe={`${moeda(r.totais.a_pagar)} a pagar`} />
            <Numero
              rotulo="Vencido"
              valor={moeda(r.totais.vencido)}
              detalhe={Number(r.totais.vencido) > 0 ? "contas que já passaram da data" : "nada vencido"}
            />
            <Numero destaque rotulo="Saldo do mês" valor={moeda(r.totais.saldo_previsto)} detalhe={`realizado: ${moeda(r.totais.saldo_realizado)}`} />
          </div>

          <div className="mt-4 lg:mt-6">
            {r.itens.length === 0 ? (
              <Vazio>Nenhum lançamento {filtro !== "tudo" || categoria || busca ? "com este filtro " : ""}em {mesLongo(r.mes)}.</Vazio>
            ) : (
              <Cartao className="pad-cartao py-3 lg:py-5">
                <ul className="lista-pontilhada">
                  {r.itens.map((l) => (
                    <LinhaLancamento
                      key={l.id}
                      l={l}
                      ocupado={ocupado}
                      aoAbrir={() => setAberto(l)}
                      aoQuitar={() =>
                        executar(async () => {
                          await api(`/minha-area/lancamentos/${l.id}`, { metodo: "PATCH", corpo: { data_pagamento: hojeIso() } });
                          await Promise.all([mutate(), atualizarTudo()]);
                        })
                      }
                    />
                  ))}
                </ul>
              </Cartao>
            )}
            <div className="mt-3 empty:hidden">
              <Aviso>{erro}</Aviso>
            </div>
          </div>
        </>
      )}

      {aberto && categorias && veiculos && (
        <FormLancamento
          lancamento={typeof aberto === "string" ? undefined : aberto}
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
