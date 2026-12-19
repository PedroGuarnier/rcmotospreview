"use client";

import Image from "next/image";
import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import {
  createContext,
  useCallback,
  useContext,
  useEffect,

  useState,
} from "react";
import useSWR, { useSWRConfig } from "swr";
import { ErroApi, api, buscar } from "@/lib/api";
import { PERFIL } from "@/lib/formato";
import type { AlertasPessoais, Eu, Permissao } from "@/lib/tipos";
import { esquecerConversas } from "./assistente/conversa";
import { IconeSino, PainelSemana, useAbrirNoDia, useAvisos } from "./SuaSemana";
import { Carregando, classeChip } from "./ui";

const Contexto = createContext<Eu | null>(null);

export function useEu(): Eu {
  const eu = useContext(Contexto);
  if (!eu) throw new Error("useEu fora da área logada");
  return eu;
}

export function usePode() {
  const eu = useEu();
  return (permissao: Permissao) => eu.permissoes.includes(permissao);
}

const ICONES = {
  painel: <path d="M4 20V11M10 20V4M16 20v-7M21 20H3" />,
  estoque: (
    <>
      <rect x="3.5" y="3.5" width="7" height="7" rx="1.5" />
      <rect x="13.5" y="3.5" width="7" height="7" rx="1.5" />
      <rect x="3.5" y="13.5" width="7" height="7" rx="1.5" />
      <rect x="13.5" y="13.5" width="7" height="7" rx="1.5" />
    </>
  ),
  quadro: (
    <>
      <rect x="3" y="4" width="5" height="16" rx="1.5" />
      <rect x="10" y="4" width="5" height="11" rx="1.5" />
      <rect x="17" y="4" width="4" height="7" rx="1.5" />
    </>
  ),
  assistente: (
    <>
      <path d="M20 4.5H4A1.5 1.5 0 0 0 2.5 6v9A1.5 1.5 0 0 0 4 16.5h3.5V20l4.5-3.5h8a1.5 1.5 0 0 0 1.5-1.5V6A1.5 1.5 0 0 0 20 4.5Z" />
      <path d="M8 10.5h.01M12 10.5h.01M16 10.5h.01" />
    </>
  ),
  vendas: (
    <>
      <circle cx="12" cy="12" r="9" />
      <path d="m8 12.5 3 3 5-6.5" />
    </>
  ),
  cobranca: (
    <>
      <rect x="3" y="5" width="18" height="14" rx="2.5" />
      <path d="M3 10h18M7 15h4" />
    </>
  ),
  financeiro: (
    <>
      <path d="M4 19V5M4 19h16" />
      <path d="m7 14 4-4 3 3 5-6" />
    </>
  ),
  comissoes: (
    <>
      <path d="M19 5 5 19" />
      <circle cx="7" cy="7" r="2.5" />
      <circle cx="17" cy="17" r="2.5" />
    </>
  ),
  procedencia: (
    <>
      <rect x="2.5" y="6" width="19" height="12" rx="2.5" />
      <path d="M2.5 9.5h19M7 14h2M11 14h2M15 14h2" />
    </>
  ),
  aportes: <path d="M12 3v12m0 0-4.5-4.5M12 15l4.5-4.5M4 20h16" />,
  equipe: (
    <>
      <circle cx="9" cy="8" r="3.5" />
      <path d="M2.5 20c.6-3.6 3.2-5.5 6.5-5.5s5.9 1.9 6.5 5.5M16 4.8a3.5 3.5 0 0 1 0 6.4M18.5 14.9c1.7.8 2.7 2.5 3 5.1" />
    </>
  ),
  historico: (
    <>
      <circle cx="12" cy="12" r="9" />
      <path d="M12 7v5l3.5 2" />
    </>
  ),
  configuracoes: (
    <>
      <path d="M4 7h10M18 7h2M4 17h2M10 17h10" />
      <circle cx="16" cy="7" r="2" />
      <circle cx="8" cy="17" r="2" />
    </>
  ),
  conta: (
    <>
      <circle cx="12" cy="8" r="4" />
      <path d="M4 20.5c1-4 4-6 8-6s7 2 8 6" />
    </>
  ),
  // ---------- Despesas e metas
  despesas: (
    <>
      <path d="M6 3.5h12v17l-3-2-3 2-3-2-3 2z" />
      <path d="M9 8.5h6M9 12.5h6" />
    </>
  ),
  metas: (
    <>
      <circle cx="12" cy="12" r="8.5" />
      <circle cx="12" cy="12" r="4.5" />
      <circle cx="12" cy="12" r="0.8" />
    </>
  ),
  // interessados (quem procura) e clientes (quem comprou)
  interessados: (
    <>
      <circle cx="10" cy="8" r="3.5" />
      <path d="M3.5 20c.6-3.6 3.2-5.5 6.5-5.5 1.4 0 2.7.3 3.7 1M18 13v7M14.5 16.5h7" />
    </>
  ),
  // biblioteca de modelos de documentos (contrato, recibo, termos, notificação)
  documentos: (
    <>
      <path d="M14 3.5H7A1.5 1.5 0 0 0 5.5 5v14A1.5 1.5 0 0 0 7 20.5h10a1.5 1.5 0 0 0 1.5-1.5V8L14 3.5Z" />
      <path d="M14 3.5V8h4.5M9 12.5h6M9 16h4" />
    </>
  ),
  // Minha área (área pessoal): uma casa
  minhaArea: (
    <>
      <path d="M3.5 10.5 12 4l8.5 6.5" />
      <path d="M5.5 9v11h13V9M10 20v-5.5h4V20" />
    </>
  ),
  clientes: (
    <>
      <rect x="3" y="5" width="18" height="14" rx="2.5" />
      <circle cx="9" cy="11" r="2.2" />
      <path d="M5.8 16c.5-1.6 1.7-2.5 3.2-2.5s2.7.9 3.2 2.5M15 10h3M15 13.5h3" />
    </>
  ),
} as const;

