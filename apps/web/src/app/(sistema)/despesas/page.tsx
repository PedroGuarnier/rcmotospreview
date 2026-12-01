"use client";

import { useState } from "react";
import useSWR from "swr";
import { FormDespesa, FormRecorrente } from "@/components/gestao/FormDespesa";
import { LINHA_CLICAVEL, Numero, TITULO_SECAO } from "@/components/gestao/visual";
import { Exigir, usePode } from "@/components/Sessao";
import {
  Aviso,
  Botao,
  Campo,
  Carregando,
  Cartao,
  Etiqueta,
  Modal,
  SeletorMes,
  Selecao,
  Titulo,
  Vazio,
  useAcao,
} from "@/components/ui";
import { api, buscar, mensagemDe } from "@/lib/api";
import { FORMA_DESPESA } from "@/lib/gestao";
import { data, hojeIso, mesAtual, mesCurto, mesLongo, mesVizinho, moeda } from "@/lib/formato";
import type { CategoriaDespesa, Despesa, DespesaRecorrente, Despesas } from "@/lib/tipos";

/** "vence 05/12/2026", "paga em 03/12/2026"… */
function quando(d: Despesa): string {
  if (d.paga) return `paga em ${data(d.data_pagamento)}`;
  if (d.vencimento) return d.vencida ? `venceu em ${data(d.vencimento)}` : `vence ${data(d.vencimento)}`;
  return "a pagar";
}

function Linha({
  d,
  aoAbrir,
  aoPagar,
  ocupado,
}: {
  d: Despesa;
  aoAbrir: () => void;
  aoPagar?: () => void;
  ocupado: boolean;
}) {
  return (
    <li className="flex items-center gap-3 py-1.5">
      <button type="button" onClick={aoAbrir} className={`min-w-0 flex-1 py-2.5 text-left ${LINHA_CLICAVEL}`}>
        <span className="flex flex-wrap items-center gap-x-2 gap-y-1">
          <span className="min-w-0 truncate font-semibold">{d.descricao}</span>
          {!d.paga && <Etiqueta cor={d.vencida ? "vermelho" : "amarelo"}>{d.vencida ? "Vencida" : "A pagar"}</Etiqueta>}
          {d.recorrente_id && <Etiqueta cor="cinza">Recorrente</Etiqueta>}
          {d.comprovante && <Etiqueta cor="azul">Comprovante</Etiqueta>}
        </span>
        <span className="block truncate text-sm text-suave">
          {d.categoria.nome} · {quando(d)}
          {d.forma && ` · ${FORMA_DESPESA[d.forma]}`}
        </span>
      </button>
      <span className="flex shrink-0 flex-col items-end gap-1">
        <b className="num">{moeda(d.valor)}</b>
        {aoPagar && (
          <Botao tom="fantasma" pequeno disabled={ocupado} onClick={aoPagar} aria-label={`Marcar ${d.descricao} como paga hoje`}>
            Pagar
          </Botao>
        )}
      </span>
    </li>
  );
}

/** Total por categoria no mês, em barras horizontais. */
function PorCategoria({ r }: { r: Despesas }) {
  const maior = Math.max(...r.por_categoria.map((t) => Number(t.total)), 1);
  return (
    <Cartao className="pad-cartao">
      <h2 className={`mb-4 ${TITULO_SECAO}`}>Por categoria</h2>
      {r.por_categoria.length === 0 ? (
        <p className="text-sm text-suave">Nada lançado em {mesLongo(r.mes)}.</p>
      ) : (
        <ul className="space-y-3 text-sm">
          {r.por_categoria.map((t) => (
            <li key={t.categoria.id}>
              <div className="mb-1 flex justify-between gap-3">
                <span className="min-w-0 truncate">
                  {t.categoria.nome} <span className="text-suave">· {t.quantidade}</span>
                </span>
                <b className="num shrink-0">{moeda(t.total)}</b>
              </div>
              <div className="h-2 overflow-hidden rounded-full bg-gelo">
                <i className="block h-full rounded-full bg-azul" style={{ width: `${(Number(t.total) / maior) * 100}%` }} />
              </div>
            </li>
          ))}
        </ul>
      )}

      <h3 className="sobre divisor mb-3 mt-6 pt-5 text-suave">Total por mês</h3>
      <ul className="num space-y-1.5 text-sm">
        {(() => {
          const topo = Math.max(...r.por_mes.map((m) => Number(m.total)), 1);
          return r.por_mes.map((m) => (
            <li key={m.mes} className="grid grid-cols-[3.5rem_1fr_auto] items-center gap-2">
              <span className={m.mes === r.mes ? "font-semibold" : "text-suave"}>{mesCurto(m.mes)}</span>
              <span className="h-2 overflow-hidden rounded-full bg-gelo">
                <i
                  className={`block h-full rounded-full ${m.mes === r.mes ? "bg-azul" : "bg-azul/40"}`}
                  style={{ width: `${(Number(m.total) / topo) * 100}%` }}
                />
              </span>
              <span className={m.mes === r.mes ? "font-semibold" : ""}>{moeda(m.total)}</span>
            </li>
          ));
        })()}
      </ul>
    </Cartao>
  );
}

