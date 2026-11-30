/**
 * Site público e sistema da equipe em endereços separados, servidos pelo mesmo app.
 *
 *   SITE_URL=https://rcmotos.com.br              (vitrine)
 *   SISTEMA_URL=https://sistema.rcmotos.com.br   (equipe)
 *
 * Com os dois preenchidos (e hosts diferentes), o proxy (`src/proxy.ts`) separa pelo host da
 * requisição. Com SISTEMA_URL vazia tudo fica num endereço só, como no desenvolvimento: o site
 * na raiz e o sistema em /login.
 *
 * Sem `next/headers` nem nada do React: este arquivo também roda no proxy.
 */

/**
 * Rotas do sistema: "/login" e as pastas de `src/app/(sistema)`. A lista é montada no build pelo
 * next.config.ts (lendo as pastas), então página nova no sistema entra aqui sem mexer neste arquivo.
 */
export const ROTAS_DO_SISTEMA: string[] = (process.env.ROTAS_DO_SISTEMA ?? "")
  .split(",")
  .filter(Boolean);

/** Manifesto do sistema instalável (src/app/sistema.webmanifest). */
export const MANIFESTO_DO_SISTEMA = "/sistema.webmanifest";

/** O caminho é do sistema? ("/estoque" e "/estoque/12" sim; "/estoques" não.) */
export function rotaDoSistema(caminho: string): boolean {
  if (caminho === MANIFESTO_DO_SISTEMA) return true;
  return ROTAS_DO_SISTEMA.some((rota) => caminho === rota || caminho.startsWith(`${rota}/`));
}

export interface Enderecos {
  site: URL;
  sistema: URL;
}

function lerUrl(valor: string | undefined): URL | null {
  const texto = valor?.trim();
  if (!texto) return null;
  try {
    const url = new URL(texto);
    return url.protocol === "http:" || url.protocol === "https:" ? url : null;
  } catch {
    return null;
  }
}

/**
 * Os dois endereços, se a separação estiver ligada: SITE_URL e SISTEMA_URL válidas e com hosts
 * diferentes (mesmo host nos dois daria redirecionamento em círculo). Senão, null = um endereço só.
 */
export function enderecosSeparados(): Enderecos | null {
  const site = lerUrl(process.env.SITE_URL);
  const sistema = lerUrl(process.env.SISTEMA_URL);
  if (!site || !sistema || site.hostname === sistema.hostname) return null;
  return { site, sistema };
}

/**
 * Host pelo qual a requisição chegou, só o nome (sem porta), em minúsculas.
 *
 * Usa só o cabeçalho Host: o proxy reverso da produção precisa repassá-lo como veio do navegador
 * (o Caddy já faz; no nginx, `proxy_set_header Host $host;`). X-Forwarded-Host é ignorado de
 * propósito: qualquer cliente pode enviá-lo, e a separação não depende dele.
 */
export function hostDe(cabecalhos: Headers): string {
  const host = (cabecalhos.get("host") ?? "").trim().toLowerCase();
  // [::1]:3000 → [::1]; rcmotos.com.br:443 → rcmotos.com.br
  return host.startsWith("[") ? host.slice(0, host.indexOf("]") + 1) : host.split(":")[0];
}

/**
 * Papel do host: "sistema" (SISTEMA_URL), "www" (www. do site: redireciona para o site) ou "site"
 * (o host do site e qualquer outro, como o IP do servidor: recebe o site, que é o seguro).
 */
export function papelDoHost(host: string, enderecos: Enderecos): "sistema" | "www" | "site" {
  if (host === enderecos.sistema.hostname) return "sistema";
  if (host !== enderecos.site.hostname && host === `www.${enderecos.site.hostname}`) return "www";
  return "site";
}

/** Atalho para rotas e páginas: esta requisição chegou pelo endereço do sistema (com a separação ligada)? */
export function chegouPeloSistema(cabecalhos: Headers): boolean {
  const enderecos = enderecosSeparados();
  return enderecos !== null && papelDoHost(hostDe(cabecalhos), enderecos) === "sistema";
}

/** Separação ligada e a requisição NÃO veio pelo endereço do sistema (site, www, IP...). */
export function chegouForaDoSistema(cabecalhos: Headers): boolean {
  const enderecos = enderecosSeparados();
  return enderecos !== null && papelDoHost(hostDe(cabecalhos), enderecos) !== "sistema";
}
