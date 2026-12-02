import { notFound } from "next/navigation";
import { DocumentoVenda } from "@/components/venda/DocumentoVenda";
import { obterLoja } from "@/lib/loja";
import type { TipoDocumentoVenda } from "@/lib/tipos";

// Os dados da loja (LOJA_*) são lidos do ambiente a cada pedido, como no site.
export const dynamic = "force-dynamic";

const TIPOS: TipoDocumentoVenda[] = ["contrato", "recibo", "garantia", "responsabilidade", "devolucao"];

type Parametros = {
  params: Promise<{ id: string; tipo: string }>;
  searchParams: Promise<{ parte?: string | string[]; modelo_id?: string | string[]; provisorio?: string | string[] }>;
};

const primeiro = (v: string | string[] | undefined) => (Array.isArray(v) ? v[0] : v) ?? null;

/** Contrato, recibo (da venda ou de uma entrada: ?parte=ID), termo de garantia, termo de
 * responsabilidade e termo de devolução (venda cancelada), para imprimir ou baixar em Word.
 * ?modelo_id=ID ou ?provisorio=true escolhem o modelo (sem nada, o padrão do tipo). */
export default async function Pagina({ params, searchParams }: Parametros) {
  const { id, tipo } = await params;
  const { parte, modelo_id, provisorio } = await searchParams;
  const modeloId = primeiro(modelo_id);
  if (!TIPOS.includes(tipo as TipoDocumentoVenda) || !/^\d+$/.test(id)) notFound();
  const loja = obterLoja();
  return (
    <DocumentoVenda
      vendaId={id}
      tipo={tipo as TipoDocumentoVenda}
      parte={primeiro(parte)}
      modeloId={modeloId && /^\d+$/.test(modeloId) ? modeloId : null}
      provisorio={primeiro(provisorio) === "true"}
      loja={{
        loja: loja.razaoSocial,
        cnpj: loja.cnpj,
        endereco_loja: loja.endereco,
        cidade_loja: loja.cidade,
      }}
    />
  );
}
