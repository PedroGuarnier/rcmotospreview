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

const nextConfig: NextConfig = {
  // Gera .next/standalone: imagem Docker pequena, sem node_modules inteiro.
  output: "standalone",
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
