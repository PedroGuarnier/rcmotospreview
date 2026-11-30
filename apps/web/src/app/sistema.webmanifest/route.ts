import type { MetadataRoute } from "next";

/**
 * Manifesto do sistema instalável (ligado só nas páginas do sistema; ver lib/appInstalavel.ts).
 * Rota própria em vez de app/manifest.ts, que entraria em todas as páginas, inclusive no site.
 * Com o sistema em endereço próprio, o proxy manda quem pedir pelo site para o endereço do sistema.
 */
export function GET() {
  const manifesto: MetadataRoute.Manifest = {
    id: "/inicio",
    name: "RC Motos — Sistema",
    short_name: "RC Motos",
    description: "Sistema da RC Motos: estoque, vendas, comissões e painel.",
    lang: "pt-BR",
    // /inicio abre o painel (ou a página inicial do perfil) e, sem sessão, o login
    start_url: "/inicio",
    scope: "/",
    display: "standalone",
    background_color: "#0A0940",
    theme_color: "#0A0940",
    icons: [
      { src: "/icones/sistema-192.png", sizes: "192x192", type: "image/png", purpose: "any" },
      { src: "/icones/sistema-512.png", sizes: "512x512", type: "image/png", purpose: "any" },
      { src: "/icones/sistema-maskable-192.png", sizes: "192x192", type: "image/png", purpose: "maskable" },
      { src: "/icones/sistema-maskable-512.png", sizes: "512x512", type: "image/png", purpose: "maskable" },
    ],
  };
  return Response.json(manifesto, { headers: { "content-type": "application/manifest+json" } });
}
