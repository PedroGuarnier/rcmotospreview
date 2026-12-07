"use client";

import Link from "next/link";
import { useSearchParams } from "next/navigation";
import { Suspense, useState } from "react";
import useSWR from "swr";
import {
  ACERTO,
  FormAcertoComissao,
  FormPagarComissao,
  FormVendedorComissao,
  type VendaParaComissao,
} from "@/components/comissoes/Comissao";
import { Exigir, usePode } from "@/components/Sessao";
import {
  Aviso,
  Botao,
  Carregando,
  Cartao,
  Etiqueta,
  SeletorMes,
  Titulo,
  Vazio,
  useAcao,
} from "@/components/ui";
import { api, buscar, mensagemDe } from "@/lib/api";
import {
  STATUS_COMISSAO,
  data,
  mesAtual,
  mesLongo,
  mesVizinho,
  moeda,
  regraDescrita,
} from "@/lib/formato";
import type { Comissao, RelatorioComissoes } from "@/lib/tipos";

export default function Comissoes() {
  return (
    <Exigir permissao={["comissoes.ver_todas", "vendas.acompanhar"]}>
      <Suspense fallback={<Carregando />}>
        <PaginaComissoes />
      </Suspense>
    </Exigir>
  );
}

const MES_VALIDO = /^\d{4}-(0[1-9]|1[0-2])$/;

