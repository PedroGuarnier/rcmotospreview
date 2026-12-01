"use client";

import Link from "next/link";
import { useEffect, useState } from "react";
import useSWR from "swr";
import { Exigir } from "@/components/Sessao";
import { Aviso, Carregando, Titulo, Vazio } from "@/components/ui";
import { buscar, mensagemDe } from "@/lib/api";
import { cpfCnpj, telefone } from "@/lib/formato";
import type { Cliente } from "@/lib/tipos";

/** Clientes (compradores): busca por nome, CPF/CNPJ ou telefone; a ficha tem compras e documentos. */
function Clientes() {
  const [texto, setTexto] = useState("");
  const [busca, setBusca] = useState("");
  useEffect(() => {
    const t = setTimeout(() => setBusca(texto.trim()), 300);
    return () => clearTimeout(t);
  }, [texto]);
  const { data, error } = useSWR<Cliente[]>(
    `/clientes${busca ? `?busca=${encodeURIComponent(busca)}` : ""}`,
    buscar,
    { keepPreviousData: true },
  );

  return (
    <>
      <Titulo sobre="Quem comprou na loja">Clientes</Titulo>
      <input
        type="search"
        value={texto}
        onChange={(e) => setTexto(e.target.value)}
        placeholder="Buscar por nome, CPF/CNPJ ou telefone…"
        aria-label="Buscar clientes"
        className="mb-5 min-h-11 w-full rounded-full border border-borda bg-white px-5 text-[15px] focus:border-azul focus:outline-none focus:ring-2 focus:ring-azul/20"
      />
      {error && <Aviso>{mensagemDe(error)}</Aviso>}
      {!data && !error && <Carregando />}
      {data && data.length === 0 && (
        <Vazio>{busca ? `Nenhum cliente com “${busca}”.` : "Nenhum cliente cadastrado ainda: eles entram ao registrar uma venda."}</Vazio>
      )}
      {data && data.length > 0 && (
        <>
          <p className="mb-3 text-sm text-suave">
            {busca ? `${data.length} encontrados` : "Em ordem alfabética"}
            {data.length >= 30 && " · mostrando os 30 primeiros; busque para achar os outros"}
          </p>
          <ul className="divide-y divide-borda overflow-hidden rounded-2xl border border-borda bg-white">
            {data.map((c) => (
              <li key={c.id}>
                <Link href={`/clientes/${c.id}`} className="flex flex-wrap items-center justify-between gap-x-4 gap-y-1 px-4 py-3 hover:bg-gelo">
                  <b className="min-w-0 truncate">{c.nome}</b>
                  <span className="num text-sm text-suave">
                    {[c.telefone && telefone(c.telefone), c.cpf_cnpj && cpfCnpj(c.cpf_cnpj)].filter(Boolean).join(" · ") ||
                      "Sem telefone"}
                  </span>
                </Link>
              </li>
            ))}
          </ul>
        </>
      )}
    </>
  );
}

export default function Pagina() {
  return (
    <Exigir permissao="clientes.ver">
      <Clientes />
    </Exigir>
  );
}
