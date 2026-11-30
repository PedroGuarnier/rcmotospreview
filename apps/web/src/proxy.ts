import { NextResponse, type NextRequest } from "next/server";
import { enderecosSeparados, hostDe, papelDoHost, rotaDoSistema } from "@/lib/enderecos";

/**
 * Separa o site público e o sistema da equipe pelo host (ver src/lib/enderecos.ts).
 * Sem SISTEMA_URL (desenvolvimento), não faz nada: um endereço só, sistema em /login.
 *
 * Códigos:
 * - 308 (permanente) só para www → site: é o endereço canônico de sempre, e o buscador junta os dois.
 * - 307 (temporário) entre site e sistema: depende de configuração (SITE_URL/SISTEMA_URL), que
 *   ainda pode mudar; um 308 ficaria guardado no navegador e continuaria mandando para o endereço
 *   antigo. Também preserva o método (POST continua POST).
 */
export function proxy(request: NextRequest) {
  const enderecos = enderecosSeparados();
  if (!enderecos) return NextResponse.next();

  const { pathname, search } = request.nextUrl;
  const para = (base: URL, status: 307 | 308) =>
    NextResponse.redirect(new URL(pathname + search, base.origin), status);

  const papel = papelDoHost(hostDe(request.headers), enderecos);

  if (papel === "www") return para(enderecos.site, 308);

  if (papel === "site") {
    // site, IP do servidor ou host desconhecido: recebem o site; o sistema fica no endereço dele
    return rotaDoSistema(pathname) ? para(enderecos.sistema, 307) : NextResponse.next();
  }

  // Endereço do sistema: nada aqui vai para buscador (páginas, API e fotos).
  let resposta: NextResponse;
  if (pathname === "/") {
    // painel (ou a página inicial do perfil), ou /login sem sessão: decide a área logada, como hoje
    resposta = NextResponse.rewrite(new URL("/inicio", request.url));
  } else if (pathname === "/sitemap.xml") {
    resposta = new NextResponse("O sitemap fica no endereço do site.", { status: 404 });
  } else if (rotaDoSistema(pathname) || compartilhado(pathname)) {
    resposta = NextResponse.next();
  } else {
    resposta = para(enderecos.site, 307); // vitrine, /veiculo/*, /privacidade, endereço desconhecido
  }
  resposta.headers.set("X-Robots-Tag", "noindex, nofollow");
  return resposta;
}

/**
 * Servido nos dois endereços: repasse para a API (sessão do sistema, contagem do site), fotos
 * (aparecem no site e nas prévias de link), imagens de prévia, ícones e arquivos da raiz
 * (logo.png, icon.png, robots.txt — o robots responde conforme o host).
 */
function compartilhado(caminho: string): boolean {
  return (
    /^\/(api|arquivos|og|icones|_next)(\/|$)/.test(caminho) ||
    /^\/[^/]+\.[a-z0-9]+$/i.test(caminho) // um arquivo na raiz
  );
}

export const config = {
  // Tudo, menos os arquivos do build (JS/CSS) e o otimizador de imagens.
  matcher: ["/((?!_next/static|_next/image).*)"],
};