function Recorrentes({
  categorias,
  editar,
  aoMudar,
}: {
  categorias: CategoriaDespesa[];
  editar: boolean;
  aoMudar: () => Promise<unknown>;
}) {
  const { data: lista, error, mutate } = useSWR<DespesaRecorrente[]>("/despesas/recorrentes", buscar);
  const [aberta, setAberta] = useState<DespesaRecorrente | "nova" | null>(null);
  return (
    <Cartao className="pad-cartao mt-4 lg:mt-6">
      <div className="flex flex-wrap items-start justify-between gap-3 pb-4">
        <div>
          <h2 className={TITULO_SECAO}>Despesas recorrentes</h2>
          <p className="mt-1 text-xs text-suave">Lançadas sozinhas todo mês, como “a pagar” (aluguel, salários, internet…).</p>
        </div>
        {editar && (
          <Botao tom="neutro" pequeno onClick={() => setAberta("nova")}>
            + Nova recorrente
          </Botao>
        )}
      </div>
      {error && <Aviso>{mensagemDe(error)}</Aviso>}
      {!lista && !error && <Carregando />}
      {lista && lista.length === 0 && <p className="divisor pt-4 text-sm text-suave">Nenhuma despesa recorrente.</p>}
      {lista && lista.length > 0 && (
        <ul className="lista-pontilhada divisor">
          {lista.map((r) => (
            <li key={r.id} className="py-1.5">
              <button
                type="button"
                disabled={!editar}
                onClick={() => setAberta(r)}
                className="-mx-3 flex w-[calc(100%+1.5rem)] items-center gap-3 rounded-bloco px-3 py-2.5 text-left transition-colors enabled:hover:bg-gelo"
              >
                <span className="min-w-0 flex-1">
                  <span className="flex flex-wrap items-center gap-2">
                    <span className="min-w-0 truncate font-semibold">{r.descricao}</span>
                    {!r.ativa && <Etiqueta cor="cinza">Pausada</Etiqueta>}
                    {r.ativa && !r.proxima && <Etiqueta cor="cinza">Encerrada</Etiqueta>}
                  </span>
                  <span className="block truncate text-sm text-suave">
                    {r.categoria.nome} · todo dia {r.dia}
                    {r.proxima && ` · próxima: ${mesCurto(r.proxima)}`}
                    {r.fim && ` · até ${mesCurto(r.fim)}`}
                  </span>
                </span>
                <b className="num shrink-0">{moeda(r.valor)}</b>
              </button>
            </li>
          ))}
        </ul>
      )}
      {aberta && (
        <FormRecorrente
          recorrente={aberta === "nova" ? undefined : aberta}
          categorias={categorias}
          aoFechar={() => setAberta(null)}
          aoSalvar={async () => {
            await mutate();
            await aoMudar(); // a deste mês aparece na lista na hora
          }}
        />
      )}
    </Cartao>
  );
}

