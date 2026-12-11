import { readdirSync } from "node:fs";
import path from "node:path";
import type { NextConfig } from "next";

/**
 * Rotas do sistema da equipe, lidas das pastas de src/app/(sistema) (grupos "(x)" entram pelo
 * conteúdo; "[x]", "_x" e "@x" ficam de fora). Vão para o build em ROTAS_DO_SISTEMA e são usadas
 * pelo proxy (sistema e site em endereços separados) e pelo robots.txt. Página nova no sistema
 * entra sozinha; só /login fica fora do grupo.
 */
function rotasDoSistema(pasta: string): string[] {
  return readdirSync(pasta, { withFileTypes: true })
    .filter((item) => item.isDirectory())
    .flatMap((item) => {
      if (/^\(.+\)$/.test(item.name)) return rotasDoSistema(path.join(pasta, item.name));
      return /^[[_@]/.test(item.name) ? [] : [`/${item.name}`];
    });
}

const ROTAS_DO_SISTEMA = ["/login", ...rotasDoSistema(path.join(__dirname, "src/app/(sistema)"))];

// --- Segurança: cabeçalhos em todas as respostas (site, sistema, /api, fotos, /og, manifesto) ---
// O HSTS fica no proxy reverso (Caddy, ver infra/caddy/Caddyfile): só faz sentido sobre HTTPS.
// Nada de CSP completa (scripts/estilos): só frame-ancestors, que impede abrir o site ou o
// sistema dentro de iframe de outro endereço (clickjacking) sem arriscar quebrar o Next.
const CABECALHOS_DE_SEGURANCA = [
  { key: "X-Content-Type-Options", value: "nosniff" },
  { key: "Referrer-Policy", value: "strict-origin-when-cross-origin" },
  // Sem câmera ao vivo (fotos vêm do seletor de arquivos) nem localização. Microfone só no
  // próprio endereço: o assistente de IA ouve áudio (iframe de fora continua sem).
  {
    key: "Permissions-Policy",
    value: "camera=(), microphone=(self), geolocation=(), payment=(), usb=(), browsing-topics=()",
  },
  { key: "Content-Security-Policy", value: "frame-ancestors 'none'" },
  { key: "X-Frame-Options", value: "DENY" }, // navegadores antigos que não leem frame-ancestors
];

const nextConfig: NextConfig = {
  // Gera .next/standalone: imagem Docker pequena, sem node_modules inteiro.
  output: "standalone",
  // --- Segurança
  poweredByHeader: false,
  async headers() {
    return [{ source: "/:caminho*", headers: CABECALHOS_DE_SEGURANCA }];
  },
  env: { ROTAS_DO_SISTEMA: ROTAS_DO_SISTEMA.sort().join(",") },
  // Fontes (.woff: o gerador de imagem não lê woff2) e logo das imagens de compartilhamento.
  outputFileTracingIncludes: {
    "/og/**": [
      "./node_modules/@fontsource/anton/files/anton-latin-400-normal.woff",
      "./node_modules/@fontsource/b612/files/b612-latin-700-normal.woff",
      "./public/logo.png",
    ],
  },
  turbopack: {
    rules: {
      "*.css": {
        loaders: ["@tailwindcss/turbopack"],
        as: "*.css",
      },
    },
  },
};

export default nextConfig;
