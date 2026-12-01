"use client";

import Link from "next/link";
import useSWR from "swr";
import { DocumentoImpresso, faltando as faltandoNoModelo } from "@/components/impressao/DocumentoImpresso";
import { Aviso, Botao, Carregando, classeBotao } from "@/components/ui";
import { ErroApi, buscar, mensagemDe } from "@/lib/api";
import type { DocumentoVenda as Dados, TipoDocumentoVenda } from "@/lib/tipos";

export type ValoresLoja = Record<"loja" | "cnpj" | "endereco_loja" | "cidade_loja", string | null>;

const OUTROS: Record<TipoDocumentoVenda, string> = {
  contrato: "Contrato",
  recibo: "Recibo",
  garantia: "Termo de garantia",
};

/** Contrato, recibo ou termo de garantia de uma venda, pronto para imprimir ou salvar em PDF. */
export function DocumentoVenda({
  vendaId,
  tipo,
  parte,
  loja,
}: {
  vendaId: string;
  tipo: TipoDocumentoVenda;
  parte: string | null;
  loja: ValoresLoja;
}) {
  const caminho = `/vendas/${vendaId}/documentos/${tipo}${parte ? `?parte=${encodeURIComponent(parte)}` : ""}`;
  const { data: d, error } = useSWR<Dados>(caminho, buscar);
  if (error) {
    return (
      <Aviso>
        {error instanceof ErroApi && error.status === 404 ? "Venda ou recebimento não encontrado." : mensagemDe(error)}
      </Aviso>
    );
  }
  if (!d) return <Carregando />;

  const valores: Record<string, string | null> = { ...d.valores, ...loja };
  const faltando = faltandoNoModelo(d.modelo, valores, d.variaveis);

  return (
    <>
      <div className="mx-auto mb-6 max-w-[210mm] space-y-4 print:hidden">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <Link href={`/estoque/${d.veiculo_id}`} className={`${classeBotao("fantasma", true)} -ml-4`}>
            ‹ Voltar ao veículo
          </Link>
          <Botao onClick={() => window.print()}>Imprimir / Salvar em PDF</Botao>
        </div>
        <nav aria-label="Documentos da venda" className="flex flex-wrap gap-2">
          {(Object.keys(OUTROS) as TipoDocumentoVenda[]).map((t) => (
            <Link
              key={t}
              href={`/vendas/${d.venda_id}/documento/${t}`}
              aria-current={t === tipo && !parte ? "page" : undefined}
              className={`inline-flex min-h-11 items-center rounded-full border-[1.5px] px-4 text-sm font-medium transition-colors lg:min-h-9 ${
                t === tipo && !parte
                  ? "border-azul bg-azul text-white"
                  : "border-borda bg-white text-tinta hover:border-tinta"
              }`}
            >
              {OUTROS[t]}
            </Link>
          ))}
        </nav>
        {d.cancelada && <Aviso>Esta venda foi cancelada: o documento é só para consulta.</Aviso>}
        {d.provisorio && (
          <p className="rounded-bloco bg-amarelo/30 px-5 py-3.5 text-sm font-semibold">
            MODELO PROVISÓRIO — revisar com o advogado da loja. Este texto é um rascunho do sistema; o dono troca o modelo
            em Configurações.
          </p>
        )}
        {faltando.length > 0 && (
          <p className="rounded-bloco bg-vermelho/10 px-5 py-3.5 text-sm text-vermelho">
            <b className="font-semibold">Faltam dados:</b> {faltando.join("; ")}. Os da loja vêm da configuração do site (LOJA_*); os do comprador e
            do veículo, dos cadastros. Ficam marcados para preencher à mão.
          </p>
        )}
      </div>
      <DocumentoImpresso modelo={d.modelo} valores={valores} variaveis={d.variaveis} compacto={tipo === "contrato"} />
    </>
  );
}
