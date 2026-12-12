"use client";

import Image from "next/image";
import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useRef,
  useState,
} from "react";
import useSWR, { useSWRConfig } from "swr";
import { ErroApi, api, buscar } from "@/lib/api";
import { PERFIL } from "@/lib/formato";
import type { AlertasPessoais, Eu, Permissao } from "@/lib/tipos";
import { esquecerConversas } from "./assistente/conversa";
import { IconeSino, PainelSemana, useAbrirNoDia, useAvisos } from "./SuaSemana";
import { Carregando } from "./ui";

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

interface ItemMenu {
  href: string;
  rotulo: string;
  icone: keyof typeof ICONES;
  /** basta ter uma delas */
  permissao?: Permissao | Permissao[];
  /** regra própria de quando aparece (no lugar de `permissao`) */
  visivel?: (eu: Eu) => boolean;
  /** aparece na barra inferior do celular */
  principal?: boolean;
  /** rótulo na barra inferior do celular, quando o completo não cabe */
  rotuloCurto?: string;
  /** número ao lado do rótulo (avisos) */
  contador?: "minhaArea";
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

const MENU: ItemMenu[] = [
  {
    href: "/painel",
    rotulo: "Painel",
    icone: "painel",
    permissao: "painel.ver",
    principal: true,
  },
  {
    href: "/estoque",
    rotulo: "Estoque",
    icone: "estoque",
    permissao: "estoque.ver",
    principal: true,
  },
  // linha do veículo: etapas, débitos, transferência, gravame e RENAVE
  {
    href: "/quadro",
    rotulo: "Quadro",
    icone: "quadro",
    permissao: "quadro.ver",
  },
  // por mensagem: cadastrar e alterar veículo (estoque.editar), registrar venda
  // (vendas.registrar) e perguntas sobre o negócio (todos, com a IA ligada)
  {
    href: "/assistente",
    rotulo: "Assistente de IA",
    rotuloCurto: "Assistente IA",
    icone: "assistente",
    visivel: (eu) => eu.ia_ligada || temAlguma(eu, PERMISSOES_DO_ASSISTENTE),
    principal: true,
  },
  {
    href: "/procedencia",
    rotulo: "Procedência",
    icone: "procedencia",
    permissao: "procedencia.consultar",
  },
  {
    href: "/vendas",
    rotulo: "Vendas",
    icone: "vendas",
    permissao: ["vendas.ver_todas", "vendas.acompanhar"],
    principal: true,
  },
  // quem registra e não acompanha (o vendedor) vai direto para a venda nova
  {
    href: "/vendas/nova",
    rotulo: "Registrar venda",
    icone: "vendas",
    visivel: (eu) =>
      temAlguma(eu, "vendas.registrar") &&
      !temAlguma(eu, ["vendas.ver_todas", "vendas.acompanhar"]),
    principal: true,
  },
  // quem procurou a loja (retornos e "chegou o que procurava") e a ficha de quem comprou
  {
    href: "/interessados",
    rotulo: "Interessados",
    icone: "interessados",
    permissao: "interessados.ver",
  },
  {
    href: "/clientes",
    rotulo: "Clientes",
    icone: "clientes",
    permissao: "clientes.ver",
  },
  {
    href: "/cobranca",
    rotulo: "Cobrança",
    icone: "cobranca",
    permissao: "cobranca.ver",
  },
  {
    href: "/financeiro",
    rotulo: "Financeiro",
    icone: "financeiro",
    permissao: "cobranca.ver",
  },
  {
    href: "/comissoes",
    rotulo: "Comissões",
    icone: "comissoes",
    permissao: ["comissoes.ver_todas", "vendas.acompanhar"],
    principal: true,
  },
  // ---------- Despesas da loja e metas por vendedor (o vendedor não acompanha metas)
  {
    href: "/despesas",
    rotulo: "Despesas",
    icone: "despesas",
    permissao: "despesas.ver",
  },
  {
    href: "/metas",
    rotulo: "Metas",
    icone: "metas",
    permissao: ["metas.ver_todas", "vendas.acompanhar"],
  },
  {
    href: "/aportes",
    rotulo: "Aportes",
    icone: "aportes",
    permissao: "aportes.ver",
  },
  {
    href: "/usuarios",
    rotulo: "Equipe",
    icone: "equipe",
    permissao: "usuarios.gerir",
  },
  {
    href: "/historico",
    rotulo: "Histórico",
    icone: "historico",
    permissao: "historico.ver",
  },
  // Histórico do Asaas: tudo o que está na conta (inclusive de antes do sistema), só leitura.
  // Só a conta de TI (chave em Equipe) até liberar para a equipe; depois, dono, gerente e financeiro.
  {
    href: "/historico-asaas",
    rotulo: "Histórico do Asaas",
    icone: "cobranca",
    permissao: "asaas.historico",
  },
  // BNDV (sistema anterior): o dono importa as planilhas; dono e gerente conferem o estoque de lá
  {
    href: "/bndv",
    rotulo: "Dados do BNDV",
    icone: "estoque",
    permissao: ["bndv.importar", "estoque.editar"],
  },
  // Modelos de documentos: os textos do advogado (contrato, recibo, termos, notificação),
  // dono e gerente. "Documentos" no menu para caber numa linha.
  {
    href: "/configuracoes/modelos",
    rotulo: "Documentos",
    icone: "documentos",
    permissao: "documentos.modelos",
  },
  {
    href: "/configuracoes",
    rotulo: "Configurações",
    icone: "configuracoes",
    permissao: "configuracoes.editar",
  },
  // Minha área: a área pessoal (contas, receitas e veículos da pessoa). Só a própria pessoa vê;
  // o dono libera em Equipe. O número = contas vencidas ou vencendo.
  {
    href: "/minha-area",
    rotulo: "Minha área",
    icone: "minhaArea",
    permissao: "area_pessoal",
    contador: "minhaArea",
  },
  { href: "/conta", rotulo: "Minha conta", icone: "conta" },
];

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
  // Menu do celular (<details>): a navegação do Next não recarrega a página, então ele
  // fecha por conta própria ao tocar num item, ao mudar de página, ao tocar fora e com Esc.
  const menuCelular = useRef<HTMLDetailsElement>(null);
  const fecharMenu = useCallback(() => menuCelular.current?.removeAttribute("open"), []);
  useEffect(() => {
    fecharMenu();
  }, [caminho, fecharMenu]);
  useEffect(() => {
    function fora(e: PointerEvent) {
      const menu = menuCelular.current;
      if (menu?.open && !menu.contains(e.target as Node)) fecharMenu();
    }
    function tecla(e: KeyboardEvent) {
      if (e.key === "Escape" && menuCelular.current?.open) {
        fecharMenu();
        menuCelular.current?.querySelector("summary")?.focus();
      }
    }
    document.addEventListener("pointerdown", fora);
    document.addEventListener("keydown", tecla);
    return () => {
      document.removeEventListener("pointerdown", fora);
      document.removeEventListener("keydown", tecla);
    };
  }, [fecharMenu]);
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

