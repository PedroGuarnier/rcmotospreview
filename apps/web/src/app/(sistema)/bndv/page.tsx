"use client";

import { useRouter } from "next/navigation";
import { useEffect } from "react";
import { usePode } from "@/components/Sessao";
import { Carregando } from "@/components/ui";

/** Endereço antigo: a importação foi para Clientes e a conferência para Estoque. */
export default function Pagina() {
  const pode = usePode();
  const router = useRouter();
  const destino = pode("bndv.importar") ? "/clientes/importar" : "/estoque/conferir";
  useEffect(() => {
    router.replace(destino);
  }, [destino, router]);
  return <Carregando />;
}
