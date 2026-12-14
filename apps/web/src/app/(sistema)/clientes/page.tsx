"use client";

import Link from "next/link";
import { useEffect, useMemo, useState } from "react";
import useSWR from "swr";
import { Exigir, usePode } from "@/components/Sessao";
import { Aviso, CLASSE_CAMPO, Carregando, Titulo, Vazio, classeBotao } from "@/components/ui";
import { buscar, mensagemDe } from "@/lib/api";
import { cpfCnpj, telefone } from "@/lib/formato";
import type { Cliente } from "@/lib/tipos";

const LETRAS = [..."ABCDEFGHIJKLMNOPQRSTUVWXYZ", "#"];

/** letra do índice: sem acento ("Ávila" fica no A); o que não começa por letra vai para "#" */
function letraDe(nome: string): string {
  const primeira = nome.trim().normalize("NFD").replace(/[̀-ͯ]/g, "").charAt(0).toUpperCase();
  return primeira >= "A" && primeira <= "Z" ? primeira : "#";
}

const ordem = new Intl.Collator("pt-BR", { sensitivity: "base", numeric: true });

function agrupar(clientes: Cliente[]): [string, Cliente[]][] {
  const grupos = new Map<string, Cliente[]>();
  for (const c of [...clientes].sort((a, b) => ordem.compare(a.nome, b.nome))) {
    const letra = letraDe(c.nome);
    grupos.set(letra, [...(grupos.get(letra) ?? []), c]);
  }
  return LETRAS.filter((l) => grupos.has(l)).map((l) => [l, grupos.get(l)!]);
}

/** Iniciais no círculo (só palavras que começam por letra: "Maria (exemplo)" vira "M") */
function iniciais(nome: string): string {
  const palavras = nome.split(" ").filter((p) => /^\p{L}/u.test(p));
  const primeira = palavras[0]?.[0] ?? "";
  const ultima = palavras.length > 1 ? (palavras[palavras.length - 1][0] ?? "") : "";
  return (primeira + ultima).toUpperCase() || "?";
}

function LinhaCliente({ c }: { c: Cliente }) {
  const cidade = c.cidade ? (c.uf ? `${c.cidade}/${c.uf}` : c.cidade) : null;
  const detalhes = [c.telefone && telefone(c.telefone), cidade].filter(Boolean);
  return (
    <li>
      <Link
        href={`/clientes/${c.id}`}
        className="flex min-h-14 items-center gap-3 rounded-bloco px-2 py-2.5 transition-colors hover:bg-gelo sm:px-3"
      >
        <span
          aria-hidden
          className="grid size-10 shrink-0 place-items-center rounded-full bg-nevoa/40 text-sm font-semibold text-tinta"
        >
          {iniciais(c.nome)}
        </span>
        <span className="min-w-0 flex-1">
          <span className="block truncate font-semibold leading-snug">{c.nome}</span>
          <span className="num block truncate text-sm text-suave">
            {detalhes.length ? detalhes.join(" · ") : c.cpf_cnpj ? cpfCnpj(c.cpf_cnpj) : "Sem telefone"}
          </span>
        </span>
        <span aria-hidden className="text-xl text-suave/60">
          ›
        </span>
      </Link>
    </li>
  );
}

/**
 * Clientes (compradores), de A a Z: todos os nomes, separados por letra, com o índice para pular
 * de letra. A busca (nome, CPF/CNPJ, telefone ou placa comprada no BNDV) continua no topo.
 */
function Clientes() {
  const pode = usePode();
  const [texto, setTexto] = useState("");
  const [busca, setBusca] = useState("");
  useEffect(() => {
    const t = setTimeout(() => setBusca(texto.trim()), 300);
    return () => clearTimeout(t);
  }, [texto]);
  const { data, error } = useSWR<Cliente[]>(
    `/clientes?todos=true${busca ? `&busca=${encodeURIComponent(busca)}` : ""}`,
    buscar,
    { keepPreviousData: true },
  );
  const grupos = useMemo(() => (data ? agrupar(data) : []), [data]);
  const comClientes = new Set(grupos.map(([l]) => l));

  function irPara(letra: string) {
    document.getElementById(`letra-${letra}`)?.scrollIntoView({ behavior: "smooth", block: "start" });
  }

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

      {/* busca + índice de letras: presos no topo ao rolar (no celular, abaixo do cabeçalho) */}
      <div className="sticky top-[calc(max(0.5rem,env(safe-area-inset-top))+3.25rem)] z-20 -mx-4 bg-gelo/95 px-4 pb-3 pt-2 backdrop-blur sm:-mx-6 sm:px-6 lg:top-0 lg:-mx-10 lg:px-10 lg:pt-4">
        <input
          type="search"
          value={texto}
          onChange={(e) => setTexto(e.target.value)}
          placeholder="Nome, CPF/CNPJ, telefone ou placa…"
          aria-label="Buscar clientes"
          className={CLASSE_CAMPO}
        />
        {!busca && grupos.length > 0 && (
          <nav
            aria-label="Pular para a letra"
            className="mt-3 grid grid-cols-[repeat(14,minmax(0,1fr))] gap-1 sm:flex sm:flex-wrap"
          >
            {LETRAS.map((l) => {
              const tem = comClientes.has(l);
              return (
                <button
                  key={l}
                  type="button"
                  disabled={!tem}
                  onClick={() => irPara(l)}
                  aria-label={l === "#" ? "Nomes que não começam por letra" : `Letra ${l}`}
                  className={`grid h-8 place-items-center rounded-full text-sm font-semibold transition-colors sm:w-8 ${
                    tem ? "text-tinta hover:bg-amarelo" : "text-suave/40"
                  }`}
                >
                  {l}
                </button>
              );
            })}
          </nav>
        )}
      </div>

      {error && <Aviso>{mensagemDe(error)}</Aviso>}
      {!data && !error && <Carregando />}
      {data && data.length === 0 && (
        <Vazio>
          {busca ? `Nenhum cliente com “${busca}”.` : "Nenhum cliente cadastrado ainda: eles entram ao registrar uma venda."}
        </Vazio>
      )}
      {data && data.length > 0 && (
        <>
          <p className="mb-3 mt-2 pl-1 text-sm text-suave">
            {busca
              ? `${data.length} ${data.length === 1 ? "encontrado" : "encontrados"}`
              : `${data.length} ${data.length === 1 ? "cliente" : "clientes"}, de A a Z`}
          </p>
          <div className="space-y-4">
            {grupos.map(([letra, lista]) => (
              <section
                key={letra}
                id={`letra-${letra}`}
                aria-label={letra === "#" ? "Outros" : `Letra ${letra}`}
                className="superficie scroll-mt-56 px-2 py-3 sm:px-4 lg:scroll-mt-36 lg:px-5"
              >
                <h2 className="titulo-display mb-1 flex items-baseline gap-2 px-2 text-[28px] leading-none sm:px-3">
                  {letra}
                  <span className="font-sans text-sm font-normal tracking-normal text-suave">{lista.length}</span>
                </h2>
                <ul className="gap-x-6 lg:columns-2 [&>li]:break-inside-avoid">
                  {lista.map((c) => (
                    <LinhaCliente key={c.id} c={c} />
                  ))}
                </ul>
              </section>
            ))}
          </div>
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