  const itens = MENU.filter((i) =>
    i.visivel ? i.visivel(eu) : temAlguma(eu, i.permissao),
  ).filter(
    (i) => !soConta || i.href === "/conta", // --- Segurança: duas etapas pendentes
  );
  // o item mais específico que bate com o endereço (/configuracoes/modelos não acende Configurações)
  const ativoAgora = itens
    .map((i) => i.href)
    .filter((href) => caminho === href || caminho.startsWith(`${href}/`))
    .sort((a, b) => b.length - a.length)[0];
  const ativo = (href: string) => href === ativoAgora;

  async function sair() {
    await api("/auth/sair", { metodo: "POST" }).catch(() => null);
    await mutate(() => true, undefined, { revalidate: false }); // limpa os dados em memória
    esquecerConversas(); // e o rascunho do assistente
    router.replace("/login");
  }

  return (
    <Contexto.Provider value={eu}>
      <div className="lg:flex">
        {/* Menu lateral (computador) */}
        <aside className="fundo-escuro sticky top-0 hidden h-dvh w-64 shrink-0 flex-col bg-tinta text-white lg:flex print:hidden">
          <Link
            href={paginaInicial(eu)}
            className="mx-3 mb-3 mt-4 flex items-center gap-3 rounded-full px-2 py-1.5"
          >
            <Image src="/logo.png" alt="" width={44} height={44} priority />
            <span className="display text-[26px] leading-none">
              RC <span className="text-amarelo">Motos</span>
            </span>
          </Link>
          <nav
            className="flex-1 space-y-0.5 overflow-y-auto px-3 pb-3"
            aria-label="Menu principal"
          >
            {!soConta && (
              <button
                type="button"
                onClick={abrirSemana}
                className="flex min-h-10 w-full items-center gap-3 rounded-full px-4 text-left text-[15px] text-nevoa transition-colors hover:bg-white/10 hover:text-white"
              >
                <IconeSino />
                Sua semana
                <ContadorSino novos={sino.novos} urgentes={sino.urgentes} />
              </button>
            )}
            {itens.map((item) => (
              <Link
                key={item.href}
                href={item.href}
                aria-current={ativo(item.href) ? "page" : undefined}
                className={`flex min-h-10 items-center gap-3 rounded-full px-4 text-[15px] transition-colors ${
                  ativo(item.href)
                    ? "bg-amarelo font-semibold text-tinta"
                    : "text-nevoa hover:bg-white/10 hover:text-white"
                }`}
              >
                <Icone nome={item.icone} />
                {item.rotulo}
                {item.contador && !ativo(item.href) && (
                  <Contador avisos={avisosMinhaArea} escuro />
                )}
                {item.contador && ativo(item.href) && (
                  <Contador avisos={avisosMinhaArea} />
                )}
              </Link>
            ))}
          </nav>
          <div className="mx-3 flex items-center justify-between gap-3 border-t-[1.5px] border-dotted border-white/25 px-2 pb-4 pt-3">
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
        </aside>

        <div className="min-w-0 flex-1">
          {/* Barra superior (celular) */}
          <header className="fundo-escuro sticky top-0 z-30 flex items-center justify-between bg-tinta px-4 py-2 text-white lg:hidden print:hidden">
            <Link
              href={paginaInicial(eu)}
              className="-ml-1 flex min-h-11 items-center gap-2.5 rounded-full px-1"
            >
              <Image src="/logo.png" alt="" width={36} height={36} priority />
              <span className="display text-[22px] leading-none">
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
                        sino.urgentes
                          ? "bg-vermelho text-white"
                          : "bg-amarelo text-tinta"
                      }`}
                    >
                      {sino.novos}
                    </span>
                  )}
                </button>
              )}
              <details ref={menuCelular} className="relative">
                <summary className="relative flex min-h-11 cursor-pointer list-none items-center rounded-full border-[1.5px] border-white/30 px-5 text-sm [&::-webkit-details-marker]:hidden">
                  Menu
                  {(avisosMinhaArea?.urgentes ?? 0) > 0 && (
                    <span
                      aria-label="Há contas para hoje ou vencidas na Minha área"
                      className="absolute -right-0.5 -top-0.5 size-3 rounded-full border-2 border-tinta bg-vermelho"
                    />
                  )}
                </summary>
                <div className="absolute right-0 mt-2 max-h-[calc(100dvh-9.5rem-env(safe-area-inset-bottom))] w-64 overflow-y-auto rounded-bloco border border-borda bg-white p-2 text-tinta">
                  <p className="divisor-baixo mb-1 px-3 pb-3 pt-2 text-sm">
                    <b className="block truncate font-semibold">{eu.nome}</b>
                    <span className="text-xs text-suave">
                      {PERFIL[eu.perfil]}
                    </span>
                  </p>
                  {itens
                    .filter((i) => !i.principal)
                    .map((item) => (
                      <Link
                        key={item.href}
                        href={item.href}
                        aria-current={ativo(item.href) ? "page" : undefined}
                        onClick={fecharMenu}
                        className={`flex min-h-11 items-center gap-2 rounded-full px-4 text-[15px] ${
                          ativo(item.href)
                            ? "bg-amarelo font-semibold"
                            : "hover:bg-gelo"
                        }`}
                      >
                        {item.rotulo}
                        {item.contador && <Contador avisos={avisosMinhaArea} />}
                      </Link>
                    ))}
                  <button
                    onClick={sair}
                    className="flex min-h-11 w-full items-center rounded-full px-4 text-left text-[15px] text-vermelho hover:bg-vermelho/10"
                  >
                    Sair
                  </button>
                </div>
              </details>
            </div>
          </header>

          {eu.dados_demo && (
            <p className="bg-amarelo px-4 py-1.5 text-center text-xs font-semibold text-tinta print:hidden">
              Ambiente de demonstração — todos os números e nomes são
              ilustrativos.
            </p>
          )}

          <main className="mx-auto max-w-pagina px-4 pb-28 pt-6 sm:px-6 lg:px-10 lg:pb-12 lg:pt-10 print:max-w-none print:p-0">
            {foraDaConta ? <Carregando /> : children}
          </main>
        </div>

        {semanaAberta && <PainelSemana eu={eu} aoFechar={fecharSemana} />}

        {/* Barra inferior (celular) */}
        <nav
          aria-label="Menu principal"
          className="fixed inset-x-0 bottom-0 z-30 flex gap-1 border-t border-borda bg-white px-2 pb-[env(safe-area-inset-bottom)] lg:hidden print:hidden"
        >
          {itens
            .filter((i) => i.principal)
            .map((item) => (
              <Link
                key={item.href}
                href={item.href}
                aria-current={ativo(item.href) ? "page" : undefined}
                className={`flex min-h-14 min-w-0 flex-1 flex-col items-center justify-center gap-0.5 rounded-bloco py-1.5 text-xs ${
                  ativo(item.href) ? "font-semibold text-tinta" : "text-suave"
                }`}
              >
                <span
                  className={`grid h-7 w-12 place-items-center rounded-full transition-colors ${
                    ativo(item.href) ? "bg-amarelo" : ""
                  }`}
                >
                  <Icone nome={item.icone} />
                </span>
                <span className="max-w-full truncate">{item.rotuloCurto ?? item.rotulo}</span>
              </Link>
            ))}
        </nav>
      </div>
    </Contexto.Provider>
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
