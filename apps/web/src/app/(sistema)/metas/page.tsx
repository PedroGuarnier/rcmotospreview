"use client";

import { useState } from "react";
import useSWR from "swr";
import { LegendaRitmo, MinhaMeta, ProgressoMeta, ritmo } from "@/components/gestao/Metas";
import { TITULO_SECAO } from "@/components/gestao/visual";
import { Exigir, useEu, usePode } from "@/components/Sessao";
import {
  Aviso,
  Botao,
  Campo,
  CampoValor,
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
import { CAMPOS_META, pct } from "@/lib/gestao";
import { mesAtual, mesCurto, mesLongo, mesVizinho, moeda, valorParaApi, valorParaCampo } from "@/lib/formato";
import type { HistoricoMetas, Meta, MetasDoMes, MinhaMeta as MinhaMetaTipo, PessoaRef } from "@/lib/tipos";

/** "4 veículos · R$ 70.000,00 · 3 motos · 1 carro" */
function resumoMeta(meta: Meta): string {
  const partes: string[] = [];
  if (meta.quantidade) partes.push(`${meta.quantidade} ${meta.quantidade === 1 ? "veículo" : "veículos"}`);
  if (meta.faturamento) partes.push(moeda(meta.faturamento));
  if (meta.quantidade_moto) partes.push(`${meta.quantidade_moto} ${meta.quantidade_moto === 1 ? "moto" : "motos"}`);
  if (meta.quantidade_carro)
    partes.push(`${meta.quantidade_carro} ${meta.quantidade_carro === 1 ? "carro" : "carros"}`);
  if (meta.faturamento_moto) partes.push(`${moeda(meta.faturamento_moto)} em motos`);
  if (meta.faturamento_carro) partes.push(`${moeda(meta.faturamento_carro)} em carros`);
  return partes.join(" · ");
}

function resumoRealizado(meta: Meta): string {
  const q = meta.realizado.quantidade;
  return `${q} ${q === 1 ? "veículo" : "veículos"} · ${moeda(meta.realizado.faturamento)}`;
}

type Valores = Record<(typeof CAMPOS_META)[number]["campo"], string>;

const VAZIO: Valores = {
  quantidade: "",
  faturamento: "",
  quantidade_moto: "",
  quantidade_carro: "",
  faturamento_moto: "",
  faturamento_carro: "",
};

/** Definir ou mudar a meta de um vendedor no mês. */
function FormMeta({
  mes,
  meta,
  livres,
  aoFechar,
  aoSalvar,
}: {
  mes: string;
  meta?: Meta;
  livres: PessoaRef[];
  aoFechar: () => void;
  aoSalvar: () => Promise<unknown>;
}) {
  const [vendedor, setVendedor] = useState(String(meta?.vendedor.id ?? livres[0]?.id ?? ""));
  const [valores, setValores] = useState<Valores>(() => {
    if (!meta) return VAZIO;
    const v = { ...VAZIO };
    for (const { campo, dinheiro } of CAMPOS_META) {
      const atual = meta[campo];
      v[campo] = atual === null ? "" : dinheiro ? valorParaCampo(atual) : String(atual);
    }
    return v;
  });
  const [separar, setSeparar] = useState(
    Boolean(meta && (meta.quantidade_moto || meta.quantidade_carro || meta.faturamento_moto || meta.faturamento_carro)),
  );
  const { ocupado, erro, executar } = useAcao();
  const mudar = (campo: keyof Valores) => (valor: string) => setValores((v) => ({ ...v, [campo]: valor }));

  function salvar(e: React.FormEvent) {
    e.preventDefault();
    const corpo: Record<string, string | number | null> = {};
    for (const { campo, dinheiro } of CAMPOS_META) {
      const porTipo = campo.endsWith("_moto") || campo.endsWith("_carro");
      const texto = porTipo && !separar ? "" : valores[campo].trim();
      corpo[campo] = !texto ? null : dinheiro ? valorParaApi(texto) : Number(texto);
    }
    executar(async () => {
      await api(`/metas/${vendedor}/${mes}`, { metodo: "PUT", corpo });
      await aoSalvar();
      aoFechar();
    });
  }

  const quantidade = (campo: keyof Valores, rotulo: string) => (
    <Campo
      rotulo={rotulo}
      type="number"
      inputMode="numeric"
      min={0}
      max={9999}
      value={valores[campo]}
      onChange={(e) => mudar(campo)(e.target.value)}
    />
  );

  return (
    <Modal titulo={meta ? `Meta de ${meta.vendedor.nome}` : "Definir meta"} aoFechar={aoFechar}>
      <form onSubmit={salvar} className="space-y-4">
        <p className="text-sm text-suave">
          {mesLongo(mes).replace(/^./, (l) => l.toUpperCase())}. Preencha o que quiser acompanhar: quantidade
          de veículos, faturamento ou os dois.
        </p>
        {!meta && (
          <Selecao
            rotulo="Vendedor"
            valor={vendedor}
            aoMudar={setVendedor}
            opcoes={livres.map((p) => ({ valor: String(p.id), rotulo: p.nome }))}
          />
        )}
        <div className="grid gap-3 sm:grid-cols-2">
          {quantidade("quantidade", "Veículos vendidos")}
          <CampoValor rotulo="Faturamento" valor={valores.faturamento} aoMudar={mudar("faturamento")} />
        </div>
        <label className="flex min-h-11 items-center gap-2.5 text-sm font-semibold">
          <input
            type="checkbox"
            checked={separar}
            onChange={(e) => setSeparar(e.target.checked)}
            className="size-4 accent-azul"
          />
          Separar por moto e carro
        </label>
        {separar && (
          <div className="grid gap-3 sm:grid-cols-2">
            {quantidade("quantidade_moto", "Motos")}
            {quantidade("quantidade_carro", "Carros")}
            <CampoValor rotulo="Faturamento em motos" valor={valores.faturamento_moto} aoMudar={mudar("faturamento_moto")} />
            <CampoValor
              rotulo="Faturamento em carros"
              valor={valores.faturamento_carro}
              aoMudar={mudar("faturamento_carro")}
            />
          </div>
        )}
        <Aviso>{erro}</Aviso>
        <div className="flex flex-col-reverse gap-2 pt-2 sm:flex-row sm:justify-end">
          <Botao tom="neutro" onClick={aoFechar}>
            Cancelar
          </Botao>
          <Botao type="submit" ocupado={ocupado} disabled={!vendedor}>
            Salvar meta
          </Botao>
        </div>
      </form>
    </Modal>
  );
}

/** Metas e resultado dos últimos 12 meses de um vendedor. */
function Historico({ vendedorId }: { vendedorId?: number }) {
  const chave = vendedorId ? `/metas/historico?vendedor_id=${vendedorId}` : "/metas/historico";
  const { data: h, error } = useSWR<HistoricoMetas>(chave, buscar);
  if (error) return <Aviso>{mensagemDe(error)}</Aviso>;
  if (!h) return <Carregando />;
  if (h.meses.length === 0) return <p className="text-sm text-suave">Nenhuma meta nos últimos 12 meses.</p>;
  const atual = mesAtual();
  return (
    <ul className="lista-pontilhada text-sm">
      {h.meses.map((m) => (
        <li key={m.mes} className="grid gap-x-4 gap-y-1 py-3.5 sm:grid-cols-[6rem_1fr_auto] sm:items-center">
          <span className="num font-semibold">{mesCurto(m.mes)}</span>
          <span className="min-w-0">
            <span className="block">
              <span className="text-suave">Meta:</span> {resumoMeta(m)}
            </span>
            <span className="num block">
              <span className="text-suave">Feito:</span> {resumoRealizado(m)}
            </span>
          </span>
          <span className="flex items-center gap-2 sm:justify-end">
            <span className="num font-semibold">{pct(m.percentual)}</span>
            {m.batida ? (
              <Etiqueta cor="verde">Batida</Etiqueta>
            ) : m.mes === atual ? (
              <Etiqueta cor="azul">Em andamento</Etiqueta>
            ) : m.mes > atual ? (
              <Etiqueta cor="cinza">A começar</Etiqueta>
            ) : (
              <Etiqueta cor="laranja">Não batida</Etiqueta>
            )}
          </span>
        </li>
      ))}
    </ul>
  );
}

function Equipe() {
  const pode = usePode();
  const definir = pode("metas.definir");
  const [mes, setMes] = useState(mesAtual());
  const { data: m, error, mutate } = useSWR<MetasDoMes>(`/metas?mes=${mes}`, buscar, { keepPreviousData: true });
  const [editando, setEditando] = useState<Meta | "nova" | null>(null);
  const [historicoDe, setHistoricoDe] = useState("");
  const { ocupado, erro, executar } = useAcao();

  const livres = m ? [...m.sem_meta, ...m.outros_sem_meta] : [];
  const pessoas = m ? [...m.metas.map((x) => x.vendedor), ...livres] : [];
  const escolhido = historicoDe || String(pessoas[0]?.id ?? "");

  return (
    <>
      <Titulo
        sobre="Vendedores"
        acoes={
          definir && (
            <Botao onClick={() => setEditando("nova")} disabled={!m || livres.length === 0}>
              + Definir meta
            </Botao>
          )
        }
      >
        Metas
      </Titulo>

      <div className="mb-4 flex flex-wrap items-center justify-between gap-3 lg:mb-6">
        <SeletorMes
          rotulo={mesLongo(mes)}
          aoAnterior={() => setMes(mesVizinho(mes, -1))}
          aoProximo={() => setMes(mesVizinho(mes, 1))}
          podeAvancar={mes < mesVizinho(mesAtual(), 1)}
        />
        {definir && m?.pode_copiar && (
          <Botao
            tom="neutro"
            ocupado={ocupado}
            onClick={() =>
              executar(async () => {
                await mutate(await api<MetasDoMes>("/metas/copiar", { corpo: { mes } }), { revalidate: false });
              })
            }
          >
            Copiar do mês anterior
          </Botao>
        )}
      </div>
      <div className="mb-4 empty:hidden">
        <Aviso>{erro}</Aviso>
      </div>

      {error && <Aviso>{mensagemDe(error)}</Aviso>}
      {!m && !error && <Carregando />}
      {m && m.metas.length === 0 && (
        <Vazio>
          Nenhuma meta para {mesLongo(m.mes)}.
          {definir && " Use “Definir meta” ou copie as do mês anterior."}
        </Vazio>
      )}
      {m && m.metas.length > 0 && (
        <>
          <div className="grid gap-4 md:grid-cols-2 lg:gap-6">
            {m.metas.map((meta) => (
              <Cartao key={meta.vendedor.id} className="pad-cartao min-w-0">
                <div className="mb-5 flex items-start justify-between gap-3">
                  <div className="min-w-0">
                    <h2 className="truncate text-xl font-semibold">{meta.vendedor.nome}</h2>
                    <p className="num mt-0.5 text-xs text-suave">{resumoRealizado(meta)} no mês</p>
                  </div>
                  {meta.batida ? (
                    <Etiqueta cor="verde">Meta batida</Etiqueta>
                  ) : (
                    <span className="titulo-display text-[28px] leading-none">{pct(meta.percentual)}</span>
                  )}
                </div>
                <ProgressoMeta meta={meta} esperado={ritmo(m.dias_passados, m.dias_no_mes)} />
                {definir && (
                  <div className="divisor mt-5 flex flex-wrap gap-2 pt-4">
                    <Botao tom="neutro" pequeno onClick={() => setEditando(meta)}>
                      Mudar meta
                    </Botao>
                    <Botao
                      tom="perigo"
                      pequeno
                      disabled={ocupado}
                      onClick={() => {
                        if (!confirm(`Tirar a meta de ${meta.vendedor.nome} em ${mesLongo(m.mes)}?`)) return;
                        executar(async () => {
                          await api(`/metas/${meta.vendedor.id}/${m.mes}`, { metodo: "DELETE" });
                          await mutate();
                        });
                      }}
                    >
                      Tirar meta
                    </Botao>
                  </div>
                )}
              </Cartao>
            ))}
          </div>
          <LegendaRitmo diasPassados={m.dias_passados} diasNoMes={m.dias_no_mes} />
        </>
      )}
      {m && m.sem_meta.length > 0 && (
        <p className="mt-3 text-sm text-suave">Vendedores sem meta em {mesLongo(m.mes)}: {m.sem_meta.map((p) => p.nome).join(", ")}.</p>
      )}

      {pessoas.length > 0 && (
        <Cartao className="pad-cartao mt-6 lg:mt-8">
          <div className="mb-3 flex flex-wrap items-end justify-between gap-3">
            <h2 className={TITULO_SECAO}>Histórico</h2>
            <Selecao
              rotulo="Vendedor"
              className="w-full sm:w-64"
              valor={escolhido}
              aoMudar={setHistoricoDe}
              opcoes={pessoas.map((p) => ({ valor: String(p.id), rotulo: p.nome }))}
            />
          </div>
          {escolhido && <Historico vendedorId={Number(escolhido)} />}
        </Cartao>
      )}

      {editando && m && (
        <FormMeta
          mes={m.mes}
          meta={editando === "nova" ? undefined : editando}
          livres={livres}
          aoFechar={() => setEditando(null)}
          aoSalvar={() => mutate()}
        />
      )}
    </>
  );
}

/** O vendedor: a própria meta em destaque e o histórico dele. */
function Propria() {
  const eu = useEu();
  const { data: m } = useSWR<MinhaMetaTipo>("/metas/minha", buscar);
  return (
    <>
      <Titulo sobre={eu.nome}>Minha meta</Titulo>
      <MinhaMeta />
      {m && !m.meta && (
        <div className="mb-4 lg:mb-6">
          <Vazio>Nenhuma meta definida para {mesLongo(m.mes)}.</Vazio>
        </div>
      )}
      <Cartao className="pad-cartao">
        <h2 className={`mb-3 ${TITULO_SECAO}`}>Histórico</h2>
        <Historico />
      </Cartao>
    </>
  );
}

function Conteudo() {
  const pode = usePode();
  return pode("metas.ver_todas") ? <Equipe /> : <Propria />;
}

export default function Pagina() {
  return (
    <Exigir permissao={["metas.ver_todas", "vendas.acompanhar"]}>
      <Conteudo />
    </Exigir>
  );
}