function Icone({ nome }: { nome: keyof typeof ICONES }) {
  return (
    <svg
      aria-hidden
      viewBox="0 0 24 24"
      className="size-5 shrink-0"
      fill="none"
      stroke="currentColor"
      strokeWidth="2"
      strokeLinecap="round"
      strokeLinejoin="round"
    >
      {ICONES[nome]}
    </svg>
  );
}

/** Uma aba dentro de um grupo do menu (uma página). */
interface Aba {
  href: string;
  rotulo: string;
  /** basta ter uma delas */
  permissao?: Permissao | Permissao[];
  /** regra própria de quando aparece (no lugar de `permissao`) */
  visivel?: (eu: Eu) => boolean;
}

/** Um item do menu: reúne páginas do mesmo assunto, que viram abas no topo da página. */
interface Grupo {
  id: string;
  rotulo: string;
  /** rótulo na barra inferior do celular, quando o completo não cabe */
  rotuloCurto?: string;
  icone: keyof typeof ICONES;
  abas: Aba[];
  /** outros endereços que acendem o grupo (sem virar aba) */
  prefixos?: string[];
  /** vai para a barra inferior do celular */
  principal?: boolean;
}

/** Quem usa o assistente: quem cadastra veículo ou quem registra venda. */
export const PERMISSOES_DO_ASSISTENTE: Permissao[] = [
  "estoque.editar",
  "vendas.registrar",
];

function temAlguma(eu: Eu, permissao?: Permissao | Permissao[]): boolean {
  if (!permissao) return true;
  const lista = Array.isArray(permissao) ? permissao : [permissao];
  return lista.some((p) => eu.permissoes.includes(p));
}

const VE_VENDAS: Permissao[] = ["vendas.ver_todas", "vendas.acompanhar"];

/**
 * O menu: poucos grupos, e as páginas de cada um viram abas no topo (pedido do Pedro, 14/12/2026:
 * "isso tudo fica integrado na plataforma, e não numa aba separada"). Os endereços não mudaram:
 * só a forma de chegar neles. O que é de importação (BNDV) e o espelho do Asaas ficam dentro das
 * telas do assunto (Clientes, Estoque, Financeiro), não no menu.
 */
