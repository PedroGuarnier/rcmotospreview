"use client";

import Link from "next/link";
import { useSearchParams } from "next/navigation";
import { Suspense, useEffect, useRef, useState } from "react";
import useSWR, { useSWRConfig } from "swr";
import { PONTO, PendenciasLinha } from "@/components/linha/Pendencias";
import { Exigir, usePode } from "@/components/Sessao";
import { Aviso, Carregando, Etiqueta, Titulo } from "@/components/ui";
import { api, buscar, mensagemDe } from "@/lib/api";
import { COR_SITUACAO, SITUACAO, SITUACOES_ESTOQUE, moeda, placa } from "@/lib/formato";
import type { CartaoQuadro, Quadro, Situacao, TipoVeiculo } from "@/lib/tipos";

const ETAPAS_VENDIDO: Situacao[] = ["pos_venda", "concluido"];

function Chip({
  ativo,
  onClick,
  children,
}: {
  ativo: boolean;
  onClick: () => void;
  children: React.ReactNode;
}) {
  return (
    <button
      type="button"
      aria-pressed={ativo}
      onClick={onClick}
      className={`min-h-9 shrink-0 whitespace-nowrap rounded-full border px-3.5 text-sm font-semibold transition-colors ${
        ativo ? "border-azul bg-azul text-white" : "border-borda bg-white text-tinta hover:border-azul"
      }`}
    >
      {children}
    </button>
  );
}

/** Menu "Mover para…" do cartão: o mesmo no celular e no computador (no computador também
 * dá para arrastar). As regras são as da edição do veículo; o que não pode aparece com o motivo. */
function MenuMover({
  c,
  aoMover,
  ocupado,
}: {
  c: CartaoQuadro;
  aoMover: (c: CartaoQuadro, para: Situacao) => void;
  ocupado: boolean;
}) {
  const pode = usePode();
  const menu = useRef<HTMLDetailsElement>(null);
  const [aberto, setAberto] = useState(false);
  const destinos = (c.vendido ? ETAPAS_VENDIDO : SITUACOES_ESTOQUE).filter((s) => s !== c.situacao);

  // Fecha ao clicar fora ou com Esc.
  useEffect(() => {
    if (!aberto) return;
    const fechar = () => {
      if (menu.current) menu.current.open = false;
    };
    const clique = (e: MouseEvent) => !menu.current?.contains(e.target as Node) && fechar();
    const tecla = (e: KeyboardEvent) => e.key === "Escape" && fechar();
    document.addEventListener("mousedown", clique);
    document.addEventListener("keydown", tecla);
    return () => {
      document.removeEventListener("mousedown", clique);
      document.removeEventListener("keydown", tecla);
    };
  }, [aberto]);

  return (
    <details ref={menu} className="relative" onToggle={(e) => setAberto(e.currentTarget.open)}>
      <summary
        className={`inline-flex min-h-9 cursor-pointer list-none items-center gap-1 rounded-full border border-borda bg-white px-3 text-sm font-semibold hover:border-azul [&::-webkit-details-marker]:hidden ${
          ocupado ? "pointer-events-none opacity-50" : ""
        }`}
      >
        Mover <span aria-hidden>▾</span>
      </summary>
      <div className="absolute right-0 z-20 mt-1 w-64 rounded-2xl border border-borda bg-white p-1.5 shadow-xl">
        <p className="px-2.5 pb-1 pt-1.5 text-xs font-bold uppercase tracking-wider text-suave">Mover para</p>
        {destinos.map((s) => {
          const bloqueio = s === "a_venda" ? c.bloqueio_a_venda : null;
          return (
            <button
              key={s}
              type="button"
              disabled={!!bloqueio}
              onClick={() => {
                if (menu.current) menu.current.open = false;
                aoMover(c, s);
              }}
              className="block w-full rounded-xl px-2.5 py-2 text-left text-sm font-medium hover:bg-gelo disabled:cursor-not-allowed disabled:hover:bg-transparent"
            >
              <span className={bloqueio ? "text-suave" : ""}>{SITUACAO[s]}</span>
              {bloqueio && <span className="mt-0.5 block text-xs text-vermelho">{bloqueio}</span>}
            </button>
          );
        })}
        {c.situacao === "a_venda" && pode("vendas.registrar") && (
          <Link
            href={`/estoque/${c.id}`}
            className="block rounded-xl px-2.5 py-2 text-sm font-medium text-azul hover:bg-gelo"
          >
            Vendido: registrar a venda ›
          </Link>
        )}
      </div>
    </details>
  );
}

