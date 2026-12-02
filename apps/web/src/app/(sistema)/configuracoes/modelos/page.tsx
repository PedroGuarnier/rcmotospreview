import { Biblioteca } from "@/components/modelos/Biblioteca";
import { obterLoja } from "@/lib/loja";

// Os dados da loja (LOJA_*) entram na prévia como nos documentos: lidos do ambiente a cada pedido.
export const dynamic = "force-dynamic";

/** Configurações → Modelos de documentos (dono e gerente): os textos do advogado por tipo de
 * documento, com importação do Word, editor com os campos e prévia. */
export default function Pagina() {
  const loja = obterLoja();
  return (
    <Biblioteca
      loja={{
        loja: loja.razaoSocial,
        cnpj: loja.cnpj,
        endereco_loja: loja.endereco,
        cidade_loja: loja.cidade,
      }}
    />
  );
}