const GRUPOS: Grupo[] = [
  {
    id: "inicio",
    rotulo: "Início",
    icone: "painel",
    principal: true,
    abas: [{ href: "/painel", rotulo: "Painel", permissao: "painel.ver" }],
  },
  {
    id: "estoque",
    rotulo: "Estoque",
    icone: "estoque",
    principal: true,
    abas: [
      { href: "/estoque", rotulo: "Estoque", permissao: "estoque.ver" },
      // linha do veículo: etapas, débitos, transferência, gravame e RENAVE
      { href: "/quadro", rotulo: "Linha do veículo", permissao: "quadro.ver" },
      { href: "/procedencia", rotulo: "Procedência", permissao: "procedencia.consultar" },
    ],
  },
  {
    id: "vendas",
    rotulo: "Vendas",
    icone: "vendas",
    principal: true,
    prefixos: ["/notificacao"],
    abas: [
      { href: "/vendas", rotulo: "Vendas", permissao: VE_VENDAS },
      // quem registra e não acompanha (o vendedor) vai direto para a venda nova
      {
        href: "/vendas/nova",
        rotulo: "Registrar venda",
        visivel: (eu) => temAlguma(eu, "vendas.registrar") && !temAlguma(eu, VE_VENDAS),
      },
      { href: "/comissoes", rotulo: "Comissões", permissao: ["comissoes.ver_todas", "vendas.acompanhar"] },
      { href: "/metas", rotulo: "Metas", permissao: ["metas.ver_todas", "vendas.acompanhar"] },
    ],
  },
  {
    id: "clientes",
    rotulo: "Clientes",
    icone: "clientes",
    abas: [
      { href: "/clientes", rotulo: "Clientes", permissao: "clientes.ver" },
      // quem procurou a loja (retornos e "chegou o que procurava")
      { href: "/interessados", rotulo: "Interessados", permissao: "interessados.ver" },
    ],
  },
  {
    id: "financeiro",
    rotulo: "Financeiro",
    icone: "financeiro",
    abas: [
      // clientes em atraso (inadimplência, acordos) e quem terminou de pagar o carnê
      { href: "/cobranca", rotulo: "Em atraso", permissao: "cobranca.ver" },
      { href: "/quitados", rotulo: "Quitados", permissao: "cobranca.ver" },
      { href: "/financeiro", rotulo: "A receber", permissao: "cobranca.ver" },
      { href: "/despesas", rotulo: "Despesas", permissao: "despesas.ver" },
      { href: "/aportes", rotulo: "Aportes", permissao: "aportes.ver" },
      // espelho da conta do Asaas (só a conta de TI até liberar para a equipe)
      { href: "/historico-asaas", rotulo: "Asaas", permissao: "asaas.historico" },
    ],
  },
  // por mensagem ou áudio: cadastrar e alterar veículo (estoque.editar), registrar venda
  // (vendas.registrar) e perguntas sobre o negócio (todos, com a IA ligada)
  {
    id: "assistente",
    rotulo: "Assistente de IA",
    rotuloCurto: "Assistente",
    icone: "assistente",
    principal: true,
    abas: [
      {
        href: "/assistente",
        rotulo: "Assistente de IA",
        visivel: (eu) => eu.ia_ligada || temAlguma(eu, PERMISSOES_DO_ASSISTENTE),
      },
    ],
  },
  {
    id: "gestao",
    rotulo: "Gestão",
    icone: "configuracoes",
    abas: [
      { href: "/usuarios", rotulo: "Equipe", permissao: "usuarios.gerir" },
      // os textos do advogado (contrato, recibo, termos, notificação)
      { href: "/configuracoes/modelos", rotulo: "Documentos", permissao: "documentos.modelos" },
      { href: "/configuracoes", rotulo: "Configurações", permissao: "configuracoes.editar" },
      { href: "/historico", rotulo: "Histórico", permissao: "historico.ver" },
    ],
  },
];

/** O que é da pessoa (fora dos grupos da loja): no rodapé do menu e no "Mais" do celular. */
const PESSOAIS: (Aba & { icone: keyof typeof ICONES; contador?: boolean })[] = [
  // Minha área: só a própria pessoa vê; o dono libera em Equipe. O número = contas vencidas ou vencendo.
  { href: "/minha-area", rotulo: "Minha área", icone: "minhaArea", permissao: "area_pessoal", contador: true },
  { href: "/conta", rotulo: "Minha conta", icone: "conta" },
];

