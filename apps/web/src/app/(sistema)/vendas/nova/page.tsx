import { Exigir } from "@/components/Sessao";
import { NovaVenda } from "@/components/venda/NovaVenda";

type Parametros = { searchParams: Promise<{ veiculo?: string | string[] }> };

/** Venda nova: /vendas/nova?veiculo=ID (o botão "Vender" do estoque abre aqui). */
export default async function Pagina({ searchParams }: Parametros) {
  const { veiculo } = await searchParams;
  const id = Number(Array.isArray(veiculo) ? veiculo[0] : veiculo);
  return (
    <Exigir permissao="vendas.registrar">
      <NovaVenda veiculoId={Number.isInteger(id) && id > 0 ? id : null} />
    </Exigir>
  );
}
