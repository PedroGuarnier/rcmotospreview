import { notFound } from "next/navigation";
import { DocumentoVenda } from "@/components/venda/DocumentoVenda";
import { obterLoja } from "@/lib/loja";
import type { TipoDocumentoVenda } from "@/lib/tipos";

// Os dados da loja (LOJA_*) são lidos do ambiente a cada pedido, como no site.
export const dynamic = "force-dynamic";

const TIPOS: TipoDocumentoVenda[] = ["contrato", "recibo", "garantia", "responsabilidade", "devolucao"];

type Parametros = {
  params: Promise<{ id: string; tipo: string }>;
  searchParams: Promise<{ parte?: string | string[] }>;
};

/** Contrato, recibo (da venda ou de uma entrada: ?parte=ID), termo de garantia, termo de
 * responsabilidade e termo de devolução (venda cancelada), para imprimir. */
export default async function Pagina({ params, searchParams }: Parametros) {
  const { id, tipo } = await params;
  const { parte } = await searchParams;
  if (!TIPOS.includes(tipo as TipoDocumentoVenda) || !/^\d+$/.test(id)) notFound();
  const loja = obterLoja();
  return (
    <DocumentoVenda
      vendaId={id}
      tipo={tipo as TipoDocumentoVenda}
      parte={(Array.isArray(parte) ? parte[0] : parte) ?? null}
      loja={{
        loja: loja.razaoSocial,
        cnpj: loja.cnpj,
        endereco_loja: loja.endereco,
        cidade_loja: loja.cidade,
      }}
    />
  );
}