function abaVisivel(eu: Eu, aba: Aba): boolean {
  return aba.visivel ? aba.visivel(eu) : temAlguma(eu, aba.permissao);
}

/** Grupos que a pessoa vê, só com as abas dela. */
function gruposDe(eu: Eu): (Grupo & { href: string })[] {
  return GRUPOS.map((g) => ({ ...g, abas: g.abas.filter((a) => abaVisivel(eu, a)) }))
    .filter((g) => g.abas.length > 0)
    .map((g) => ({ ...g, href: g.abas[0].href }));
}

/** O endereço mais específico que bate (/configuracoes/modelos não acende Configurações). */
function maisEspecifico(caminho: string, hrefs: string[]): string | undefined {
  return hrefs
    .filter((href) => caminho === href || caminho.startsWith(`${href}/`))
    .sort((a, b) => b.length - a.length)[0];
}

/** Número de avisos da Minha área (só busca quem tem a área liberada). */
function useAvisosMinhaArea(eu: Eu | undefined): AlertasPessoais | undefined {
  const liberada =
    eu?.permissoes.includes("area_pessoal") && !eu.dois_fatores_pendente;
  const { data } = useSWR<AlertasPessoais>(
    liberada ? "/minha-area/alertas" : null,
    buscar,
    {
      refreshInterval: 10 * 60 * 1000,
      shouldRetryOnError: false,
    },
  );
  return data;
}

function Contador({
  avisos,
  escuro,
}: {
  avisos?: AlertasPessoais;
  escuro?: boolean;
}) {
  if (!avisos?.quantidade) return null;
  const urgente = avisos.urgentes > 0;
  return (
    <span
      className={`ml-auto inline-grid min-w-6 place-items-center rounded-full px-1.5 text-xs font-bold leading-6 ${
        urgente
          ? "bg-vermelho text-white"
          : escuro
            ? "bg-white/15 text-white"
            : "bg-amarelo text-tinta"
      }`}
      aria-label={`${avisos.quantidade} ${avisos.quantidade === 1 ? "aviso" : "avisos"}${urgente ? `, ${avisos.urgentes} para hoje ou vencido` : ""}`}
    >
      {avisos.quantidade}
    </span>
  );
}

function ContadorSino({
  novos,
  urgentes,
}: {
  novos: number;
  urgentes: number;
}) {
  if (!novos) return null;
  return (
    <span
      className={`ml-auto inline-grid min-w-6 place-items-center rounded-full px-1.5 text-xs font-bold leading-6 ${
        urgentes ? "bg-vermelho text-white" : "bg-amarelo text-tinta"
      }`}
      aria-label={`${novos} ${novos === 1 ? "aviso novo" : "avisos novos"}${urgentes ? `, ${urgentes} urgente${urgentes === 1 ? "" : "s"}` : ""}`}
    >
      {novos}
    </span>
  );
}

export function paginaInicial(eu: Eu): string {
  if (eu.permissoes.includes("painel.ver")) return "/painel";
  return eu.permissoes.includes("cobranca.ver") ? "/cobranca" : "/estoque";
}

