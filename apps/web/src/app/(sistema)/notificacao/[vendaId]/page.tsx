import { Notificacao } from "@/components/linha/Notificacao";
import { obterLoja } from "@/lib/loja";

// Os dados da loja (LOJA_*) são lidos do ambiente a cada pedido, como no site.
export const dynamic = "force-dynamic";

type Parametros = { params: Promise<{ vendaId: string }> };

/** Notificação extrajudicial da transferência não feita, pronta para imprimir ou salvar em PDF. */
export default async function Pagina({ params }: Parametros) {
  const { vendaId } = await params;
  const loja = obterLoja();
  return (
    <Notificacao
      vendaId={vendaId}
      loja={{
        loja: loja.razaoSocial,
        cnpj: loja.cnpj,
        endereco_loja: loja.endereco,
        cidade_loja: loja.cidade,
      }}
    />
  );
}
