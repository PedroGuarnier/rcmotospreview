"use client";

import Image from "next/image";
import Link from "next/link";
import { useCallback, useEffect, useRef, useState } from "react";
import { type Loja, linkWhats } from "@/lib/loja";
import { useFocoPreso } from "./foco";
import { Barras, BarrasInfladas, IconeZap } from "./pecas";
import "./site.css";

const SECOES = [
  { id: "vitrine", rotulo: "Vitrine" },
  { id: "pagamento", rotulo: "Como pagar" },
  { id: "procedencia", rotulo: "Procedência" },
  { id: "loja", rotulo: "A loja" },
];

/** Link para uma seção: âncora na página inicial; nas outras páginas, volta para ela. */
function Secao({
  id,
  inicio,
  children,
  ...resto
}: { id: string; inicio: boolean; children: React.ReactNode } & Omit<React.ComponentProps<"a">, "href">) {
  return inicio ? (
    <a href={`#${id}`} {...resto}>
      {children}
    </a>
  ) : (
    <Link href={`/#${id}`} {...resto}>
      {children}
    </Link>
  );
}

function Marca({ inicio }: { inicio: boolean }) {
  const conteudo = (
    <>
      <Image src="/logo.png" alt="" width={44} height={44} loading="eager" />
      <span className="nav__nome">
        RC <span>Motos</span>
      </span>
    </>
  );
  return inicio ? (
    <a href="#topo" className="nav__marca" aria-label="RC Motos — início">
      {conteudo}
    </a>
  ) : (
    <Link href="/" className="nav__marca" aria-label="RC Motos — início">
      {conteudo}
    </Link>
  );
}

/** Menu do celular, em tela cheia: Esc fecha, o Tab não sai dele e a página não rola por baixo. */
function Gaveta({
  inicio,
  linkZap,
  aoClicarZap,
  aoFechar,
}: {
  inicio: boolean;
  linkZap: string;
  aoClicarZap?: () => void;
  aoFechar: () => void;
}) {
  const caixa = useRef<HTMLDivElement>(null);
  useFocoPreso(caixa);

  useEffect(() => {
    const tecla = (e: KeyboardEvent) => e.key === "Escape" && aoFechar();
    document.addEventListener("keydown", tecla);
    document.body.style.overflow = "hidden";
    return () => {
      document.removeEventListener("keydown", tecla);
      document.body.style.overflow = "";
    };
  }, [aoFechar]);

  return (
    <div ref={caixa} id="gaveta" className="gaveta" role="dialog" aria-modal="true" aria-label="Menu">
      <div className="gaveta__topo">
        <span className="nav__marca" aria-hidden>
          <Image src="/logo.png" alt="" width={44} height={44} />
          <span className="nav__nome">
            RC <span>Motos</span>
          </span>
        </span>
        <button type="button" className="redondo" onClick={aoFechar} aria-label="Fechar menu">
          <span aria-hidden>✕</span>
        </button>
      </div>
      <nav className="gaveta__links" aria-label="Seções do site">
        {SECOES.map((s, i) => (
          <Secao key={s.id} id={s.id} inicio={inicio} onClick={aoFechar} style={{ "--i": i } as React.CSSProperties}>
            <span aria-hidden>0{i + 1}</span>
            {s.rotulo}
          </Secao>
        ))}
      </nav>
      <a className="botao botao--grande" href={linkZap} target="_blank" rel="noopener" onClick={aoClicarZap}>
        <IconeZap /> Chamar no WhatsApp
      </a>
      <BarrasInfladas className="gaveta__barras" cor="branco" />
    </div>
  );
}

/**
 * O que toda página do site tem em volta: a nav em pílula (sempre à vista, com o WhatsApp), o
 * menu do celular e o rodapé.
 */