function Cartao({
  c,
  editar,
  ocupado,
  aoMover,
}: {
  c: CartaoQuadro;
  editar: boolean;
  ocupado: boolean;
  aoMover: (c: CartaoQuadro, para: Situacao) => void;
}) {
  const visiveis = c.pendencias.slice(0, 3);
  return (
    <article
      draggable={editar}
      onDragStart={(e) => {
        e.dataTransfer.setData("text/plain", String(c.id));
        e.dataTransfer.effectAllowed = "move";
      }}
      className={`rounded-2xl border bg-white p-3 shadow-sm ${
        c.parado ? "border-laranja/60 ring-2 ring-laranja/25" : "border-borda"
      } ${editar ? "lg:cursor-grab lg:active:cursor-grabbing" : ""}`}
    >
      <Link href={`/estoque/${c.id}`} className="group flex gap-3">
        <div className="h-14 w-[4.5rem] shrink-0 overflow-hidden rounded-lg bg-gelo">
          {c.foto_capa ? (
            // eslint-disable-next-line @next/next/no-img-element -- miniatura já otimizada pela API
            <img src={c.foto_capa} alt="" loading="lazy" className="size-full object-cover" draggable={false} />
          ) : (
            <span className="grid size-full place-items-center text-[10px] text-suave">Sem foto</span>
          )}
        </div>
        <div className="min-w-0">
          <h3 className="line-clamp-2 font-bold leading-snug group-hover:text-azul">
            {c.marca} {c.modelo}
          </h3>
          <p className="truncate text-xs text-suave">
            {[c.ano_modelo, placa(c.placa)].filter(Boolean).join(" · ")}
          </p>
          {c.preco_venda && !c.vendido && <p className="num text-sm font-semibold">{moeda(c.preco_venda)}</p>}
        </div>
      </Link>
      <div className="mt-2 flex flex-wrap items-center gap-1.5 text-xs">
        {c.parado ? (
          <Etiqueta cor="laranja">Parado há {c.dias_na_etapa} dias</Etiqueta>
        ) : (
          <span className="text-suave">
            {c.dias_na_etapa === 0 ? "entrou hoje" : `há ${c.dias_na_etapa} ${c.dias_na_etapa === 1 ? "dia" : "dias"}`}{" "}
            nesta etapa
          </span>
        )}
      </div>
      {visiveis.length > 0 && (
        <ul className="mt-2 space-y-1">
          {visiveis.map((p) => (
            <li key={`${p.tipo}-${p.titulo}`} className="flex items-start gap-1.5 text-xs leading-snug">
              <i aria-hidden className={`mt-1 size-2 shrink-0 rounded-full ${PONTO[p.gravidade]}`} />
              <span className={p.gravidade === "vermelho" ? "font-semibold text-vermelho" : ""}>{p.titulo}</span>
            </li>
          ))}
          {c.pendencias.length > visiveis.length && (
            <li className="pl-3.5 text-xs text-suave">
              + {c.pendencias.length - visiveis.length}{" "}
              {c.pendencias.length - visiveis.length === 1 ? "pendência" : "pendências"}
            </li>
          )}
        </ul>
      )}
      {editar && (
        <div className="mt-2.5 flex justify-end">
          <MenuMover c={c} aoMover={aoMover} ocupado={ocupado} />
        </div>
      )}
    </article>
  );
}

