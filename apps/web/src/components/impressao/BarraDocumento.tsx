"use client";

/**
 * Ações de um documento emitido (contrato, recibo, termos, notificação): escolher o modelo
 * (quando a biblioteca tem mais de um), imprimir/salvar em PDF e baixar em Word (.docx) já
 * preenchido, para a loja ajustar algo pontual. O Word sai no navegador (lib/docx.ts).
 */

import { usePathname, useRouter, useSearchParams } from "next/navigation";
import { Botao, CLASSE_CAMPO } from "@/components/ui";
import { baixarDocx, gerarDocx } from "@/lib/docx";
import { montarDocumento } from "@/lib/modeloTexto";
import type { OpcaoModelo } from "@/lib/tipos";

const PROVISORIO = "provisorio";

/** Valor do seletor: o id do modelo, ou "provisorio" (o do sistema). */
function chave(id: number | null): string {
  return id === null ? PROVISORIO : String(id);
}

/** Seletor "Modelo": só aparece com mais de uma opção. Trocar recarrega com ?modelo_id= ou
 * ?provisorio=true (o padrão = sem nada, como no link de fora). */
export function SeletorModelo({ opcoes, atual }: { opcoes: OpcaoModelo[]; atual: number | null }) {
  const router = useRouter();
  const caminho = usePathname();
  const busca = useSearchParams();
  if (opcoes.length < 2) return null;

  function escolher(valor: string) {
    const params = new URLSearchParams(busca.toString());
    params.delete("modelo_id");
    params.delete("provisorio");
    const opcao = opcoes.find((o) => chave(o.id) === valor);
    if (opcao && !opcao.padrao) {
      if (opcao.id === null) params.set("provisorio", "true");
      else params.set("modelo_id", String(opcao.id));
    }
    const consulta = params.toString();
    router.replace(consulta ? `${caminho}?${consulta}` : caminho, { scroll: false });
  }

  return (
    <label className="flex min-w-0 flex-1 flex-col gap-1.5 sm:max-w-sm">
      <span className="pl-1 text-sm font-semibold">Modelo</span>
      <select
        value={chave(atual)}
        onChange={(e) => escolher(e.target.value)}
        className={`${CLASSE_CAMPO} seta-selecao truncate pr-11`}
      >
        {opcoes.map((o) => (
          <option key={chave(o.id)} value={chave(o.id)}>
            {o.nome}
            {o.padrao ? " (em uso)" : ""}
            {o.provisorio && o.id !== null ? " — provisório" : ""}
          </option>
        ))}
      </select>
    </label>
  );
}

/** Imprimir/PDF (principal) e Baixar em Word. */
export function AcoesDocumento({
  modelo,
  valores,
  variaveis,
  titulo,
  compacto,
}: {
  modelo: string;
  valores: Record<string, string | null>;
  variaveis: Record<string, string>;
  /** título e nome do arquivo ("Contrato de compra e venda — venda nº 12") */
  titulo: string;
  compacto?: boolean;
}) {
  function baixar() {
    baixarDocx(gerarDocx(montarDocumento(modelo, valores, variaveis), { titulo, compacto }), titulo);
  }
  return (
    <div className="flex flex-wrap gap-2 [&>*]:flex-auto sm:[&>*]:flex-none">
      <Botao tom="secundario" onClick={baixar}>
        Baixar em Word (.docx)
      </Botao>
      <Botao onClick={() => window.print()}>Imprimir / Salvar em PDF</Botao>
    </div>
  );
}