function PaginaComissoes() {
  const pode = usePode();
  const todas = pode("comissoes.ver_todas");
  const params = useSearchParams();
  // ?mes=AAAA-MM: o aviso do sino abre o mês da venda
  const [mes, setMes] = useState(() => {
    const pedido = params.get("mes");
    return pedido && MES_VALIDO.test(pedido) && pedido <= mesAtual()
      ? pedido
      : mesAtual();
  });
  const {
    data: rel,
    error,
    mutate,
  } = useSWR<RelatorioComissoes>(`/comissoes?mes=${mes}`, buscar, {
    keepPreviousData: true,
  });
  const { ocupado, erro, executar } = useAcao();
  const [ajustando, setAjustando] = useState<VendaParaComissao | null>(null);
  const [pagando, setPagando] = useState<Comissao | null>(null);
  const [acertando, setAcertando] = useState<Comissao | null>(null);
  const define = pode("comissoes.definir");
  const paga = pode("comissoes.pagar");

  const desfazer = (id: number) =>
    executar(async () => {
      await api(`/comissoes/${id}/desfazer-pagamento`, { metodo: "POST" });
      await mutate();
    });
  const desfazerAcerto = (id: number) =>
    executar(async () => {
      await api(`/comissoes/${id}/acerto`, { metodo: "DELETE" });
      await mutate();
    });
  const semComissao = rel?.vendas_sem_comissao ?? [];
  const pendentesAcerto = rel?.pendentes_acerto ?? [];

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
      {pendentesAcerto.length > 0 && (
        <Cartao className="pad-cartao mb-4 border-vermelho/40 bg-vermelho/5">
          <h2 className="titulo-display text-[22px] text-vermelho sm:text-[24px]">
            {pendentesAcerto.length === 1
              ? "Comissão paga de venda cancelada"
              : `${pendentesAcerto.length} comissões pagas de vendas canceladas`}
          </h2>
          <p className="mt-1 text-sm">
            {paga
              ? "O valor já saiu da loja. Registre o acerto: o vendedor devolveu, vai ser descontado da próxima ou a loja não vai cobrar."
              : "O valor já foi pago e a venda foi cancelada. A gerência vai combinar o acerto com você."}
          </p>
          <ul className="lista-pontilhada mt-3">
            {pendentesAcerto.map((c) => (
              <li
                key={c.id}
                className="flex flex-wrap items-center justify-between gap-x-4 gap-y-2 py-3"
              >
                <div className="min-w-0 text-sm">
                  <Link
                    href={`/estoque/${c.veiculo_id}`}
                    className="block truncate font-semibold hover:text-azul"
                  >
                    {c.veiculo}
                  </Link>
                  <p className="mt-0.5 text-suave">
                    <b className="num font-semibold text-tinta">
                      {moeda(c.valor)}
                    </b>
                    {todas && ` · ${c.vendedor.nome}`}
                    {c.paga_em && ` · paga em ${data(c.paga_em.slice(0, 10))}`}
                    {c.cancelada_em &&
                      ` · venda cancelada em ${data(c.cancelada_em.slice(0, 10))}`}
                  </p>
                </div>
                {paga && (
                  <Botao
                    tom="perigo"
                    pequeno
                    className="whitespace-nowrap"
                    onClick={() => setAcertando(c)}
                  >
                    Registrar acerto
                  </Botao>
                )}
              </li>
            ))}
          </ul>
        </Cartao>
      )}
      {!rel && !error && <Carregando />}
      {rel && rel.itens.length === 0 && semComissao.length === 0 && (
        <Vazio>Nenhuma comissão em {mesLongo(mes)}.</Vazio>
      )}
      {rel && rel.itens.length > 0 && (
        <div className="space-y-4">
          <dl className="grid grid-cols-1 gap-3 min-[480px]:grid-cols-2 lg:max-w-3xl">
            <Cartao destaque className="px-6 py-5 sm:px-7 sm:py-6">
              <dt className="sobre text-amarelo">Total do mês</dt>
              <dd className="titulo-display num mt-1.5 whitespace-nowrap text-[28px] sm:text-[32px]">
                {moeda(rel.total)}
              </dd>
            </Cartao>
            <Cartao className="px-6 py-5 sm:px-7 sm:py-6">
              <dt className="sobre text-suave">
                {todas ? "A pagar" : "A receber"}
              </dt>
              <dd className="titulo-display num mt-1.5 whitespace-nowrap text-[28px] sm:text-[32px]">
                {moeda(rel.pendente)}
              </dd>
            </Cartao>
          </dl>

          {todas && (
            <Cartao className="pad-cartao">
              <h2 className="titulo-display mb-4 text-[26px] sm:text-[28px]">
                Por vendedor
              </h2>
              {/* Celular: lista (nome e vendas; embaixo comissão · pago · a pagar), sem rolagem lateral */}
              <ul className="lista-pontilhada divisor sm:hidden">
                {rel.por_vendedor.map((g) => (
                  <li key={g.vendedor.id} className="py-3.5">
                    <p className="flex items-baseline justify-between gap-3">
                      <span className="min-w-0 truncate font-semibold">
                        {g.vendedor.nome}
                      </span>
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
                      <th className="px-3 pb-2.5 text-right font-semibold">
                        Vendas
                      </th>
                      <th className="px-3 pb-2.5 text-right font-semibold">
                        Comissão
                      </th>
                      <th className="px-3 pb-2.5 text-right font-semibold">
                        Pago
                      </th>
                      <th className="pb-2.5 pl-3 text-right font-semibold">
                        A pagar
                      </th>
                    </tr>
                  </thead>
                  <tbody className="lista-pontilhada">
                    {rel.por_vendedor.map((g) => (
                      <tr key={g.vendedor.id}>
                        <td className="whitespace-nowrap py-3.5 pr-3">
                          {g.vendedor.nome}
                        </td>
                        <td className="px-3 py-3.5 text-right">{g.vendas}</td>
                        <td className="px-3 py-3.5 text-right font-semibold">
                          {moeda(g.total)}
                        </td>
                        <td className="px-3 py-3.5 text-right">
                          {moeda(g.pago)}
                        </td>
                        <td className="py-3.5 pl-3 text-right">
                          {moeda(g.pendente)}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </Cartao>
          )}

          <Cartao className="lista-pontilhada px-2 py-2 sm:px-4 sm:py-3 lg:px-6">
            {rel.itens.map((c) => (
              <div
                key={c.id}
                className="flex flex-wrap items-center justify-between gap-x-4 gap-y-3 px-3 py-4 sm:px-4"
              >
                <div className="min-w-0">
                  <Link
                    href={`/estoque/${c.veiculo_id}`}
                    className="block truncate font-semibold hover:text-azul"
                  >
                    {c.veiculo}
                  </Link>
                  <p className="mt-0.5 text-sm text-suave">
                    {data(c.data_venda)}
                    {todas && ` · ${c.vendedor.nome}`} · venda de{" "}
                    {moeda(c.valor_venda)} ·{" "}
                    {regraDescrita(c.regra, c.regra_valor)}
                  </p>
                  {c.venda_cancelada && (
                    <p className="mt-1 flex flex-wrap items-center gap-1.5 text-sm text-suave">
                      <Etiqueta cor="vermelho">Venda cancelada</Etiqueta>
                      {c.cancelada_em && (
                        <span>em {data(c.cancelada_em.slice(0, 10))}</span>
                      )}
                      {c.motivo_cancelamento && (
                        <span className="min-w-0 truncate">
                          · {c.motivo_cancelamento}
                        </span>
                      )}
                    </p>
                  )}
                  {c.acerto_forma && (
                    <p className="mt-1 text-sm">
                      Acerto:{" "}
                      <b className="font-semibold">
                        {ACERTO[c.acerto_forma].curto}
                      </b>
                      {c.acerto_obs && (
                        <span className="text-suave"> · {c.acerto_obs}</span>
                      )}
                      {c.acerto_por && c.acerto_em && (
                        <span className="text-suave">
                          {" "}
                          · {c.acerto_por.nome},{" "}
                          {data(c.acerto_em.slice(0, 10))}
                        </span>
                      )}
                    </p>
                  )}
                </div>
                <div className="flex flex-wrap items-center gap-3">
                  {c.precisa_acerto ? (
                    <Etiqueta cor="vermelho">Paga · acerto pendente</Etiqueta>
                  ) : (
                    <Etiqueta
                      cor={
                        c.status === "paga"
                          ? "verde"
                          : c.status === "cancelada"
                            ? "cinza"
                            : "amarelo"
                      }
                    >
                      {c.status === "paga" && c.paga_em
                        ? `Paga em ${data(c.paga_em.slice(0, 10))}`
                        : STATUS_COMISSAO[c.status]}
                    </Etiqueta>
                  )}
                  <b
                    className={`num font-semibold ${c.status === "cancelada" || c.acerto_forma === "devolvida" ? "text-suave line-through" : ""}`}
                  >
                    {moeda(c.valor)}
                  </b>
                  {define && c.status === "pendente" && (
                    <Botao
                      tom="neutro"
                      pequeno
                      className="whitespace-nowrap"
                      onClick={() =>
                        setAjustando({
                          id: c.venda_id,
                          valor: c.valor_venda,
                          lucro: c.lucro,
                          vendedor: c.vendedor,
                          comissao: {
                            regra: c.regra,
                            regra_valor: c.regra_valor,
                          },
                          veiculo: c.veiculo,
                        })
                      }
                    >
                      Ajustar
                    </Botao>
                  )}
                  {paga && c.status === "pendente" && (
                    <Botao
                      tom="secundario"
                      pequeno
                      className="whitespace-nowrap"
                      onClick={() => setPagando(c)}
                    >
                      Marcar paga
                    </Botao>
                  )}
                  {paga && c.precisa_acerto && (
                    <Botao
                      tom="perigo"
                      pequeno
                      className="whitespace-nowrap"
                      onClick={() => setAcertando(c)}
                    >
                      Registrar acerto
                    </Botao>
                  )}
                  {paga && c.acerto_forma && (
                    <>
                      <Botao
                        tom="neutro"
                        pequeno
                        className="whitespace-nowrap"
                        onClick={() => setAcertando(c)}
                      >
                        Alterar acerto
                      </Botao>
                      <Botao
                        tom="fantasma"
                        pequeno
                        className="whitespace-nowrap"
                        disabled={ocupado}
                        onClick={() => desfazerAcerto(c.id)}
                      >
                        Desfazer acerto
                      </Botao>
                    </>
                  )}
                  {paga && c.status === "paga" && !c.acerto_forma && (
                    <Botao
                      tom="fantasma"
                      pequeno
                      className="whitespace-nowrap"
                      disabled={ocupado}
                      onClick={() => desfazer(c.id)}
                    >
                      Desfazer pagamento
                    </Botao>
                  )}
                </div>
              </div>
            ))}
          </Cartao>
        </div>
      )}

      {semComissao.length > 0 && (
        <Cartao className="pad-cartao mt-4">
          <h2 className="titulo-display text-[26px] sm:text-[28px]">
            Vendas sem comissão
          </h2>
          <p className="mt-1 text-sm text-suave">
            Vendas de {mesLongo(mes)} que ficaram sem comissão (o vendedor não
            tem regra em Equipe, ou a comissão foi tirada). Defina aqui, se
            tiver.
          </p>
          <ul className="lista-pontilhada mt-3">
            {semComissao.map((s) => (
              <li
                key={s.venda_id}
                className="flex flex-wrap items-center justify-between gap-x-4 gap-y-2 py-3.5"
              >
                <div className="min-w-0">
                  <Link
                    href={`/estoque/${s.veiculo_id}`}
                    className="block truncate font-semibold hover:text-azul"
                  >
                    {s.veiculo}
                  </Link>
                  <p className="mt-0.5 text-sm text-suave">
                    {data(s.data_venda)} · {s.vendedor.nome} · venda de{" "}
                    {moeda(s.valor_venda)}
                  </p>
                </div>
                <Botao
                  tom="neutro"
                  pequeno
                  onClick={() =>
                    setAjustando({
                      id: s.venda_id,
                      valor: s.valor_venda,
                      lucro: s.lucro,
                      vendedor: s.vendedor,
                      comissao: null,
                      veiculo: s.veiculo,
                    })
                  }
                >
                  Definir comissão
                </Botao>
              </li>
            ))}
          </ul>
        </Cartao>
      )}

      {ajustando && (
        <FormVendedorComissao
          venda={ajustando}
          aoFechar={() => setAjustando(null)}
          aoSalvar={() => mutate()}
        />
      )}
      {acertando && (
        <FormAcertoComissao
          comissao={{
            id: acertando.id,
            valor: acertando.valor,
            vendedor: acertando.vendedor.nome,
            veiculo: acertando.veiculo,
            paga_em: acertando.paga_em,
            cancelada_em: acertando.cancelada_em,
            acerto_forma: acertando.acerto_forma,
            acerto_obs: acertando.acerto_obs,
          }}
          aoFechar={() => setAcertando(null)}
          aoSalvar={() => mutate()}
        />
      )}
      {pagando && (
        <FormPagarComissao
          comissao={{
            id: pagando.id,
            valor: pagando.valor,
            data_venda: pagando.data_venda,
            vendedor: pagando.vendedor.nome,
          }}
          aoFechar={() => setPagando(null)}
          aoSalvar={() => mutate()}
        />
      )}
    </>
  );
}