function Coluna({
  situacao,
  total,
  cartoes,
  editar,
  ocupado,
  aoMover,
  aoSoltar,
}: {
  situacao: Situacao;
  total: number;
  cartoes: CartaoQuadro[];
  editar: boolean;
  ocupado: boolean;
  aoMover: (c: CartaoQuadro, para: Situacao) => void;
  aoSoltar: (id: number, para: Situacao) => void;
}) {
  const [sobre, setSobre] = useState(false);
  return (
    <section
      aria-label={SITUACAO[situacao]}
      onDragOver={(e) => {
        if (!editar) return;
        e.preventDefault();
        setSobre(true);
      }}
      onDragLeave={() => setSobre(false)}
      onDrop={(e) => {
        e.preventDefault();
        setSobre(false);
        const id = Number(e.dataTransfer.getData("text/plain"));
        if (id) aoSoltar(id, situacao);
      }}
      className={`flex min-h-40 flex-col rounded-2xl p-2.5 transition-colors lg:w-64 lg:shrink-0 ${
        sobre ? "bg-azul/10 ring-2 ring-azul/40" : "bg-white/60"
      }`}
    >
      <header className="mb-2.5 hidden items-center justify-between px-1 lg:flex">
        <Etiqueta cor={COR_SITUACAO[situacao]}>{SITUACAO[situacao]}</Etiqueta>
        <span className="num text-sm font-bold text-suave">{total}</span>
      </header>
      {cartoes.length === 0 ? (
        <p className="px-1 py-6 text-center text-sm text-suave">Nenhum veículo.</p>
      ) : (
        <div className="space-y-2.5">
          {cartoes.map((c) => (
            <Cartao key={c.id} c={c} editar={editar} ocupado={ocupado} aoMover={aoMover} />
          ))}
        </div>
      )}
      {situacao === "concluido" && total > cartoes.length && (
        <p className="mt-2 px-1 text-xs text-suave">
          Mostrando os concluídos dos últimos 60 dias e os com pendência ({cartoes.length} de {total}).
        </p>
      )}
    </section>
  );
}

