"use client";

import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { Suspense, useEffect, useState } from "react";
import useSWR from "swr";
import { Atraso, BotaoWhats, LinhaAviso } from "@/components/interessados/Retornos";
import { FormInteressado } from "@/components/interessados/FormInteressado";
import { Exigir, useEu, usePode } from "@/components/Sessao";
import { Aviso, Botao, Carregando, Etiqueta, Modal, Selecao, Titulo, Vazio } from "@/components/ui";
import { buscar, mensagemDe } from "@/lib/api";
import { data, telefone } from "@/lib/formato";
import { COR_SITUACAO_INTERESSADO, ORIGEM, SITUACAO_INTERESSADO, retornoRelativo } from "@/lib/relacionamento";
import type { InteressadoResumo, InteressadosLista, PessoaRef, Retornos } from "@/lib/tipos";

type Filtro = "ativos" | "retorno" | "novo" | "em_contato" | "negociando" | "comprou" | "desistiu" | "todos";

const FILTROS: { valor: Filtro; rotulo: string }[] = [
  { valor: "ativos", rotulo: "Em aberto" },
  { valor: "retorno", rotulo: "Retornar hoje" },
  { valor: "novo", rotulo: "Novos" },
  { valor: "em_contato", rotulo: "Em contato" },
  { valor: "negociando", rotulo: "Negociando" },
  { valor: "comprou", rotulo: "Compraram" },
  { valor: "desistiu", rotulo: "Desistiram" },
  { valor: "todos", rotulo: "Todos" },
];

function Chip({ ativo, children, onClick }: { ativo: boolean; children: React.ReactNode; onClick: () => void }) {
  return (
    <button
      type="button"
      aria-pressed={ativo}
      onClick={onClick}
      className={`min-h-9 whitespace-nowrap rounded-full border px-4 text-sm font-semibold transition-colors ${
        ativo ? "border-azul bg-azul text-white" : "border-borda bg-white text-tinta hover:border-azul"
      }`}
    >
      {children}
    </button>
  );
}

function CartaoInteressado({ i }: { i: InteressadoResumo }) {
  const retorno = retornoRelativo(i.proximo_contato);
  return (
    <li className="flex flex-col gap-3 rounded-2xl border border-borda bg-white p-4 sm:flex-row sm:items-center">
      <Link href={`/interessados/${i.id}`} className="group min-w-0 flex-1">
        <span className="flex flex-wrap items-center gap-2">
          <b className="truncate text-[15px] group-hover:text-azul">{i.nome}</b>
          <Etiqueta cor={COR_SITUACAO_INTERESSADO[i.situacao]}>{SITUACAO_INTERESSADO[i.situacao]}</Etiqueta>
          {i.avisos_pendentes > 0 && (
            <Etiqueta cor="verde">
              {i.avisos_pendentes === 1 ? "Chegou 1 que combina" : `Chegaram ${i.avisos_pendentes} que combinam`}
            </Etiqueta>
          )}
        </span>
        <span className="mt-1 line-clamp-2 text-sm">
          {i.resumo || <span className="text-suave">{i.observacao || "Sem interesse anotado"}</span>}
        </span>
        <span className="mt-1 flex flex-wrap items-center gap-x-2 gap-y-1 text-xs text-suave">
          <span className="num">{telefone(i.telefone)}</span>
          <span aria-hidden>·</span>
          <span>{ORIGEM[i.origem]}</span>
          <span aria-hidden>·</span>
          <span>{i.responsavel ? i.responsavel.nome : "Sem responsável"}</span>
          {retorno && (
            <>
              <span aria-hidden>·</span>
              {i.dias_atraso !== null ? (
                <Atraso dias={i.dias_atraso} />
              ) : (
                <span>
                  Retorno {retorno} ({data(i.proximo_contato)})
                </span>
              )}
            </>
          )}
        </span>
      </Link>
      <BotaoWhats href={i.link_whatsapp} className="self-start sm:self-auto" />
    </li>
  );
}

