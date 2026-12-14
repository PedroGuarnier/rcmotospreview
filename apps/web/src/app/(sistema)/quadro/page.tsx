"use client";

import Link from "next/link";
import { useSearchParams } from "next/navigation";
import {
  Suspense,
  useCallback,
  useEffect,
  useLayoutEffect,
  useRef,
  useState,
  type DragEvent,
} from "react";
import useSWR, { useSWRConfig } from "swr";
import { PONTO, PendenciasLinha } from "@/components/linha/Pendencias";
import { Exigir, usePode } from "@/components/Sessao";
import {
  Aviso,
  CLASSE_CAMPO,
  Carregando,
  Etiqueta,
  Titulo,
  classeBotao,
  Chip,
} from "@/components/ui";
import { api, buscar, mensagemDe } from "@/lib/api";
import {
  COR_SITUACAO,
  SITUACAO,
  SITUACOES_ESTOQUE,
  moeda,
  placa,
} from "@/lib/formato";
import type { CartaoQuadro, Quadro, Situacao, TipoVeiculo } from "@/lib/tipos";

const ETAPAS_VENDIDO: Situacao[] = ["pos_venda", "concluido"];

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
  const botao = useRef<HTMLElement>(null);
  const lista = useRef<HTMLDivElement>(null);
  const [aberto, setAberto] = useState(false);
  // A lista fica "fixed" na tela, calculada a partir do botão: dentro da coluna (que rola e corta
  // o que passa da borda) ela ficava cortada dos lados e escondida embaixo.
  const [posicao, setPosicao] = useState<React.CSSProperties | null>(null);
  const destinos = (c.vendido ? ETAPAS_VENDIDO : SITUACOES_ESTOQUE).filter(
    (s) => s !== c.situacao,
  );

  const posicionar = useCallback(() => {
    const r = botao.current?.getBoundingClientRect();
    if (!r) return;
    const margem = 8;
    const largura = Math.min(256, window.innerWidth - 2 * margem);
    const left = Math.min(
      Math.max(margem, r.right - largura),
      window.innerWidth - largura - margem,
    );
    // no celular, a barra de baixo (5rem) cobre o fim da tela
    const rodape = window.matchMedia("(min-width: 1024px)").matches
      ? margem
      : 88;
    const abaixo = window.innerHeight - r.bottom - rodape;
    const acima = r.top - 72;
    if (abaixo >= 240 || abaixo >= acima) {
      setPosicao({
        left,
        width: largura,
        top: r.bottom + 6,
        maxHeight: Math.max(160, abaixo - 6),
      });
    } else {
      setPosicao({
        left,
        width: largura,
        bottom: window.innerHeight - r.top + 6,
        maxHeight: Math.max(160, acima - 6),
      });
    }
  }, []);

  // Fecha ao clicar fora, com Esc, ao rolar a página/coluna ou ao mudar o tamanho da janela
  // (a lista é fixa na tela e ficaria longe do botão).
  useEffect(() => {
    if (!aberto) return;
    const fechar = () => {
      if (menu.current) menu.current.open = false;
    };
    const clique = (e: MouseEvent | TouchEvent) =>
      !menu.current?.contains(e.target as Node) && fechar();
    const tecla = (e: KeyboardEvent) => e.key === "Escape" && fechar();
    const rolagem = (e: Event) =>
      !lista.current?.contains(e.target as Node) && fechar();
    document.addEventListener("mousedown", clique);
    document.addEventListener("touchstart", clique, { passive: true });
    document.addEventListener("keydown", tecla);
    window.addEventListener("scroll", rolagem, true);
    window.addEventListener("resize", fechar);
    return () => {
      document.removeEventListener("mousedown", clique);
      document.removeEventListener("touchstart", clique);
      document.removeEventListener("keydown", tecla);
      window.removeEventListener("scroll", rolagem, true);
      window.removeEventListener("resize", fechar);
    };
  }, [aberto]);

  return (
    <details
      ref={menu}
      className="relative"
      onToggle={(e) => {
        const abriu = e.currentTarget.open;
        if (abriu) posicionar();
        setAberto(abriu);
      }}
    >
      <summary
        ref={botao}
        className={`${classeBotao("neutro", true)} cursor-pointer list-none [&::-webkit-details-marker]:hidden ${
          ocupado ? "pointer-events-none opacity-50" : ""
        }`}
      >
        Mover <span aria-hidden>▾</span>
      </summary>
      <div
        ref={lista}
        style={posicao ?? undefined}
        className="fixed z-40 overflow-y-auto overscroll-contain rounded-bloco border-[1.5px] border-borda bg-white p-2"
      >
        <p className="sobre px-3 pb-1.5 pt-2 text-suave">Mover para</p>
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
              className="block min-h-11 w-full rounded-2xl px-3 py-2.5 text-left text-sm hover:bg-gelo disabled:cursor-not-allowed disabled:hover:bg-transparent lg:min-h-0 lg:py-2"
            >
              <span className={bloqueio ? "text-suave" : ""}>
                {SITUACAO[s]}
              </span>
              {bloqueio && (
                <span className="mt-0.5 block text-xs text-vermelho">
                  {bloqueio}
                </span>
              )}
            </button>
          );
        })}
        {c.situacao === "a_venda" && pode("vendas.registrar") && (
          <Link
            href={`/estoque/${c.id}`}
            className="divisor mt-1 flex min-h-11 items-center rounded-2xl px-3 py-2.5 text-sm text-azul hover:bg-gelo lg:min-h-0 lg:py-2"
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
      className={`rounded-bloco border-[1.5px] bg-white p-4 ${c.parado ? "border-laranja" : "border-transparent"} ${
        editar ? "lg:cursor-grab lg:active:cursor-grabbing" : ""
      }`}
    >
      <Link href={`/estoque/${c.id}`} className="group flex gap-3">
        <div className="h-14 w-[4.5rem] shrink-0 overflow-hidden rounded-xl bg-gelo">
          {/* Sem foto: fica só o fundo gelo (o nome do veículo está ao lado) */}
          {c.foto_capa && (
            // eslint-disable-next-line @next/next/no-img-element -- miniatura já otimizada pela API
            <img
              src={c.foto_capa}
              alt=""
              loading="lazy"
              className="size-full object-cover"
              draggable={false}
            />
          )}
        </div>
        <div className="min-w-0">
          <h3 className="line-clamp-2 font-semibold leading-snug group-hover:text-azul">
            {c.marca} {c.modelo}
          </h3>
          <p className="mt-0.5 truncate text-xs text-suave">
            {[c.ano_modelo, placa(c.placa)].filter(Boolean).join(" · ")}
          </p>
          {c.preco_venda && !c.vendido && (
            <p className="num text-sm font-semibold">{moeda(c.preco_venda)}</p>
          )}
        </div>
      </Link>
      <div className="mt-3 flex flex-wrap items-center gap-1.5 text-xs">
        {c.parado ? (
          <Etiqueta cor="laranja">Parado há {c.dias_na_etapa} dias</Etiqueta>
        ) : (
          <span className="text-suave">
            {c.dias_na_etapa === 0
              ? "entrou hoje"
              : `há ${c.dias_na_etapa} ${c.dias_na_etapa === 1 ? "dia" : "dias"}`}{" "}
            nesta etapa
          </span>
        )}
      </div>
      {visiveis.length > 0 && (
        <ul className="mt-2 space-y-1.5">
          {visiveis.map((p) => (
            <li
              key={`${p.tipo}-${p.titulo}`}
              className="flex items-start gap-1.5 text-xs leading-snug"
            >
              <i
                aria-hidden
                className={`mt-1 size-2 shrink-0 rounded-full ${PONTO[p.gravidade]}`}
              />
              <span
                className={
                  p.gravidade === "vermelho"
                    ? "font-semibold text-vermelho"
                    : ""
                }
              >
                {p.titulo}
              </span>
            </li>
          ))}
          {c.pendencias.length > visiveis.length && (
            <li className="pl-3.5 text-xs text-suave">
              + {c.pendencias.length - visiveis.length}{" "}
              {c.pendencias.length - visiveis.length === 1
                ? "pendência"
                : "pendências"}
            </li>
          )}
        </ul>
      )}
      {editar && (
        <div className="mt-3 flex justify-end">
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
      className={`flex min-h-40 flex-col rounded-cartao border-[1.5px] p-2.5 transition-colors lg:h-full lg:min-h-0 lg:w-[17rem] lg:shrink-0 lg:p-3 ${
        sobre
          ? "border-azul/50 bg-azul/10"
          : "border-transparent bg-tinta/[0.04]"
      }`}
    >
      <header className="mb-3 hidden shrink-0 items-center justify-between px-2 pt-1 lg:flex">
        <Etiqueta cor={COR_SITUACAO[situacao]}>{SITUACAO[situacao]}</Etiqueta>
        <span className="num text-sm font-semibold text-suave">{total}</span>
      </header>
      {cartoes.length === 0 ? (
        <p className="px-1 py-6 text-center text-sm text-suave">
          Nenhum veículo.
        </p>
      ) : (
        // No computador cada coluna rola sozinha: o quadro cabe na tela e a barra de lado fica à vista.
        <div className="space-y-2.5 lg:-mx-1 lg:min-h-0 lg:flex-1 lg:overflow-y-auto lg:px-1 lg:pb-1">
          {cartoes.map((c) => (
            <Cartao
              key={c.id}
              c={c}
              editar={editar}
              ocupado={ocupado}
              aoMover={aoMover}
            />
          ))}
        </div>
      )}
      {situacao === "concluido" && total > cartoes.length && (
        <p className="mt-3 shrink-0 px-2 text-xs text-suave">
          Mostrando os concluídos dos últimos 60 dias e os com pendência (
          {cartoes.length} de {total}).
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
  const [soPendentes, setSoPendentes] = useState(
    params.get("pendentes") === "1",
  );
  const [soParados, setSoParados] = useState(false);
  const [etapaCelular, setEtapaCelular] = useState<Situacao>("a_venda");
  const trilho = useRef<HTMLDivElement>(null);
  const quadro = useRef<HTMLDivElement>(null);
  const [altura, setAltura] = useState<number | null>(null);
  const [bordas, setBordas] = useState({ inicio: true, fim: true });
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
    const escolhida = trilho.current?.querySelector<HTMLElement>(
      "[aria-pressed=true]",
    );
    if (trilho.current && escolhida)
      trilho.current.scrollLeft =
        escolhida.offsetLeft - trilho.current.offsetLeft - 16;
  }, [etapaCelular, carregou]);

  // Computador: o quadro ocupa o resto da tela (do topo dele até o pé da janela). Só apresentação.
  const medir = useCallback(() => {
    const el = quadro.current;
    if (!el) return;
    const topo = el.getBoundingClientRect().top + window.scrollY;
    setAltura(Math.max(360, window.innerHeight - topo - 24));
    setBordas({
      inicio: el.scrollLeft <= 1,
      fim: el.scrollLeft + el.clientWidth >= el.scrollWidth - 1,
    });
  }, []);
  useLayoutEffect(() => {
    medir();
    window.addEventListener("resize", medir);
    return () => window.removeEventListener("resize", medir);
  }, [medir, carregou, erro]);

  function andar(sentido: 1 | -1) {
    const el = quadro.current;
    if (!el) return;
    const coluna =
      el.querySelector("section")?.getBoundingClientRect().width ?? 272;
    const suave = !window.matchMedia("(prefers-reduced-motion: reduce)")
      .matches;
    el.scrollBy({
      left: sentido * (coluna + 12) * 2,
      behavior: suave ? "smooth" : "auto",
    });
  }

  // Arrastando um cartão perto da borda do quadro, ele anda sozinho para o lado.
  function arrastandoSobre(e: DragEvent<HTMLDivElement>) {
    const el = quadro.current;
    if (!el || !editar) return;
    const r = el.getBoundingClientRect();
    const margem = 72;
    if (e.clientX < r.left + margem) el.scrollLeft -= 14;
    else if (e.clientX > r.right - margem) el.scrollLeft += 14;
  }

  async function mover(c: CartaoQuadro, para: Situacao) {
    if (para === c.situacao) return;
    setOcupado(true);
    setErro("");
    try {
      await api(`/veiculos/${c.id}`, {
        metodo: "PATCH",
        corpo: { situacao: para },
      });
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
    cartoes.filter(
      (c) =>
        (!soPendentes || c.pendencias.length > 0) && (!soParados || c.parado),
    );

  return (
    <>
      <Titulo sobre="Quadro por etapa">Linha do veículo</Titulo>

      <div className="mb-5 flex flex-wrap items-center gap-x-3 gap-y-3">
        <input
          type="search"
          value={busca}
          onChange={(e) => setBusca(e.target.value)}
          placeholder="Buscar marca, modelo ou placa"
          aria-label="Buscar"
          className={`${CLASSE_CAMPO} sm:w-80`}
        />
        <div className="-mx-4 flex gap-2 overflow-x-auto px-4 pb-1 sm:mx-0 sm:px-0">
          <Chip ativo={tipo === ""} onClick={() => setTipo("")}>
            Todos
          </Chip>
          <Chip ativo={tipo === "moto"} onClick={() => setTipo("moto")}>
            Motos
          </Chip>
          <Chip ativo={tipo === "carro"} onClick={() => setTipo("carro")}>
            Carros
          </Chip>
          <Chip
            ativo={soPendentes}
            onClick={() => setSoPendentes(!soPendentes)}
          >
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
          <div className="mb-4 flex items-center justify-between gap-3">
            <p className="pl-1 text-xs text-suave">
              Destaque laranja: parado há {q.dias_parado_alerta} dias ou mais na
              mesma etapa.
              {editar && (
                <span className="hidden lg:inline">
                  {" "}
                  Arraste o cartão para outra coluna ou use “Mover”.
                </span>
              )}
            </p>
            <div
              className="hidden shrink-0 gap-2 lg:flex"
              role="group"
              aria-label="Andar pelo quadro"
            >
              <button
                type="button"
                className={classeBotao("neutro", true)}
                disabled={bordas.inicio}
                onClick={() => andar(-1)}
                aria-label="Etapas anteriores"
              >
                ‹
              </button>
              <button
                type="button"
                className={classeBotao("neutro", true)}
                disabled={bordas.fim}
                onClick={() => andar(1)}
                aria-label="Próximas etapas"
              >
                ›
              </button>
            </div>
          </div>

          {/* Celular: uma etapa por vez, escolhida no menu de etapas */}
          <div className="lg:hidden">
            <div
              ref={trilho}
              className="-mx-4 mb-4 flex gap-2 overflow-x-auto px-4 pb-1 sm:-mx-6 sm:px-6"
              role="group"
              aria-label="Etapas"
            >
              {q.colunas.map((col) => (
                <Chip
                  key={col.situacao}
                  ativo={etapaCelular === col.situacao}
                  onClick={() => setEtapaCelular(col.situacao)}
                >
                  {SITUACAO[col.situacao]}{" "}
                  <span className="num ml-1 opacity-70">
                    {filtrar(col.cartoes).length}
                  </span>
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
          <div
            ref={quadro}
            data-quadro
            style={altura ? { height: altura } : undefined}
            onScroll={medir}
            onDragOver={arrastandoSobre}
            className="-mx-10 hidden gap-3 overflow-x-auto px-10 pb-3 lg:flex"
          >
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

      <div className="mt-8 lg:mt-10">
        <PendenciasLinha comLinkQuadro={false} />
      </div>
    </>
  );
}

export default function Pagina() {
  return (
    <Exigir permissao="quadro.ver">
      <Suspense fallback={<Carregando />}>
        <Conteudo />
      </Suspense>
    </Exigir>
  );
}