/** Categorias: o dono cria, renomeia, desativa (com uso) ou exclui (sem uso). */
function Categorias({ categorias, aoMudar }: { categorias: CategoriaDespesa[]; aoMudar: () => Promise<unknown> }) {
  const [nova, setNova] = useState("");
  const [renomeando, setRenomeando] = useState<CategoriaDespesa | null>(null);
  const [nome, setNome] = useState("");
  const { ocupado, erro, executar } = useAcao();

  function fazer(fn: () => Promise<unknown>) {
    return executar(async () => {
      await fn();
      await aoMudar();
    });
  }

  return (
    <Cartao className="pad-cartao mt-4 lg:mt-6">
      <details>
        <summary className="cursor-pointer">
          <h2 className={`inline ${TITULO_SECAO}`}>Categorias</h2>
          <span className="text-sm text-suave"> · {categorias.filter((c) => c.ativa).length} ativas</span>
        </summary>
        <p className="mb-3 mt-2 text-xs text-suave">
          Categoria com despesa lançada não pode ser excluída: desative para tirar da lista de lançamento.
        </p>
        <ul className="lista-pontilhada">
          {categorias.map((c) => (
            <li key={c.id} className="flex flex-wrap items-center gap-2 py-3">
              <span className="min-w-0 flex-1 basis-40">
                <span className={`font-medium ${c.ativa ? "" : "text-suave"}`}>{c.nome}</span>
                {!c.ativa && (
                  <span className="ml-2">
                    <Etiqueta cor="cinza">Desativada</Etiqueta>
                  </span>
                )}
              </span>
              <span className="flex flex-wrap gap-1.5">
                <Botao
                  tom="neutro"
                  pequeno
                  disabled={ocupado}
                  onClick={() => {
                    setNome(c.nome);
                    setRenomeando(c);
                  }}
                >
                  Renomear
                </Botao>
                <Botao
                  tom="neutro"
                  pequeno
                  disabled={ocupado}
                  onClick={() =>
                    fazer(() => api(`/despesas/categorias/${c.id}`, { metodo: "PATCH", corpo: { ativa: !c.ativa } }))
                  }
                >
                  {c.ativa ? "Desativar" : "Ativar"}
                </Botao>
                {c.despesas === 0 && (
                  <Botao
                    tom="perigo"
                    pequeno
                    disabled={ocupado}
                    onClick={() => {
                      if (confirm(`Excluir a categoria "${c.nome}"?`))
                        fazer(() => api(`/despesas/categorias/${c.id}`, { metodo: "DELETE" }));
                    }}
                  >
                    Excluir
                  </Botao>
                )}
              </span>
            </li>
          ))}
        </ul>
        <form
          className="divisor mt-2 flex flex-wrap items-end gap-2 pt-4"
          onSubmit={(e) => {
            e.preventDefault();
            fazer(async () => {
              await api("/despesas/categorias", { corpo: { nome: nova } });
              setNova("");
            });
          }}
        >
          <Campo
            rotulo="Nova categoria"
            className="min-w-0 flex-1 basis-48"
            required
            maxLength={60}
            placeholder="Ex.: Combustível"
            value={nova}
            onChange={(e) => setNova(e.target.value)}
          />
          <Botao type="submit" tom="neutro" ocupado={ocupado}>
            Criar
          </Botao>
        </form>
        {!renomeando && (
          <div className="mt-3 empty:hidden">
            <Aviso>{erro}</Aviso>
          </div>
        )}
        {renomeando && (
          <Modal titulo="Renomear categoria" aoFechar={() => setRenomeando(null)}>
            <form
              className="space-y-4"
              onSubmit={async (e) => {
                e.preventDefault();
                const ok = await fazer(() =>
                  api(`/despesas/categorias/${renomeando.id}`, { metodo: "PATCH", corpo: { nome } }),
                );
                if (ok) setRenomeando(null);
              }}
            >
              <Campo rotulo="Nome" required autoFocus maxLength={60} value={nome} onChange={(e) => setNome(e.target.value)} />
              <p className="text-xs text-suave">As despesas já lançadas passam a mostrar o nome novo.</p>
              <Aviso>{erro}</Aviso>
              <div className="flex justify-end gap-2">
                <Botao tom="neutro" onClick={() => setRenomeando(null)}>
                  Cancelar
                </Botao>
                <Botao type="submit" ocupado={ocupado}>
                  Salvar
                </Botao>
              </div>
            </form>
          </Modal>
        )}
      </details>
    </Cartao>
  );
}

