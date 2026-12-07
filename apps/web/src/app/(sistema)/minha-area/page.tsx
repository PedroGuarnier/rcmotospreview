"use client";

import Link from "next/link";
import { useState } from "react";
import useSWR from "swr";
import { COR_GRAVIDADE_PESSOAL, ITEM_VEICULO, LinhaLancamento, quandoLancamento } from "@/components/minha-area/comum";
import { useBaseMinhaArea } from "@/components/minha-area/dados";
import { FormLancamento, FormRecorrentePessoal, FormVeiculoPessoal } from "@/components/minha-area/Formularios";
import { LINK_CANTO, Numero, TITULO_SECAO } from "@/components/gestao/visual";
import { Aviso, Botao, Carregando, Cartao, Etiqueta, SeletorMes, useAcao } from "@/components/ui";
import { api, buscar, mensagemDe } from "@/lib/api";
import { diferenca } from "@/lib/gestao";
import { hojeIso, mesAtual, mesCurto, mesLongo, mesVizinho, moeda } from "@/lib/formato";
import type { AlertaPessoal, LancamentoPessoal, ResumoPessoal, TipoPessoal } from "@/lib/tipos";

function rotuloAlerta(a: AlertaPessoal): string {
  const receita = a.lancamento.tipo === "receita";
  if (a.dias < 0) {
    const ha = `há ${-a.dias} ${a.dias === -1 ? "dia" : "dias"}`;
    return receita ? `Atrasada ${ha}` : `Venceu ${ha}`;
  }
  if (a.dias === 0) return "Vence hoje";
  return a.dias === 1 ? "Vence amanhã" : `Em ${a.dias} dias`;
}

function BoasVindas({ aoLancar, aoVeiculo, aoFixa }: { aoLancar: () => void; aoVeiculo: () => void; aoFixa: () => void }) {
  return (
    <Cartao destaque className="pad-cartao mb-4 lg:mb-6">
      <p className="sobre mb-2 text-amarelo">Bem-vindo à sua área</p>
      <h2 className="titulo-display text-[28px] sm:text-[34px]">Suas contas, fora da loja</h2>
      <p className="mt-3 max-w-2xl text-sm text-nevoa">
        Aqui você controla o que é seu e não tem relação com a RC Motos: contas da casa, salário, aluguel recebido, o seu
        carro. Nada daqui entra no painel, no relatório do contador nem no assistente, e nenhum dono da loja vê o que você
        lança. Dinheiro seu que vai para a loja continua em Aportes.
      </p>
      <div className="mt-5 flex flex-wrap gap-2">
        <Botao onClick={aoLancar}>Lançar uma conta</Botao>
        <Botao tom="neutro" onClick={aoFixa}>
          Conta de todo mês
        </Botao>
        <Botao tom="neutro" onClick={aoVeiculo}>
          Cadastrar meu veículo
        </Botao>
      </div>
    </Cartao>
  );
}

