"use client";

import Link from "next/link";
import useSWR from "swr";
import { usePode } from "@/components/Sessao";
import { Aviso, Carregando, Cartao, Etiqueta } from "@/components/ui";
import { LINK_CANTO, TITULO_SECAO } from "./visual";
import { buscar, mensagemDe } from "@/lib/api";
import { CAMPOS_META, pct, realizadoDe } from "@/lib/gestao";
import { mesLongo, moeda } from "@/lib/formato";
import type { Meta, MetasDoMes, MinhaMeta as MinhaMetaTipo } from "@/lib/tipos";

/** Quanto do mês já passou (0 a 1): a marca do "ritmo esperado" nas barras. */
export function ritmo(diasPassados: number, diasNoMes: number): number {
  return diasNoMes ? diasPassados / diasNoMes : 0;
}

function texto(valor: number, dinheiro: boolean): string {
  return dinheiro ? moeda(valor) : String(valor);
}

/** Barra de progresso de uma meta, com a marca de onde deveria estar hoje (ritmo do mês). */
function Barra({ percentual, esperado, escuro }: { percentual: number; esperado: number; escuro?: boolean }) {
  const largura = Math.min(percentual, 100);
  return (
    <div className={`relative h-2.5 overflow-hidden rounded-full ${escuro ? "bg-white/15" : "bg-gelo"}`}>
      <i
        className={`absolute inset-y-0 left-0 block rounded-full ${
          percentual >= 100 ? "bg-verde" : escuro ? "bg-amarelo" : "bg-azul"
        }`}
        style={{ width: `${largura}%` }}
      />
      {esperado > 0 && esperado < 1 && (
        <i
          aria-hidden
          className={`absolute inset-y-0 block w-0.5 ${escuro ? "bg-white" : "bg-tinta/60"}`}
          style={{ left: `${esperado * 100}%` }}
        />
      )}
    </div>
  );
}

/** As linhas de uma meta: "Veículos — 2 de 4 — 50%", com a barra. */
export function ProgressoMeta({
  meta,
  esperado,
  escuro,
}: {
  meta: Meta;
  /** fração do mês já passada (0 a 1) */
  esperado: number;
  escuro?: boolean;
}) {
  const campos = CAMPOS_META.filter((c) => meta[c.campo]);
  return (
    <ul className="space-y-3">
      {campos.map(({ campo, rotulo, dinheiro }) => {
        const alvo = Number(meta[campo]);
        const feito = realizadoDe(meta, campo);
        const percentual = Number(meta.percentuais[campo] ?? 0);
        const falta = Math.max(alvo - feito, 0);
        return (
          <li key={campo}>
            <div className="mb-1 flex flex-wrap items-baseline justify-between gap-x-3 text-sm">
              <span className="font-semibold">{rotulo}</span>
              <span className="num">
                <span className="font-semibold">{texto(feito, dinheiro)}</span>
                <span className={escuro ? "text-nevoa" : "text-suave"}> de {texto(alvo, dinheiro)}</span>
                <span className="ml-2 font-semibold">{pct(percentual)}</span>
              </span>
            </div>
            <Barra percentual={percentual} esperado={esperado} escuro={escuro} />
            {falta > 0 && (
              <p className={`num mt-1 text-xs ${escuro ? "text-nevoa" : "text-suave"}`}>
                Faltam {texto(dinheiro ? Math.round(falta * 100) / 100 : falta, dinheiro)}
                {!dinheiro && (falta === 1 ? " veículo" : " veículos")}
              </p>
            )}
          </li>
        );
      })}
    </ul>
  );
}

/** Legenda da marca de ritmo, para ficar uma vez só embaixo das barras. */
export function LegendaRitmo({ diasPassados, diasNoMes, escuro }: { diasPassados: number; diasNoMes: number; escuro?: boolean }) {
  if (diasPassados <= 0 || diasPassados >= diasNoMes) return null;
  return (
    <p className={`mt-3 text-xs ${escuro ? "text-nevoa" : "text-suave"}`}>
      A marca na barra é onde a meta estaria no ritmo do mês ({diasPassados} de {diasNoMes} dias).
    </p>
  );
}

/** Painel: progresso das metas de todos os vendedores no mês (dono e gerente). */
export function MetasDoPainel() {
  const pode = usePode();
  const { data: m, error } = useSWR<MetasDoMes>("/metas", buscar, { refreshInterval: 60_000 });
  return (
    <Cartao className="pad-cartao">
      <div className="mb-5 flex items-start justify-between gap-3">
        <h2 className={TITULO_SECAO}>Metas do mês</h2>
        <Link href="/metas" className={LINK_CANTO}>
          {pode("metas.definir") ? "Definir metas" : "Histórico"}
        </Link>
      </div>
      {error ? (
        <Aviso>{mensagemDe(error)}</Aviso>
      ) : !m ? (
        <Carregando />
      ) : m.metas.length === 0 ? (
        <p className="text-sm text-suave">
          Nenhuma meta definida para {mesLongo(m.mes)}.
          {m.pode_copiar && pode("metas.definir") && " Dá para copiar as do mês passado em Metas."}
        </p>
      ) : (
        <>
          <ul className="grid grid-cols-1 gap-x-10 gap-y-7 md:grid-cols-2">
            {m.metas.map((meta) => (
              <li key={meta.vendedor.id} className="min-w-0">
                <div className="mb-2 flex items-center justify-between gap-3">
                  <span className="min-w-0 truncate text-base font-semibold">{meta.vendedor.nome}</span>
                  {meta.batida ? <Etiqueta cor="verde">Meta batida</Etiqueta> : <span className="num text-sm text-suave">{pct(meta.percentual)}</span>}
                </div>
                <ProgressoMeta meta={meta} esperado={ritmo(m.dias_passados, m.dias_no_mes)} />
              </li>
            ))}
          </ul>
          <LegendaRitmo diasPassados={m.dias_passados} diasNoMes={m.dias_no_mes} />
          {m.sem_meta.length > 0 && (
            <p className="mt-2 text-xs text-suave">Sem meta: {m.sem_meta.map((p) => p.nome).join(", ")}.</p>
          )}
        </>
      )}
    </Cartao>
  );
}

/** Destaque da meta de quem está logado (tela inicial do vendedor). Sem meta, não aparece. */
export function MinhaMeta() {
  const { data: m } = useSWR<MinhaMetaTipo>("/metas/minha", buscar, { refreshInterval: 60_000 });
  if (!m?.meta) return null;
  const meta = m.meta;
  return (
    <section aria-label="Sua meta do mês" className="superficie-destaque fundo-escuro pad-cartao mb-4 lg:mb-6">
      <div className="mb-5 flex items-start justify-between gap-3">
        <div className="min-w-0">
          <p className="sobre text-amarelo">Sua meta de {mesLongo(m.mes)}</p>
          <p className="titulo-display mt-2 text-[40px] leading-none sm:text-5xl">
            {meta.batida ? "Meta batida!" : pct(meta.percentual)}
          </p>
        </div>
        <Link
          href="/metas"
          className="-mr-3 -mt-2 inline-flex min-h-11 shrink-0 items-center rounded-full px-3 text-sm font-medium text-amarelo transition-colors hover:bg-white/10 lg:min-h-9"
        >
          Histórico
        </Link>
      </div>
      <ProgressoMeta meta={meta} esperado={ritmo(m.dias_passados, m.dias_no_mes)} escuro />
      <LegendaRitmo diasPassados={m.dias_passados} diasNoMes={m.dias_no_mes} escuro />
    </section>
  );
}
