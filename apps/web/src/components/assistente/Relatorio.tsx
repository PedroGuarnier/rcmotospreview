"use client";

import Link from "next/link";
import { useState } from "react";
import type { RelatorioAssistente } from "@/lib/tipos";
import { classeBotao } from "../ui";

/**
 * Tabela completa de um relatório pedido à IA. Os dados vêm da consulta ao banco (não do
 * texto do modelo), então copiar ou baixar leva exatamente o que a tela do sistema mostra.
 */

// Colunas que se entendem sem rótulo no texto para o WhatsApp.
const SEM_ROTULO = new Set([
  "Cliente", "Veículo", "Telefone", "Placa", "Cor", "Situação", "Obs.", "Comprador", "Descrição",
  "Categoria", "Forma",
]);
const NUMERO = /^-?(R\$\s?)?[\d.,]+( km)?$/;
// Colunas que não podem quebrar no meio (telefone, datas, placa).
const INTEIRA = new Set([
  "Telefone", "Desde", "Venda", "Quitado em", "Placa", "Ano", "Data", "Data da venda", "Vencimento",
]);

function textoParaCopiar(r: RelatorioAssistente): string {
  const linhas = r.linhas.map((linha, i) => {
    const partes = linha
      .map((valor, c) => {
        if (!valor) return null;
        const coluna = r.colunas[c] ?? "";
        return c === 0 || SEM_ROTULO.has(coluna) ? valor : `${coluna}: ${valor}`;
      })
      .filter(Boolean);
    return `${i + 1}. ${partes.join(" · ")}`;
  });
  return [`*${r.titulo}*`, r.rodape ?? "", "", ...linhas].join("\n").trim();
}

function celulaCsv(valor: string): string {
  return /[";\n]/.test(valor) ? `"${valor.replaceAll('"', '""')}"` : valor;
}

function baixarCsv(r: RelatorioAssistente) {
  // ";" e BOM: o Excel em português abre direto, com acentos
  const corpo = [r.colunas, ...r.linhas].map((linha) => linha.map(celulaCsv).join(";")).join("\r\n");
  const rodape = r.rodape ? `\r\n\r\n${celulaCsv(r.rodape)}` : "";
  const blob = new Blob([`\uFEFF${corpo}${rodape}\r\n`], { type: "text/csv;charset=utf-8" });
  const nome = r.titulo
    .normalize("NFD")
    .replace(/[\u0300-\u036f]/g, "")
    .toLowerCase()
    .replace(/[^a-z0-9]+/g, "-")
    .replace(/^-|-$/g, "");
  const dia = new Date().toLocaleDateString("sv-SE"); // AAAA-MM-DD, no fuso do aparelho
  const url = URL.createObjectURL(blob);
  const link = document.createElement("a");
  link.href = url;
  link.download = `${nome || "relatorio"}-${dia}.csv`;
  document.body.appendChild(link);
  link.click();
  link.remove();
  setTimeout(() => URL.revokeObjectURL(url), 10_000);
}

export function Relatorio({ relatorio }: { relatorio: RelatorioAssistente }) {
  const [copiado, setCopiado] = useState<"" | "ok" | "falhou">("");
  const vazio = relatorio.linhas.length === 0;
  // coluna numérica (valor, dias, parcelas): alinhada à direita
  const numerica = relatorio.colunas.map((_, c) =>
    relatorio.linhas.some((l) => l[c]) && relatorio.linhas.every((l) => !l[c] || NUMERO.test(l[c])),
  );

  async function copiar() {
    try {
      await navigator.clipboard.writeText(textoParaCopiar(relatorio));
      setCopiado("ok");
    } catch {
      setCopiado("falhou");
    }
    setTimeout(() => setCopiado(""), 2500);
  }

  return (
    <section
      aria-label={relatorio.titulo}
      className="entrar ml-[2.625rem] overflow-hidden rounded-bloco border-[1.5px] border-borda bg-white"
    >
      <header className="flex flex-wrap items-baseline justify-between gap-x-4 gap-y-1 px-4 pt-3 pb-2.5">
        <h3 className="text-base font-bold">{relatorio.titulo}</h3>
        {relatorio.rodape && <p className="num text-sm text-suave">{relatorio.rodape}</p>}
      </header>

      {vazio ? (
        <p className="divisor px-4 py-3 text-sm text-suave">Nenhum item.</p>
      ) : (
        <div className="max-h-[26rem] overflow-auto border-t-[1.5px] border-borda" tabIndex={0} aria-label="Tabela do relatório (role para ver tudo)">
          <table className="w-full border-collapse text-sm">
            <thead className="sticky top-0 bg-gelo text-left">
              <tr>
                <th scope="col" className="px-3 py-2 text-xs font-semibold text-suave">
                  <span className="sr-only">Número</span>
                </th>
                {relatorio.colunas.map((coluna, c) => (
                  <th
                    key={coluna}
                    scope="col"
                    className={`whitespace-nowrap px-3 py-2 text-xs font-semibold uppercase tracking-wide text-suave ${numerica[c] ? "text-right" : ""}`}
                  >
                    {coluna}
                  </th>
                ))}
              </tr>
            </thead>
            <tbody>
              {relatorio.linhas.map((linha, i) => (
                <tr key={i} className="border-t border-borda align-top">
                  <td className="num px-3 py-2 text-xs text-suave">{i + 1}</td>
                  {linha.map((valor, c) => (
                    <td
                      key={c}
                      className={`px-3 py-2 ${c === 0 ? "min-w-40 font-semibold" : ""} ${
                        numerica[c]
                          ? "num whitespace-nowrap text-right"
                          : INTEIRA.has(relatorio.colunas[c] ?? "")
                            ? "whitespace-nowrap"
                            : relatorio.colunas[c] === "Veículo"
                              ? "min-w-48"
                              : "min-w-24"
                      }`}
                    >
                      {valor || <span className="text-suave">—</span>}
                    </td>
                  ))}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}

      <footer className="flex flex-wrap items-center gap-2 border-t-[1.5px] border-borda px-3 py-2.5">
        {!vazio && (
          <>
            <button type="button" onClick={copiar} className={classeBotao("neutro", true)}>
              {copiado === "ok" ? "Copiado" : copiado === "falhou" ? "Não deu para copiar" : "Copiar para o WhatsApp"}
            </button>
            <button type="button" onClick={() => baixarCsv(relatorio)} className={classeBotao("neutro", true)}>
              Baixar planilha
            </button>
          </>
        )}
        {relatorio.tela && (
          <Link href={relatorio.tela} className={classeBotao("fantasma", true)}>
            Abrir {relatorio.tela_nome ?? "a tela"}
          </Link>
        )}
        <span role="status" className="sr-only">
          {copiado === "ok" ? "Relatório copiado" : ""}
        </span>
      </footer>
    </section>
  );
}
