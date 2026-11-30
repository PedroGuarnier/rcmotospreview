"use client";

import { useRouter } from "next/navigation";
import { useEffect } from "react";
import { paginaInicial, useEu } from "@/components/Sessao";
import { Carregando } from "@/components/ui";

/**
 * Entrada do sistema: manda para a página inicial do perfil (painel, ou estoque para quem não vê
 * o painel). Sem sessão, a área logada já manda para /login.
 *
 * É o "/" do endereço do sistema (o proxy reescreve) e o início do app instalado no celular.
 */
export default function Inicio() {
  const eu = useEu();
  const router = useRouter();
  useEffect(() => {
    router.replace(paginaInicial(eu));
  }, [eu, router]);
  return <Carregando />;
}