export function AreaLogada({ children }: { children: React.ReactNode }) {
  const router = useRouter();
  const caminho = usePathname();
  const { mutate } = useSWRConfig();
  const { data: eu, error } = useSWR<Eu>("/auth/eu", buscar, {
    shouldRetryOnError: false,
    revalidateOnFocus: true,
  });
  const avisosMinhaArea = useAvisosMinhaArea(eu);
  // Sino: avisos do sistema e "Sua semana" (abre sozinho na primeira entrada do dia)
  const sino = useAvisos(eu);
  // "Mais" do celular: folha com todos os grupos. Fecha ao mudar de página e com Esc.
  const [maisAberto, setMaisAberto] = useState(false);
  const fecharMenu = useCallback(() => setMaisAberto(false), []);
  const [caminhoDoMais, setCaminhoDoMais] = useState(caminho);
  if (caminhoDoMais !== caminho) {
    setCaminhoDoMais(caminho);
    setMaisAberto(false);
  }
  useEffect(() => {
    if (!maisAberto) return;
    function tecla(e: KeyboardEvent) {
      if (e.key === "Escape") setMaisAberto(false);
    }
    document.addEventListener("keydown", tecla);
    const anterior = document.body.style.overflow;
    document.body.style.overflow = "hidden";
    return () => {
      document.removeEventListener("keydown", tecla);
      document.body.style.overflow = anterior;
    };
  }, [maisAberto]);
  const [semanaAberta, setSemanaAberta] = useState(false);
  const abrirSemana = useCallback(() => {
    fecharMenu();
    setSemanaAberta(true);
  }, [fecharMenu]);
  useAbrirNoDia(eu, abrirSemana);
  const { avisos: avisosSino, marcarVistos, recarregar: recarregarSino } = sino;
  useEffect(() => {
    if (semanaAberta && avisosSino) marcarVistos(avisosSino);
  }, [semanaAberta, avisosSino, marcarVistos]);
  const fecharSemana = useCallback(() => {
    setSemanaAberta(false);
    recarregarSino();
  }, [recarregarSino]);

  const deslogado = error instanceof ErroApi && error.status === 401;
  useEffect(() => {
    if (deslogado) router.replace("/login");
  }, [deslogado, router]);

  // --- Segurança: o dono exige as duas etapas para o perfil e esta sessão não passou por elas:
  // só "Minha conta" funciona até ativar (a API recusa o resto com 403).
  const soConta = eu?.dois_fatores_pendente === true;
  const foraDaConta = soConta && caminho !== "/conta";
  useEffect(() => {
    if (foraDaConta) router.replace("/conta");
  }, [foraDaConta, router]);

  if (error && !deslogado) {
    return (
      <div className="grid min-h-dvh place-items-center p-6 text-center">
        <div>
          <p className="mb-4 text-suave">
            Não foi possível carregar o sistema.
          </p>
          <button
            className="font-semibold text-azul underline"
            onClick={() => location.reload()}
          >
            Tentar de novo
          </button>
        </div>
      </div>
    );
  }
  if (!eu) return <Carregando />;

  // --- Segurança: duas etapas pendentes: só "Minha conta"
  const grupos = soConta ? [] : gruposDe(eu);
  const pessoais = PESSOAIS.filter((p) => abaVisivel(eu, p) && (!soConta || p.href === "/conta"));
  const hrefs = [
    ...grupos.flatMap((g) => [...g.abas.map((a) => a.href), ...(g.prefixos ?? [])]),
    ...pessoais.map((p) => p.href),
  ];
  const ativoAgora = maisEspecifico(caminho, hrefs);
  const grupoAtivo = grupos.find(
    (g) => g.abas.some((a) => a.href === ativoAgora) || g.prefixos?.includes(ativoAgora ?? ""),
  );
  // abas no topo: só nas páginas do grupo (na ficha de um veículo, de uma venda… não)
  const abasNoTopo =
    grupoAtivo && grupoAtivo.abas.length > 1 && grupoAtivo.abas.some((a) => a.href === caminho)
      ? grupoAtivo
      : undefined;
  // barra do celular: os principais e, se sobrar lugar, o Financeiro e depois os outros (até 4),
  // na ordem do menu, + "Mais". Quem não vê o painel (financeiro) ganha a Cobrança na barra.
  const prioridade = (g: Grupo) => (g.principal ? 0 : g.id === "financeiro" ? 1 : 2);
  const escolhidos = [...grupos].sort((a, b) => prioridade(a) - prioridade(b)).slice(0, 4);
  const naBarra = grupos.filter((g) => escolhidos.includes(g));
  const pessoalAtivo = pessoais.find((p) => p.href === ativoAgora);
  const maisAtivo = (!!grupoAtivo && !naBarra.includes(grupoAtivo)) || !!pessoalAtivo;

  async function sair() {
    await api("/auth/sair", { metodo: "POST" }).catch(() => null);
    await mutate(() => true, undefined, { revalidate: false }); // limpa os dados em memória
    esquecerConversas(); // e o rascunho do assistente
    router.replace("/login");
  }

  // só palavras que começam por letra: "Carlos (exemplo)" vira "C", não "C("
  const iniciais = eu.nome
    .split(" ")
    .filter((p) => /^\p{L}/u.test(p))
    .slice(0, 2)
    .map((p) => p[0]?.toUpperCase())
    .join("");

  return (
    <Contexto.Provider value={eu}>
      <div className="lg:flex">
        {/* Menu lateral (computador) */}
        <aside className="fundo-escuro sticky top-0 hidden h-dvh w-60 shrink-0 flex-col bg-tinta text-white lg:flex print:hidden">
          <Link href={paginaInicial(eu)} className="mx-3 mb-4 mt-5 flex items-center gap-3 rounded-full px-2 py-1.5">
            <Image src="/logo.png" alt="" width={40} height={40} priority />
            <span className="display text-[24px] leading-none">
              RC <span className="text-amarelo">Motos</span>
            </span>
          </Link>
          <nav className="flex-1 space-y-1 overflow-y-auto px-3 pb-3" aria-label="Menu principal">
            {!soConta && (
              <button
                type="button"
                onClick={abrirSemana}
                className="mb-3 flex min-h-11 w-full items-center gap-3 rounded-full border-[1.5px] border-white/20 px-4 text-left text-[15px] text-white transition-colors hover:border-amarelo"
              >
                <IconeSino />
                Sua semana
                <ContadorSino novos={sino.novos} urgentes={sino.urgentes} />
              </button>
            )}
            {grupos.map((g) => (
              <Link
                key={g.id}
                href={g.href}
                aria-current={g === grupoAtivo ? "page" : undefined}
                className={`flex min-h-11 items-center gap-3 rounded-full px-4 text-[15px] transition-colors ${
                  g === grupoAtivo ? "bg-amarelo font-semibold text-tinta" : "text-nevoa hover:bg-white/10 hover:text-white"
                }`}
              >
                <Icone nome={g.icone} />
                {g.rotulo}
              </Link>
            ))}
          </nav>
          <div className="mx-3 space-y-1 border-t-[1.5px] border-dotted border-white/25 pb-4 pt-3">
            {pessoais.map((p) => (
              <Link
                key={p.href}
                href={p.href}
                aria-current={p === pessoalAtivo ? "page" : undefined}
                className={`flex min-h-10 items-center gap-3 rounded-full px-4 text-sm transition-colors ${
                  p === pessoalAtivo ? "bg-amarelo font-semibold text-tinta" : "text-nevoa hover:bg-white/10 hover:text-white"
                }`}
              >
                <Icone nome={p.icone} />
                {p.rotulo}
                {p.contador && <Contador avisos={avisosMinhaArea} escuro={p !== pessoalAtivo} />}
              </Link>
            ))}
            <div className="flex items-center justify-between gap-3 px-2 pt-2">
              <div className="min-w-0">
                <p className="truncate text-sm font-semibold">{eu.nome}</p>
                <p className="text-xs text-nevoa">{PERFIL[eu.perfil]}</p>
              </div>
              <button
                onClick={sair}
                className="min-h-10 shrink-0 rounded-full border-[1.5px] border-white/30 px-4 text-sm text-white transition-colors hover:border-amarelo hover:text-amarelo"
              >
                Sair
              </button>
            </div>
          </div>
        </aside>

        <div className="min-w-0 flex-1">
          {/* Barra superior (celular) */}
          <header className="fundo-escuro sticky top-0 z-30 flex items-center justify-between bg-tinta px-4 py-2 pt-[max(0.5rem,env(safe-area-inset-top))] text-white lg:hidden print:hidden">
            <Link href={paginaInicial(eu)} className="-ml-1 flex min-h-11 items-center gap-2.5 rounded-full px-1">
              <Image src="/logo.png" alt="" width={34} height={34} priority />
              <span className="display text-[21px] leading-none">
                RC <span className="text-amarelo">Motos</span>
              </span>
            </Link>
            <div className="flex items-center gap-2">
              {!soConta && (
                <button
                  type="button"
                  onClick={abrirSemana}
                  aria-label={`Sua semana e avisos${sino.novos ? ` (${sino.novos} ${sino.novos === 1 ? "novo" : "novos"})` : ""}`}
                  className="relative grid size-11 place-items-center rounded-full border-[1.5px] border-white/30"
                >
                  <IconeSino />
                  {sino.novos > 0 && (
                    <span
                      aria-hidden
                      className={`absolute -right-1 -top-1 grid min-w-5 place-items-center rounded-full border-2 border-tinta px-1 text-[11px] font-bold leading-4 ${
                        sino.urgentes ? "bg-vermelho text-white" : "bg-amarelo text-tinta"
                      }`}
                    >
                      {sino.novos}
                    </span>
                  )}
                </button>
              )}
              <Link
                href="/conta"
                aria-label={`Minha conta (${eu.nome})`}
                className="grid size-11 place-items-center rounded-full bg-white/10 text-sm font-semibold"
              >
                {iniciais || "?"}
              </Link>
            </div>
          </header>

          {eu.dados_demo && (
            <p className="bg-amarelo px-4 py-1 text-center text-xs font-semibold text-tinta print:hidden">
              <span className="sm:hidden">Demonstração · números e nomes ilustrativos</span>
              <span className="hidden sm:inline">Ambiente de demonstração — todos os números e nomes são ilustrativos.</span>
            </p>
          )}

          <main className="mx-auto max-w-pagina px-4 pb-28 pt-5 sm:px-6 lg:px-10 lg:pb-12 lg:pt-8 print:max-w-none print:p-0">
            {abasNoTopo && <AbasDoGrupo grupo={abasNoTopo} ativa={ativoAgora} />}
            {foraDaConta ? <Carregando /> : children}
          </main>
        </div>

        {semanaAberta && <PainelSemana eu={eu} aoFechar={fecharSemana} />}

        {/* "Mais" (celular): todos os grupos com as páginas de cada um */}
        {maisAberto && (
          <div className="fixed inset-0 z-40 flex items-end bg-tinta/60 lg:hidden" onClick={fecharMenu}>
            <div
              role="dialog"
              aria-modal="true"
              aria-label="Menu"
              onClick={(e) => e.stopPropagation()}
              className="entrar max-h-[85dvh] w-full overflow-y-auto rounded-t-cartao bg-white px-4 pb-[calc(5rem+env(safe-area-inset-bottom))] pt-5"
            >
              <div className="mb-4 flex items-center justify-between gap-3 px-1">
                <div className="min-w-0">
                  <p className="truncate font-semibold">{eu.nome}</p>
                  <p className="text-xs text-suave">{PERFIL[eu.perfil]}</p>
                </div>
                <button
                  onClick={sair}
                  className="min-h-11 shrink-0 rounded-full border-[1.5px] border-vermelho/50 px-4 text-sm text-vermelho"
                >
                  Sair
                </button>
              </div>
              <div className="space-y-4">
                {grupos.map((g) => (
                  <section key={g.id}>
                    <p className="sobre mb-1.5 flex items-center gap-2 px-1 text-suave">
                      <Icone nome={g.icone} /> {g.rotulo}
                    </p>
                    <div className="flex flex-wrap gap-2">
                      {g.abas.map((a) => (
                        <Link
                          key={a.href}
                          href={a.href}
                          onClick={fecharMenu}
                          aria-current={a.href === ativoAgora ? "page" : undefined}
                          className={classeChip(a.href === ativoAgora)}
                        >
                          {a.rotulo}
                        </Link>
                      ))}
                    </div>
                  </section>
                ))}
                {pessoais.length > 0 && (
                  <section>
                    <p className="sobre mb-1.5 px-1 text-suave">Só seu</p>
                    <div className="flex flex-wrap gap-2">
                      {pessoais.map((p) => (
                        <Link
                          key={p.href}
                          href={p.href}
                          onClick={fecharMenu}
                          aria-current={p === pessoalAtivo ? "page" : undefined}
                          className={`${classeChip(p === pessoalAtivo)} gap-2`}
                        >
                          {p.rotulo}
                          {p.contador && <Contador avisos={avisosMinhaArea} />}
                        </Link>
                      ))}
                    </div>
                  </section>
                )}
              </div>
            </div>
          </div>
        )}

        {/* Barra inferior (celular) */}
        <nav
          aria-label="Menu principal"
          className="fixed inset-x-0 bottom-0 z-[45] flex gap-1 border-t border-borda bg-white px-2 pb-[env(safe-area-inset-bottom)] lg:hidden print:hidden"
        >
          {naBarra.map((g) => (
            <ItemBarra
              key={g.id}
              href={g.href}
              rotulo={g.rotuloCurto ?? g.rotulo}
              icone={g.icone}
              ativo={g === grupoAtivo && !maisAberto}
            />
          ))}
          <button
            type="button"
            onClick={() => setMaisAberto((a) => !a)}
            aria-expanded={maisAberto}
            className={`relative flex min-h-14 min-w-0 flex-1 flex-col items-center justify-center gap-0.5 rounded-bloco py-1.5 text-xs ${
              maisAberto || maisAtivo ? "font-semibold text-tinta" : "text-suave"
            }`}
          >
            <span
              className={`grid h-7 w-12 place-items-center rounded-full transition-colors ${
                maisAberto || maisAtivo ? "bg-amarelo" : ""
              }`}
            >
              <IconeMais aberto={maisAberto} />
            </span>
            Mais
            {(avisosMinhaArea?.urgentes ?? 0) > 0 && (
              <span
                aria-label="Há contas para hoje ou vencidas na Minha área"
                className="absolute right-[calc(50%-1.4rem)] top-1.5 size-2.5 rounded-full bg-vermelho"
              />
            )}
          </button>
        </nav>
      </div>
    </Contexto.Provider>
  );
}

