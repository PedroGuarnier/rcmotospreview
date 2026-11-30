import type { MetadataRoute } from "next";
import { headers } from "next/headers";
import { ROTAS_DO_SISTEMA, chegouPeloSistema } from "@/lib/enderecos";
import { carregarCatalogo, siteUrl } from "@/lib/vitrine";

// Lido a cada pedido: depende do host, do catálogo (demonstração ou não) e do SITE_URL do ambiente.
export const dynamic = "force-dynamic";

/**
 * Buscadores: o site e as fotos dos anúncios (/arquivos, já públicas e usadas na prévia do link)
 * podem ser lidos; a área da equipe, não. Em demonstração, nada é indexado.
 * Sem SITE_URL o site continua liberado, só não aponta o sitemap (que fica vazio).
 * No endereço do sistema (SISTEMA_URL), nada é indexado e não há sitemap.
 */
export default async function robots(): Promise<MetadataRoute.Robots> {
  if (chegouPeloSistema(await headers())) {
    return { rules: { userAgent: "*", disallow: "/" } };
  }
  const catalogo = await carregarCatalogo();
  if (catalogo?.ilustrativo) {
    return { rules: { userAgent: "*", disallow: "/" } };
  }
  const base = siteUrl();
  return {
    rules: { userAgent: "*", allow: "/", disallow: [...ROTAS_DO_SISTEMA, "/api/"] },
    sitemap: base ? `${base}/sitemap.xml` : undefined,
  };
}
