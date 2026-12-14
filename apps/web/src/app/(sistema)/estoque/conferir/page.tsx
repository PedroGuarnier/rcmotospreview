"use client";

import Link from "next/link";
import useSWR from "swr";
import { ConferirBndv } from "@/components/bndv/Conferir";
import { Exigir } from "@/components/Sessao";
import { Titulo, classeBotao } from "@/components/ui";
import { buscar } from "@/lib/api";
import type { EstoqueBndvOut } from "@/lib/tipos";

/** Estoque › conferir o que veio do BNDV (o sistema anterior). Dono e gerente. */
function Conferir() {
  const { data, mutate } = useSWR<EstoqueBndvOut>("/bndv/estoque", buscar);
  return (
    <>
      <Link href="/estoque" className={`${classeBotao("fantasma", true)} -ml-4 mb-3`}>
        ‹ Estoque
      </Link>
      <Titulo sobre="Veio do sistema antigo (BNDV)">Conferir veículos</Titulo>
      <p className="-mt-4 mb-6 max-w-2xl text-suave lg:-mt-6">
        O BNDV dava estes veículos como em estoque ou em compra. Para cada um: se já está cadastrado aqui, escolha qual
        é (ele ganha a placa); se não está, cadastre; se não está mais na loja, ignore. Nada muda sem você confirmar.
      </p>
      <ConferirBndv lista={data} aoMudar={() => mutate()} />
    </>
  );
}

export default function Pagina() {
  return (
    <Exigir permissao="estoque.editar">
      <Conferir />
    </Exigir>
  );
}