function Conteudo() {
  const pode = usePode();
  const editar = pode("despesas.editar");
  const [mes, setMes] = useState(mesAtual());
  const [categoria, setCategoria] = useState("");
  const chave = `/despesas?mes=${mes}${categoria ? `&categoria_id=${categoria}` : ""}`;
  const { data: r, error, mutate } = useSWR<Despesas>(chave, buscar, { keepPreviousData: true });
  const { data: categorias, mutate: mutateCategorias } = useSWR<CategoriaDespesa[]>("/despesas/categorias", buscar);
  const [aberta, setAberta] = useState<Despesa | "nova" | null>(null);
  const { ocupado, erro, executar } = useAcao();

  const atualizar = () => Promise.all([mutate(), mutateCategorias()]);

  return (
    <>
      <Titulo
        sobre="Gastos da loja"
        acoes={
          editar && (
            <Botao onClick={() => setAberta("nova")} disabled={!categorias}>
              + Lançar despesa
            </Botao>
          )
        }
      >
        Despesas
      </Titulo>
      <p className="-mt-4 mb-6 max-w-2xl text-sm text-suave lg:-mt-6 lg:mb-8">
        Aluguel, salários, contas e o que mais a loja paga. Não entram aqui os custos de cada veículo nem os
        aportes do dono.
      </p>

      <div className="mb-4 flex flex-wrap items-end justify-between gap-3 lg:mb-6">
        <SeletorMes
          rotulo={mesLongo(mes)}
          aoAnterior={() => setMes(mesVizinho(mes, -1))}
          aoProximo={() => setMes(mesVizinho(mes, 1))}
          podeAvancar={mes < mesVizinho(mesAtual(), 2)}
        />
        <Selecao
          rotulo="Categoria"
          className="w-full sm:w-60"
          valor={categoria}
          aoMudar={setCategoria}
          opcoes={[
            { valor: "", rotulo: "Todas" },
            ...(categorias ?? []).map((c) => ({ valor: String(c.id), rotulo: c.nome })),
          ]}
        />
      </div>

      {error && <Aviso>{mensagemDe(error)}</Aviso>}
      {!r && !error && <Carregando />}
      {r && (
        <>
          <div className="grid grid-cols-2 gap-3 sm:gap-4 lg:grid-cols-3">
            <Numero
              destaque
              largo
              rotulo={categoria ? "Total da categoria" : "Total do mês"}
              valor={moeda(r.total)}
              detalhe={`${r.itens.length} ${r.itens.length === 1 ? "despesa" : "despesas"} · competência ${mesCurto(r.mes)}`}
            />
            <Numero rotulo="Pago" valor={moeda(r.pago)} />
            <Numero
              rotulo="A pagar"
              valor={moeda(r.a_pagar)}
              detalhe={Number(r.vencido) > 0 ? `${moeda(r.vencido)} vencido` : undefined}
            />
          </div>

          <div className="mt-4 grid gap-4 lg:mt-6 lg:grid-cols-3 lg:gap-6">
            <div className="min-w-0 lg:col-span-2">
              {r.itens.length === 0 ? (
                <Vazio>
                  Nenhuma despesa {categoria ? "desta categoria " : ""}em {mesLongo(r.mes)}.
                </Vazio>
              ) : (
                <Cartao className="pad-cartao py-3 lg:py-5">
                  <ul className="lista-pontilhada">
                    {r.itens.map((d) => (
                      <Linha
                        key={d.id}
                        d={d}
                        ocupado={ocupado}
                        aoAbrir={() => setAberta(d)}
                        aoPagar={
                          editar && !d.paga
                            ? () =>
                                executar(async () => {
                                  await api(`/despesas/${d.id}`, { metodo: "PATCH", corpo: { data_pagamento: hojeIso() } });
                                  await mutate();
                                })
                            : undefined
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
            <div className="min-w-0">
              <PorCategoria r={r} />
            </div>
          </div>
        </>
      )}

      {categorias && <Recorrentes categorias={categorias} editar={editar} aoMudar={() => mutate()} />}
      {categorias && pode("despesas.categorias") && <Categorias categorias={categorias} aoMudar={atualizar} />}

      {aberta && categorias && (
        <FormDespesa
          despesa={aberta === "nova" ? undefined : aberta}
          categorias={categorias}
          mesPadrao={mes}
          aoFechar={() => setAberta(null)}
          aoSalvar={atualizar}
        />
      )}
    </>
  );
}

export default function Pagina() {
  return (
    <Exigir permissao="despesas.ver">
      <Conteudo />
    </Exigir>
  );
}
