"use client";

import { useState } from "react";
import useSWR from "swr";
import { usePode } from "@/components/Sessao";
import { Aviso, Botao, Carregando, Cartao, Etiqueta, SeletorMes, Titulo, Vazio, useAcao } from "@/components/ui";
import { api, buscar, mensagemDe } from "@/lib/api";
import { STATUS_COMISSAO, data, mesAtual, mesLongo, mesVizinho, moeda, regraDescrita } from "@/lib/formato";
import type { RelatorioComissoes } from "@/lib/tipos";

export default function Comissoes() {
  const pode = usePode();
  const todas = pode("comissoes.ver_todas");
  const [mes, setMes] = useState(mesAtual());
  const { data: rel, error, mutate } = useSWR<RelatorioComissoes>(`/comissoes?mes=${mes}`, buscar, {
    keepPreviousData: true,
  });
  const { ocupado, erro, executar } = useAcao();

  const mudar = (id: number, acao: "pagar" | "desfazer-pagamento") =>
    executar(async () => {
      await api(`/comissoes/${id}/${acao}`, { metodo: "POST" });
      await mutate();
    });

  return (
    <>
      <Titulo
        sobre={todas ? "Relatório do mês" : "Suas comissões"}
        acoes={
          <SeletorMes
            rotulo={mesLongo(mes)}
            aoAnterior={() => setMes(mesVizinho(mes, -1))}
            aoProximo={() => setMes(mesVizinho(mes, 1))}
            podeAvancar={mes < mesAtual()}
          />
        }
      >
        Comissões
      </Titulo>

      {error && <Aviso>{mensagemDe(error)}</Aviso>}
      <Aviso>{erro}</Aviso>
      {!rel && !error && <Carregando />}
      {rel && rel.itens.length === 0 && <Vazio>Nenhuma comissão em {mesLongo(mes)}.</Vazio>}
      {rel && rel.itens.length > 0 && (
        <div className="space-y-4">
          <dl className="grid grid-cols-1 gap-3 min-[480px]:grid-cols-2 lg:max-w-3xl">
            <Cartao destaque className="px-6 py-5 sm:px-7 sm:py-6">
              <dt className="sobre text-amarelo">Total do mês</dt>
              <dd className="titulo-display num mt-1.5 whitespace-nowrap text-[28px] sm:text-[32px]">{moeda(rel.total)}</dd>
            </Cartao>
            <Cartao className="px-6 py-5 sm:px-7 sm:py-6">
              <dt className="sobre text-suave">{todas ? "A pagar" : "A receber"}</dt>
              <dd className="titulo-display num mt-1.5 whitespace-nowrap text-[28px] sm:text-[32px]">
                {moeda(rel.pendente)}
              </dd>
            </Cartao>
          </dl>

          {todas && (
            <Cartao className="pad-cartao">
              <h2 className="titulo-display mb-4 text-[26px] sm:text-[28px]">Por vendedor</h2>
              {/* Celular: lista (nome e vendas; embaixo comissão · pago · a pagar), sem rolagem lateral */}
              <ul className="lista-pontilhada divisor sm:hidden">
                {rel.por_vendedor.map((g) => (
                  <li key={g.vendedor.id} className="py-3.5">
                    <p className="flex items-baseline justify-between gap-3">
                      <span className="min-w-0 truncate font-semibold">{g.vendedor.nome}</span>
                      <span className="shrink-0 text-sm text-suave">
                        {g.vendas} {g.vendas === 1 ? "venda" : "vendas"}
                      </span>
                    </p>
                    <dl className="num mt-2 grid grid-cols-3 gap-2 text-sm">
                      <div>
                        <dt className="text-xs text-suave">Comissão</dt>
                        <dd className="font-semibold">{moeda(g.total)}</dd>
                      </div>
                      <div>
                        <dt className="text-xs text-suave">Pago</dt>
                        <dd>{moeda(g.pago)}</dd>
                      </div>
                      <div className="text-right">
                        <dt className="text-xs text-suave">A pagar</dt>
                        <dd>{moeda(g.pendente)}</dd>
                      </div>
                    </dl>
                  </li>
                ))}
              </ul>
              <div className="max-sm:hidden">
                <table className="num w-full text-left text-sm">
                  <thead className="text-xs uppercase tracking-wider text-suave">
                    <tr className="divisor-baixo">
                      <th className="pb-2.5 pr-3 font-semibold">Vendedor</th>
                      <th className="px-3 pb-2.5 text-right font-semibold">Vendas</th>
                      <th className="px-3 pb-2.5 text-right font-semibold">Comissão</th>
                      <th className="px-3 pb-2.5 text-right font-semibold">Pago</th>
                      <th className="pb-2.5 pl-3 text-right font-semibold">A pagar</th>
                    </tr>
                  </thead>
                  <tbody className="lista-pontilhada">
                    {rel.por_vendedor.map((g) => (
                      <tr key={g.vendedor.id}>
                        <td className="whitespace-nowrap py-3.5 pr-3">{g.vendedor.nome}</td>
                        <td className="px-3 py-3.5 text-right">{g.vendas}</td>
                        <td className="px-3 py-3.5 text-right font-semibold">{moeda(g.total)}</td>
                        <td className="px-3 py-3.5 text-right">{moeda(g.pago)}</td>
                        <td className="py-3.5 pl-3 text-right">{moeda(g.pendente)}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </Cartao>
          )}

          <Cartao className="lista-pontilhada px-2 py-2 sm:px-4 sm:py-3 lg:px-6">
            {rel.itens.map((c) => (
              <div key={c.id} className="flex flex-wrap items-center justify-between gap-x-4 gap-y-3 px-3 py-4 sm:px-4">
                <div className="min-w-0">
                  <p className="truncate font-semibold">{c.veiculo}</p>
                  <p className="mt-0.5 text-sm text-suave">
                    {data(c.data_venda)}
                    {todas && ` · ${c.vendedor.nome}`} · venda de {moeda(c.valor_venda)} ·{" "}
                    {regraDescrita(c.regra, c.regra_valor)}
                  </p>
                </div>
                <div className="flex items-center gap-3">
                  <Etiqueta cor={c.status === "paga" ? "verde" : "amarelo"}>{STATUS_COMISSAO[c.status]}</Etiqueta>
                  <b className="num font-semibold">{moeda(c.valor)}</b>
                  {pode("comissoes.pagar") &&
                    (c.status === "pendente" ? (
                      <Botao
                        tom="secundario"
                        pequeno
                        className="whitespace-nowrap"
                        disabled={ocupado}
                        onClick={() => mudar(c.id, "pagar")}
                      >
                        Marcar paga
                      </Botao>
                    ) : (
                      <Botao
                        tom="fantasma"
                        pequeno
                        className="whitespace-nowrap"
                        disabled={ocupado}
                        onClick={() => mudar(c.id, "desfazer-pagamento")}
                      >
                        Desfazer
                      </Botao>
                    ))}
                </div>
              </div>
            ))}
          </Cartao>
        </div>
      )}
    </>
  );
}