function Lista() {
  const pode = usePode();
  const eu = useEu();
  const router = useRouter();
  const params = useSearchParams();
  const [filtro, setFiltro] = useState<Filtro>(params.get("retorno") ? "retorno" : "ativos");
  const [responsavel, setResponsavel] = useState(params.get("responsavel") ?? "");
  const [texto, setTexto] = useState("");
  const [busca, setBusca] = useState("");
  const [novo, setNovo] = useState(false);
  const gerir = pode("interessados.gerir");

  useEffect(() => {
    const t = setTimeout(() => setBusca(texto.trim()), 300);
    return () => clearTimeout(t);
  }, [texto]);

  const consulta = new URLSearchParams();
  if (filtro === "retorno") consulta.set("retorno", "true");
  else consulta.set("situacao", filtro);
  if (responsavel) consulta.set("responsavel", responsavel);
  if (busca) consulta.set("busca", busca);
  const { data: lista, error, mutate } = useSWR<InteressadosLista>(`/interessados?${consulta}`, buscar, {
    keepPreviousData: true,
  });
  const { data: retornos, mutate: recarregarAvisos } = useSWR<Retornos>("/interessados/retornos", buscar);
  const { data: equipe } = useSWR<PessoaRef[]>(gerir ? "/interessados/responsaveis" : null, buscar);

  const opcoesResponsavel = [
    { valor: "", rotulo: gerir ? "Toda a equipe" : "Meus e sem responsável" },
    { valor: "meus", rotulo: "Só os meus" },
    { valor: "sem", rotulo: "Sem responsável" },
    ...(equipe ?? []).filter((p) => p.id !== eu.id).map((p) => ({ valor: p.id.toString(), rotulo: p.nome })),
  ];

  return (
    <>
      <Titulo
        sobre="Quem procurou a loja"
        acoes={<Botao onClick={() => setNovo(true)}>+ Novo interessado</Botao>}
      >
        Interessados
      </Titulo>

      {retornos && retornos.avisos.length > 0 && (
        <section aria-labelledby="titulo-avisos" className="mb-5 rounded-2xl border border-verde/30 bg-verde/5 p-4 sm:p-5">
          <h2 id="titulo-avisos" className="font-bold">
            Chegou o que procuravam ({retornos.avisos.length})
          </h2>
          <p className="text-sm text-suave">
            Abra a conversa com a mensagem pronta e marque “Já avisei”. Nada é enviado sozinho.
          </p>
          <ul className="divide-y divide-borda">
            {retornos.avisos.map((a) => (
              <LinhaAviso
                key={a.id}
                aviso={a}
                aoMudar={() => {
                  recarregarAvisos();
                  mutate();
                }}
              />
            ))}
          </ul>
        </section>
      )}

      <div className="mb-5 space-y-3">
        <div className="flex flex-col gap-3 sm:flex-row">
          <input
            type="search"
            value={texto}
            onChange={(e) => setTexto(e.target.value)}
            placeholder="Buscar por nome, WhatsApp, marca ou modelo…"
            aria-label="Buscar interessados"
            className="min-h-11 w-full flex-1 rounded-full border border-borda bg-white px-5 text-[15px] focus:border-azul focus:outline-none focus:ring-2 focus:ring-azul/20"
          />
          <Selecao
            rotulo="Responsável"
            valor={responsavel}
            aoMudar={setResponsavel}
            opcoes={opcoesResponsavel}
            className="sm:w-60 [&>span]:sr-only"
          />
        </div>
        <div className="-mx-4 flex gap-2 overflow-x-auto px-4 pb-1 sm:mx-0 sm:flex-wrap sm:px-0">
          {FILTROS.map((f) => (
            <Chip key={f.valor} ativo={filtro === f.valor} onClick={() => setFiltro(f.valor)}>
              {f.rotulo}
            </Chip>
          ))}
        </div>
      </div>

      {error && <Aviso>{mensagemDe(error)}</Aviso>}
      {!lista && !error && <Carregando />}
      {lista && lista.interessados.length === 0 && (
        <Vazio>
          {busca || responsavel || filtro !== "ativos"
            ? "Nenhum interessado com esses filtros."
            : "Nenhum interessado em aberto. Cadastre quem procurar a loja e o sistema avisa quando chegar o que a pessoa quer."}
        </Vazio>
      )}
      {lista && lista.interessados.length > 0 && (
        <>
          <p className="mb-3 text-sm text-suave">
            {lista.total} {lista.total === 1 ? "interessado" : "interessados"}
            {lista.total > lista.interessados.length && ` · mostrando ${lista.interessados.length}`}
          </p>
          <ul className="space-y-3">
            {lista.interessados.map((i) => (
              <CartaoInteressado key={i.id} i={i} />
            ))}
          </ul>
        </>
      )}

      {novo && (
        <Modal titulo="Novo interessado" aoFechar={() => setNovo(false)} largo>
          <FormInteressado
            aoCancelar={() => setNovo(false)}
            aoSalvar={(i) => {
              setNovo(false);
              mutate();
              router.push(`/interessados/${i.id}`);
            }}
          />
        </Modal>
      )}
    </>
  );
}

export default function Pagina() {
  return (
    <Exigir permissao="interessados.ver">
      <Suspense fallback={<Carregando />}>
        <Lista />
      </Suspense>
    </Exigir>
  );
}
