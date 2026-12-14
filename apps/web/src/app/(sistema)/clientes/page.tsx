"use client";

import Link from "next/link";
import { useEffect, useState } from "react";
import useSWR from "swr";
import { Exigir, usePode } from "@/components/Sessao";
import { Aviso, CLASSE_CAMPO, Carregando, Titulo, Vazio, classeBotao } from "@/components/ui";
import { buscar, mensagemDe } from "@/lib/api";
import { cpfCnpj, telefone } from "@/lib/formato";
import type { Cliente } from "@/lib/tipos";

/** Clientes (compradores): busca por nome, CPF/CNPJ ou telefone; a ficha tem compras e documentos. */
function Clientes() {
  const pode = usePode();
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
      <Titulo
        sobre="Quem comprou na loja"
        acoes={
          pode("bndv.importar") && (
            <Link href="/clientes/importar" className={classeBotao("neutro")}>
              Importar do BNDV
            </Link>
          )
        }
      >
        Clientes
      </Titulo>
      <input
        type="search"
        value={texto}
        onChange={(e) => setTexto(e.target.value)}
        placeholder="Buscar por nome, CPF/CNPJ, telefone ou placa…"
        aria-label="Buscar clientes"
        className={`${CLASSE_CAMPO} mb-6 sm:max-w-xl`}
      />
      {error && <Aviso>{mensagemDe(error)}</Aviso>}
      {!data && !error && <Carregando />}
      {data && data.length === 0 && (
        <Vazio>{busca ? `Nenhum cliente com “${busca}”.` : "Nenhum cliente cadastrado ainda: eles entram ao registrar uma venda."}</Vazio>
      )}
      {data && data.length > 0 && (
        <>
          <p className="mb-3 pl-1 text-sm text-suave">
            {busca ? `${data.length} encontrados` : "Em ordem alfabética"}
            {data.length >= 30 && " · mostrando os 30 primeiros; busque para achar os outros"}
          </p>
          <ul className="superficie lista-pontilhada px-2 py-2 sm:px-4 sm:py-3 lg:px-6">
            {data.map((c) => (
              <li key={c.id} className="py-1">
                <Link
                  href={`/clientes/${c.id}`}
                  className="flex min-h-11 flex-wrap items-center justify-between gap-x-4 gap-y-1 rounded-bloco px-3 py-3 transition-colors hover:bg-gelo sm:px-4"
                >
                  <span className="min-w-0 truncate font-semibold">{c.nome}</span>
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