export default function ResumoMinhaArea() {
  const [mes, setMes] = useState(mesAtual());
  const { data: r, error, mutate } = useSWR<ResumoPessoal>(`/minha-area/resumo?mes=${mes}`, buscar, {
    keepPreviousData: true,
  });
  const { categorias, veiculos, atualizarTudo } = useBaseMinhaArea();
  const [aberto, setAberto] = useState<LancamentoPessoal | TipoPessoal | null>(null);
  const [fixa, setFixa] = useState(false);
  const [novoVeiculo, setNovoVeiculo] = useState(false);
  const { ocupado, erro, executar } = useAcao();

  function quitar(l: LancamentoPessoal) {
    executar(async () => {
      await api(`/minha-area/lancamentos/${l.id}`, { metodo: "PATCH", corpo: { data_pagamento: hojeIso() } });
      await atualizarTudo();
    });
  }

  const prontos = Boolean(categorias && veiculos);
  const nosAvisos = new Set(r?.alertas.itens.map((a) => a.lancamento.id));
  const proximos = (r?.proximos ?? []).filter((l) => !nosAvisos.has(l.id));
  return (
    <>
      <div className="mb-4 flex flex-wrap items-center justify-between gap-3 lg:mb-6">
        <SeletorMes
          rotulo={mesLongo(mes)}
          aoAnterior={() => setMes(mesVizinho(mes, -1))}
          aoProximo={() => setMes(mesVizinho(mes, 1))}
          podeAvancar={mes < mesVizinho(mesAtual(), 12)}
        />
        <div className="flex flex-wrap gap-2">
          <Botao disabled={!prontos} onClick={() => setAberto("despesa")}>
            + Despesa
          </Botao>
          <Botao tom="secundario" disabled={!prontos} onClick={() => setAberto("receita")}>
            + Receita
          </Botao>
        </div>
      </div>

      {error && <Aviso>{mensagemDe(error)}</Aviso>}
      {!r && !error && <Carregando />}
      {r && (
        <>
          {r.vazio && (
            <BoasVindas
              aoLancar={() => setAberto("despesa")}
              aoFixa={() => setFixa(true)}
              aoVeiculo={() => setNovoVeiculo(true)}
            />
          )}

          <div className="grid grid-cols-2 gap-3 sm:gap-4 lg:grid-cols-3">
            <Numero
              destaque
              largo
              rotulo="Saldo do mês"
              valor={moeda(r.totais.saldo_previsto)}
              detalhe={`Entradas − saídas de ${mesCurto(r.mes)} · realizado até agora: ${moeda(r.totais.saldo_realizado)}`}
            />
            <Numero
              rotulo="Entradas"
              valor={moeda(r.totais.entradas)}
              detalhe={
                Number(r.totais.a_receber) > 0
                  ? `${moeda(r.totais.recebido)} recebido · falta ${moeda(r.totais.a_receber)}`
                  : `vs ${mesCurto(mesVizinho(r.mes, -1))}: ${diferenca(r.totais.entradas, r.anterior.entradas)}`
              }
            />
            <Numero
              rotulo="Saídas"
              valor={moeda(r.totais.saidas)}
              detalhe={
                Number(r.totais.vencido) > 0
                  ? `${moeda(r.totais.vencido)} vencido · ${moeda(r.totais.a_pagar)} a pagar`
                  : Number(r.totais.a_pagar) > 0
                    ? `${moeda(r.totais.pago)} pago · ${moeda(r.totais.a_pagar)} a pagar`
                    : `vs ${mesCurto(mesVizinho(r.mes, -1))}: ${diferenca(r.totais.saidas, r.anterior.saidas)}`
              }
            />
          </div>

          {r.alertas.quantidade > 0 && (
            <Cartao className="pad-cartao mt-4 lg:mt-6">
              <div className="flex flex-wrap items-start justify-between gap-2 pb-2">
                <div>
                  <h2 className={TITULO_SECAO}>Avisos</h2>
                  <p className="mt-1 text-xs text-suave">
                    Contas vencidas ou vencendo (veículo: 15 dias antes; outras: 7 dias) e receitas atrasadas. Por
                    enquanto aqui no sistema; no WhatsApp quando a loja ligar.
                  </p>
                </div>
              </div>
              <ul className="lista-pontilhada">
                {r.alertas.itens.map((a) => (
                  <li key={a.lancamento.id} className="flex items-center gap-3 py-1.5">
                    <button
                      type="button"
                      onClick={() => setAberto(a.lancamento)}
                      className="-mx-3 min-w-0 flex-1 rounded-bloco px-3 py-2.5 text-left transition-colors hover:bg-gelo"
                    >
                      <Etiqueta cor={COR_GRAVIDADE_PESSOAL[a.gravidade]}>{rotuloAlerta(a)}</Etiqueta>
                      <span className="mt-1 block truncate font-semibold">
                        {a.lancamento.item_veiculo && a.lancamento.veiculo
                          ? `${ITEM_VEICULO[a.lancamento.item_veiculo]} · ${a.lancamento.veiculo.descricao}`
                          : a.lancamento.descricao}
                      </span>
                      <span className="block truncate text-sm text-suave">{quandoLancamento(a.lancamento)}</span>
                    </button>
                    <span className="flex shrink-0 flex-col items-end gap-1">
                      <b className="num">{moeda(a.lancamento.valor)}</b>
                      <Botao tom="neutro" pequeno disabled={ocupado} onClick={() => quitar(a.lancamento)}>
                        {a.lancamento.tipo === "receita" ? "Recebi" : "Paguei"}
                      </Botao>
                    </span>
                  </li>
                ))}
              </ul>
              <div className="mt-2 empty:hidden">
                <Aviso>{erro}</Aviso>
              </div>
            </Cartao>
          )}

          <div className="mt-4 grid gap-4 lg:mt-6 lg:grid-cols-3 lg:gap-6">
            <div className="min-w-0 space-y-4 lg:col-span-2 lg:space-y-6">
              <Cartao className="pad-cartao">
                <div className="flex flex-wrap items-baseline justify-between gap-x-4 gap-y-1">
                  <h2 className={TITULO_SECAO}>Próximos 30 dias</h2>
                  <Link href="/minha-area/lancamentos" className={LINK_CANTO}>
                    Ver lançamentos
                  </Link>
                </div>
                {r.alertas.quantidade > 0 && <p className="mt-1 text-xs text-suave">Fora o que já está nos avisos.</p>}
                {proximos.length === 0 ? (
                  <p className="mt-3 text-sm text-suave">
                    {r.alertas.quantidade > 0 ? "Mais nada" : "Nada"} para pagar ou receber nos próximos 30 dias.
                  </p>
                ) : (
                  <ul className="lista-pontilhada mt-2">
                    {proximos.map((l) => (
                      <LinhaLancamento key={l.id} l={l} ocupado={ocupado} aoAbrir={() => setAberto(l)} aoQuitar={() => quitar(l)} />
                    ))}
                  </ul>
                )}
              </Cartao>

              <Cartao className="pad-cartao">
                <h2 className={`mb-4 ${TITULO_SECAO}`}>Para onde foi o dinheiro</h2>
                {r.saidas_por_categoria.length === 0 ? (
                  <p className="text-sm text-suave">Nenhuma saída em {mesLongo(r.mes)}.</p>
                ) : (
                  <ul className="space-y-3 text-sm">
                    {(() => {
                      const maior = Math.max(...r.saidas_por_categoria.map((t) => Number(t.total)), 1);
                      const total = Number(r.totais.saidas) || 1;
                      return r.saidas_por_categoria.map((t) => (
                        <li key={t.categoria.id}>
                          <div className="mb-1 flex justify-between gap-3">
                            <span className="min-w-0 truncate">
                              {t.categoria.nome}{" "}
                              <span className="text-suave">· {Math.round((Number(t.total) / total) * 100)}%</span>
                            </span>
                            <b className="num shrink-0">{moeda(t.total)}</b>
                          </div>
                          <div className="h-2 overflow-hidden rounded-full bg-gelo">
                            <i className="block h-full rounded-full bg-azul" style={{ width: `${(Number(t.total) / maior) * 100}%` }} />
                          </div>
                        </li>
                      ));
                    })()}
                  </ul>
                )}
                {r.entradas_por_categoria.length > 0 && (
                  <>
                    <h3 className="sobre divisor mb-3 mt-6 pt-5 text-suave">De onde veio</h3>
                    <ul className="space-y-1.5 text-sm">
                      {r.entradas_por_categoria.map((t) => (
                        <li key={t.categoria.id} className="flex justify-between gap-3">
                          <span className="min-w-0 truncate">{t.categoria.nome}</span>
                          <b className="num shrink-0 text-verde">{moeda(t.total)}</b>
                        </li>
                      ))}
                    </ul>
                  </>
                )}
              </Cartao>
            </div>

            <div className="min-w-0 space-y-4 lg:space-y-6">
              <Cartao className="pad-cartao">
                <h2 className={`mb-1 ${TITULO_SECAO}`}>Mês a mês</h2>
                <p className="mb-4 flex gap-4 text-xs text-suave">
                  <span className="inline-flex items-center gap-1.5">
                    <i className="inline-block size-2.5 rounded-full bg-verde" /> entradas
                  </span>
                  <span className="inline-flex items-center gap-1.5">
                    <i className="inline-block size-2.5 rounded-full bg-azul" /> saídas
                  </span>
                </p>
                <ul className="num space-y-3 text-sm">
                  {(() => {
                    // começa no primeiro mês com lançamento (quem começou agora não vê meses zerados)
                    const primeiro = r.por_mes.findIndex((m) => Number(m.entradas) || Number(m.saidas));
                    const meses = r.por_mes.slice(primeiro < 0 ? r.por_mes.length - 1 : primeiro);
                    const topo = Math.max(...meses.flatMap((m) => [Number(m.entradas), Number(m.saidas)]), 1);
                    return meses.map((m) => (
                      <li key={m.mes} className="grid grid-cols-[3.25rem_1fr] items-center gap-x-2 gap-y-1">
                        <span className={`row-span-2 ${m.mes === r.mes ? "font-semibold" : "text-suave"}`}>{mesCurto(m.mes)}</span>
                        <span className="flex items-center gap-2" title={`Entradas: ${moeda(m.entradas)}`}>
                          <span className="h-2 flex-1 overflow-hidden rounded-full bg-gelo">
                            <i className="block h-full rounded-full bg-verde" style={{ width: `${(Number(m.entradas) / topo) * 100}%` }} />
                          </span>
                          <span className="w-24 shrink-0 text-right text-xs">{moeda(m.entradas)}</span>
                        </span>
                        <span className="flex items-center gap-2" title={`Saídas: ${moeda(m.saidas)}`}>
                          <span className="h-2 flex-1 overflow-hidden rounded-full bg-gelo">
                            <i className="block h-full rounded-full bg-azul" style={{ width: `${(Number(m.saidas) / topo) * 100}%` }} />
                          </span>
                          <span className="w-24 shrink-0 text-right text-xs">{moeda(m.saidas)}</span>
                        </span>
                      </li>
                    ));
                  })()}
                </ul>
              </Cartao>

              <Cartao className="pad-cartao">
                <div className="flex flex-wrap items-baseline justify-between gap-x-4 gap-y-1">
                  <h2 className={TITULO_SECAO}>Seus veículos</h2>
                  <button type="button" className={LINK_CANTO} onClick={() => setNovoVeiculo(true)}>
                    + Cadastrar
                  </button>
                </div>
                {r.veiculos.length === 0 ? (
                  <p className="mt-3 text-sm text-suave">
                    Cadastre seu carro ou moto para guardar IPVA, licenciamento, seguro e revisão, com aviso antes de vencer.
                  </p>
                ) : (
                  <ul className="lista-pontilhada mt-2">
                    {r.veiculos.map((v) => (
                      <li key={v.veiculo.id}>
                        <Link href={`/minha-area/veiculos/${v.veiculo.id}`} className="-mx-3 block rounded-bloco px-3 py-3 hover:bg-gelo">
                          <b className="block truncate">{v.veiculo.descricao}</b>
                          <span className="num block text-sm text-suave">{moeda(v.gasto_no_ano)} gastos no ano</span>
                          <span className="block truncate text-sm text-suave">
                            {v.proximo
                              ? `Próximo: ${v.proximo.item_veiculo ? ITEM_VEICULO[v.proximo.item_veiculo] : v.proximo.descricao} · ${quandoLancamento(v.proximo)}`
                              : "Nada pendente"}
                          </span>
                        </Link>
                      </li>
                    ))}
                  </ul>
                )}
              </Cartao>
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
      {fixa && categorias && veiculos && (
        <FormRecorrentePessoal categorias={categorias} veiculos={veiculos} aoFechar={() => setFixa(false)} aoSalvar={atualizarTudo} />
      )}
      {novoVeiculo && <FormVeiculoPessoal aoFechar={() => setNovoVeiculo(false)} aoSalvar={atualizarTudo} />}
    </>
  );
}