function Conteudo() {
  const pode = usePode();
  const editar = pode("estoque.editar");
  const params = useSearchParams();
  const [busca, setBusca] = useState("");
  const [tipo, setTipo] = useState<TipoVeiculo | "">("");
  const [soPendentes, setSoPendentes] = useState(params.get("pendentes") === "1");
  const [soParados, setSoParados] = useState(false);
  const [etapaCelular, setEtapaCelular] = useState<Situacao>("a_venda");
  const trilho = useRef<HTMLDivElement>(null);
  const [ocupado, setOcupado] = useState(false);
  const [erro, setErro] = useState("");
  const { mutate: mutar } = useSWRConfig();

  const consulta = new URLSearchParams();
  if (tipo) consulta.set("tipo", tipo);
  if (busca.trim()) consulta.set("busca", busca.trim());
  const chave = `/linha/quadro${consulta.size ? `?${consulta}` : ""}`;
  const { data: q, error, mutate } = useSWR<Quadro>(chave, buscar);

  // Celular: a etapa escolhida fica à vista no trilho de etapas (que rola de lado).
  const carregou = !!q;
  useEffect(() => {
    const escolhida = trilho.current?.querySelector<HTMLElement>("[aria-pressed=true]");
    if (trilho.current && escolhida) trilho.current.scrollLeft = escolhida.offsetLeft - trilho.current.offsetLeft - 16;
  }, [etapaCelular, carregou]);

  async function mover(c: CartaoQuadro, para: Situacao) {
    if (para === c.situacao) return;
    setOcupado(true);
    setErro("");
    try {
      await api(`/veiculos/${c.id}`, { metodo: "PATCH", corpo: { situacao: para } });
      await Promise.all([mutate(), mutar("/linha/pendencias")]);
    } catch (e) {
      setErro(`${c.marca} ${c.modelo}: ${mensagemDe(e)}`);
    } finally {
      setOcupado(false);
    }
  }

  function soltar(id: number, para: Situacao) {
    const c = q?.colunas.flatMap((col) => col.cartoes).find((x) => x.id === id);
    if (!c) return;
    const permitidas = c.vendido ? ETAPAS_VENDIDO : SITUACOES_ESTOQUE;
    if (!permitidas.includes(para)) {
      setErro(
        c.vendido
          ? `${c.marca} ${c.modelo} foi vendido: só vai para pós-venda ou concluído (para voltar ao estoque, cancele a venda).`
          : para === "vendido"
            ? `Para marcar ${c.marca} ${c.modelo} como vendido, registre a venda na página do veículo.`
            : `${c.marca} ${c.modelo} ainda não foi vendido.`,
      );
      return;
    }
    mover(c, para);
  }

  const filtrar = (cartoes: CartaoQuadro[]) =>
    cartoes.filter((c) => (!soPendentes || c.pendencias.length > 0) && (!soParados || c.parado));

  return (
    <>
      <Titulo sobre="Linha do veículo">Quadro</Titulo>

      <div className="mb-4 flex flex-wrap items-center gap-2">
        <input
          type="search"
          value={busca}
          onChange={(e) => setBusca(e.target.value)}
          placeholder="Buscar marca, modelo ou placa"
          aria-label="Buscar"
          className="min-h-10 w-full rounded-full border border-borda bg-white px-4 text-sm focus:border-azul focus:outline-none sm:w-72"
        />
        <div className="flex gap-2 overflow-x-auto">
          <Chip ativo={tipo === ""} onClick={() => setTipo("")}>
            Todos
          </Chip>
          <Chip ativo={tipo === "moto"} onClick={() => setTipo("moto")}>
            Motos
          </Chip>
          <Chip ativo={tipo === "carro"} onClick={() => setTipo("carro")}>
            Carros
          </Chip>
          <Chip ativo={soPendentes} onClick={() => setSoPendentes(!soPendentes)}>
            Com pendência
          </Chip>
          <Chip ativo={soParados} onClick={() => setSoParados(!soParados)}>
            Parados
          </Chip>
        </div>
      </div>

      {erro && (
        <div className="mb-4">
          <Aviso>{erro}</Aviso>
        </div>
      )}

      {error ? (
        <Aviso>{mensagemDe(error)}</Aviso>
      ) : !q ? (
        <Carregando />
      ) : (
        <>
          <p className="mb-3 text-xs text-suave">
            Destaque laranja: parado há {q.dias_parado_alerta} dias ou mais na mesma etapa.
            {editar && <span className="hidden lg:inline"> Arraste o cartão para outra coluna ou use “Mover”.</span>}
          </p>

          {/* Celular: uma etapa por vez, escolhida no menu de etapas */}
          <div className="lg:hidden">
            <div ref={trilho} className="-mx-4 mb-3 flex gap-2 overflow-x-auto px-4 pb-1" role="group" aria-label="Etapas">
              {q.colunas.map((col) => (
                <Chip key={col.situacao} ativo={etapaCelular === col.situacao} onClick={() => setEtapaCelular(col.situacao)}>
                  {SITUACAO[col.situacao]} <span className="num ml-1 opacity-70">{filtrar(col.cartoes).length}</span>
                </Chip>
              ))}
            </div>
            {q.colunas
              .filter((col) => col.situacao === etapaCelular)
              .map((col) => (
                <Coluna
                  key={col.situacao}
                  situacao={col.situacao}
                  total={col.total}
                  cartoes={filtrar(col.cartoes)}
                  editar={editar}
                  ocupado={ocupado}
                  aoMover={mover}
                  aoSoltar={soltar}
                />
              ))}
          </div>

          {/* Computador: todas as etapas lado a lado */}
          <div className="-mx-6 hidden gap-3 overflow-x-auto px-6 pb-3 lg:flex">
            {q.colunas.map((col) => (
              <Coluna
                key={col.situacao}
                situacao={col.situacao}
                total={col.total}
                cartoes={filtrar(col.cartoes)}
                editar={editar}
                ocupado={ocupado}
                aoMover={mover}
                aoSoltar={soltar}
              />
            ))}
          </div>
        </>
      )}

      <div className="mt-6">
        <PendenciasLinha comLinkQuadro={false} />
      </div>
    </>
  );
}

export default function Pagina() {
  return (
    <Exigir permissao="estoque.ver">
      <Suspense fallback={<Carregando />}>
        <Conteudo />
      </Suspense>
    </Exigir>
  );
}
