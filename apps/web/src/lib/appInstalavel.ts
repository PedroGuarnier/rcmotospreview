import type { Metadata } from "next";
import { MANIFESTO_DO_SISTEMA } from "./enderecos";

/**
 * Sistema instalável no celular ("Adicionar à tela inicial"): o manifesto e o modo app do iPhone
 * só entram nas páginas do sistema (login e área logada), nunca no site público.
 * Sem service worker: não é preciso para instalar, e assim nada da API fica em cache.
 */
export const METADADOS_DO_APP: Metadata = {
  manifest: MANIFESTO_DO_SISTEMA,
  appleWebApp: { capable: true, title: "RC Motos", statusBarStyle: "black" },
};
