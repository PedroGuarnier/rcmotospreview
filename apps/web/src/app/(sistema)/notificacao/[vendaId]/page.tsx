import { Notificacao } from "@/components/linha/Notificacao";
import { obterLoja } from "@/lib/loja";

// Os dados da loja (LOJA_*) são lidos do ambiente a cada pedido, como no site.
export const dynamic = "force-dynamic";

type Parametros = {
  params: Promise<{ vendaId: string }>;
  searchParams: Promise<{ modelo_id?: string | string[]; provisorio?: string | string[] }>;
};

const primeiro = (v: string | string[] | undefined) => (Array.isArray(v) ? v[0] : v) ?? null;

/** Notificação extrajudicial da transferência não feita, pronta para imprimir, salvar em PDF ou
 * baixar em Word. ?modelo_id=ID ou ?provisorio=true escolhem o modelo (sem nada, o padrão). */
export default async function Pagina({ params, searchParams }: Parametros) {
  const { vendaId } = await params;
  const busca = await searchParams;
  const modeloId = primeiro(busca.modelo_id);
  const loja = obterLoja();
  return (
    <Notificacao
      vendaId={vendaId}
      escolha={{
        modeloId: modeloId && /^\d+$/.test(modeloId) ? modeloId : null,
        provisorio: primeiro(busca.provisorio) === "true",
      }}
      loja={{
        loja: loja.razaoSocial,
        cnpj: loja.cnpj,
        endereco_loja: loja.endereco,
        cidade_loja: loja.cidade,
      }}
    />
  );
}