export function Moldura({
  loja,
  inicio = false,
  linkZap,
  aoClicarZap,
  children,
}: {
  loja: Loja;
  /** página inicial: links de seção como âncoras */
  inicio?: boolean;
  /** conversa do botão de WhatsApp da nav (na página de um veículo, já fala dele) */
  linkZap?: string;
  /** clique no WhatsApp da nav (na página de um veículo, entra na contagem de cliques) */
  aoClicarZap?: () => void;
  children: React.ReactNode;
}) {
  const raiz = useRef<HTMLDivElement>(null);
  const [rolou, setRolou] = useState(false);
  const [gaveta, setGaveta] = useState(false);
  const fecharGaveta = useCallback(() => setGaveta(false), []);

  const linkLoja = linkWhats(loja.whatsapp, "Olá! Vim pelo site da RC Motos.");
  const local = loja.cidade ? `${loja.cidade}, Piauí` : "Piauí";

  useEffect(() => {
    const el = raiz.current;
    if (!el) return;
    const rolar = () => setRolou(window.scrollY > 24);
    rolar();
    window.addEventListener("scroll", rolar, { passive: true });

    // Âncoras da própria página deslizam até a seção. Fica aqui, e não em `scroll-behavior` no
    // <html>, para a troca de página e o "voltar" do navegador continuarem instantâneos.
    const ancorar = (e: MouseEvent) => {
      if (e.defaultPrevented || e.button !== 0 || e.metaKey || e.ctrlKey || e.shiftKey || e.altKey) return;
      const link = (e.target as Element).closest<HTMLAnchorElement>('a[href^="#"]');
      const id = link?.getAttribute("href")?.slice(1);
      const alvo = id ? document.getElementById(id) : null;
      if (!id || !alvo) return;
      e.preventDefault();
      const parado = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
      alvo.scrollIntoView({ behavior: parado ? "auto" : "smooth" });
      // o foco acompanha, para teclado e leitor de tela seguirem dali
      if (!alvo.hasAttribute("tabindex")) alvo.setAttribute("tabindex", "-1");
      alvo.focus({ preventScroll: true });
    };
    el.addEventListener("click", ancorar);

    // Chegou por um link com âncora (/#vitrine): a rolagem já aconteceu. Sem a âncora no
    // endereço, o "voltar" devolve a página onde a pessoa estava, e não o topo da seção.
    const semAncora = window.setTimeout(() => {
      const { hash, pathname, search } = window.location;
      if (hash.length > 1 && document.getElementById(decodeURIComponent(hash.slice(1)))) {
        window.history.replaceState(null, "", pathname + search);
      }
    }, 300);
    return () => {
      window.removeEventListener("scroll", rolar);
      el.removeEventListener("click", ancorar);
      window.clearTimeout(semAncora);
    };
  }, []);

  return (
    <div ref={raiz} className="site">
      <a href="#conteudo" className="pulo">
        Pular para o conteúdo
      </a>

      <header className="nav" data-rolou={rolou || undefined}>
        <div className="nav__pilula">
          <Marca inicio={inicio} />
          <nav className="nav__links" aria-label="Seções do site">
            {SECOES.map((s) => (
              <Secao key={s.id} id={s.id} inicio={inicio} className="nav__link">
                {s.rotulo}
              </Secao>
            ))}
          </nav>
          <a className="botao nav__zap" href={linkZap ?? linkLoja} target="_blank" rel="noopener" onClick={aoClicarZap}>
            <IconeZap />
            WhatsApp
          </a>
          <button
            type="button"
            className="redondo nav__mais"
            aria-expanded={gaveta}
            aria-controls="gaveta"
            aria-label="Abrir menu"
            onClick={() => setGaveta(true)}
          >
            <span aria-hidden>+</span>
          </button>
        </div>
      </header>

      {gaveta && <Gaveta inicio={inicio} linkZap={linkZap ?? linkLoja} aoClicarZap={aoClicarZap} aoFechar={fecharGaveta} />}

      <main id="conteudo" tabIndex={-1}>
        {children}
      </main>

      <footer className="rodape">
        <div className="rodape__lema">
          <Image className="rodape__logo" src="/logo.png" alt="" width={132} height={132} />
          <p className="display rodape__frase">
            Deus <span>é fiel.</span>
          </p>
        </div>
        <div className="rodape__base">
          <div className="rodape__empresa">
            <p className="rodape__onde">
              <Barras /> RC Motos · motos e carros seminovos em {local}
            </p>
            <p>© {new Date().getFullYear()} RC Motos</p>
            {/* só o que a loja configurou (LOJA_RAZAO_SOCIAL, LOJA_CNPJ): nada é inventado */}
            {(loja.razaoSocial || loja.cnpj) && (
              <p>
                {loja.razaoSocial}
                {loja.razaoSocial && loja.cnpj && " · "}
                {loja.cnpj && <span className="rodape__cnpj">CNPJ {loja.cnpj}</span>}
              </p>
            )}
          </div>
          <nav className="rodape__nav" aria-label="Rodapé">
            {SECOES.map((s) => (
              <Secao key={s.id} id={s.id} inicio={inicio}>
                {s.rotulo}
              </Secao>
            ))}
            <Link href="/privacidade">Privacidade</Link>
            {/* sem "Área da equipe": o site é da clientela; a equipe entra pelo endereço do
                sistema (SISTEMA_URL), pelo app instalado no celular ou por /login */}
          </nav>
        </div>
      </footer>

    </div>
  );
}
