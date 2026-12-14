"use client";

import Link from "next/link";
import { ImportarBndv } from "@/components/bndv/Importar";
import { Exigir, usePode } from "@/components/Sessao";
import { Titulo, classeBotao } from "@/components/ui";

/** Clientes › importar do BNDV (o sistema anterior): clientes, compras antigas e o estoque de lá. */
function Importar() {
  const pode = usePode();
  return (
    <>
      <Link href="/clientes" className={`${classeBotao("fantasma", true)} -ml-4 mb-3`}>
        ‹ Clientes
      </Link>
      <Titulo sobre="Sistema antigo">Importar do BNDV</Titulo>
      <ImportarBndv conferir={pode("estoque.editar")} />
    </>
  );
}

export default function Pagina() {
  return (
    <Exigir permissao="bndv.importar">
      <Importar />
    </Exigir>
  );
}