function ItemBarra({
  href,
  rotulo,
  icone,
  ativo,
}: {
  href: string;
  rotulo: string;
  icone: keyof typeof ICONES;
  ativo: boolean;
}) {
  return (
    <Link
      href={href}
      aria-current={ativo ? "page" : undefined}
      className={`flex min-h-14 min-w-0 flex-1 flex-col items-center justify-center gap-0.5 rounded-bloco py-1.5 text-xs ${
        ativo ? "font-semibold text-tinta" : "text-suave"
      }`}
    >
      <span className={`grid h-7 w-12 place-items-center rounded-full transition-colors ${ativo ? "bg-amarelo" : ""}`}>
        <Icone nome={icone} />
      </span>
      <span className="max-w-full truncate">{rotulo}</span>
    </Link>
  );
}

function IconeMais({ aberto }: { aberto: boolean }) {
  return (
    <svg aria-hidden viewBox="0 0 24 24" className="size-5" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round">
      {aberto ? <path d="M6 6l12 12M18 6 6 18" /> : <path d="M4 7h16M4 12h16M4 17h16" />}
    </svg>
  );
}

/** As páginas do grupo, no topo da página (rolam de lado no celular). */
function AbasDoGrupo({ grupo, ativa }: { grupo: Grupo; ativa?: string }) {
  return (
    <nav
      aria-label={grupo.rotulo}
      className="-mx-4 mb-5 overflow-x-auto px-4 [scrollbar-width:none] sm:-mx-6 sm:px-6 lg:mx-0 lg:mb-7 lg:px-0 print:hidden"
    >
      <div className="flex w-max gap-1 rounded-full border border-borda bg-white p-1">
        {grupo.abas.map((a) => (
          <Link
            key={a.href}
            href={a.href}
            aria-current={a.href === ativa ? "page" : undefined}
            className={`flex min-h-10 items-center whitespace-nowrap rounded-full px-4 text-sm transition-colors ${
              a.href === ativa ? "bg-tinta font-semibold text-white" : "text-suave hover:bg-gelo hover:text-tinta"
            }`}
          >
            {a.rotulo}
          </Link>
        ))}
      </div>
    </nav>
  );
}

/** Bloqueia a página para quem não tem a permissão (a API também bloqueia). Com uma lista,
 * basta ter uma delas. */
export function Exigir({
  permissao,
  children,
}: {
  permissao: Permissao | Permissao[];
  children: React.ReactNode;
}) {
  const eu = useEu();
  if (!temAlguma(eu, permissao)) {
    return (
      <div className="superficie px-6 py-12 text-center text-suave">
        Seu perfil não tem acesso a esta página.
      </div>
    );
  }
  return <>{children}</>;
}
