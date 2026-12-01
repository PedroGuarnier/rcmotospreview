import Link from "next/link";
import useSWR from "swr";
import { buscar } from "@/lib/api";
import { data, moeda } from "@/lib/formato";
import type { PagamentoVenda, Venda } from "@/lib/tipos";
import { MEIO } from "@/lib/venda";

const BOTAO =
  "inline-flex min-h-10 items-center justify-center rounded-full border border-borda bg-white px-4 text-sm font-semibold text-tinta hover:border-azul";

/** Contrato, recibo e termo de garantia da venda (e um recibo por entrada), para imprimir. */
export function DocumentosDaVenda({ vendaId, pagamentos: recebidos }: { vendaId: number; pagamentos?: PagamentoVenda[] }) {
  // Sem as partes (ex.: página do veículo), busca a venda; sem acesso, mostra os três documentos.
  const { data: venda } = useSWR<Venda>(recebidos ? null : `/vendas/${vendaId}`, buscar, {
    revalidateOnFocus: false,
    shouldRetryOnError: false,
  });
  const pagamentos = recebidos ?? venda?.pagamentos;
  const entradas = (pagamentos ?? []).filter((p) => p.tipo === "entrada");
  // Recibo da venda = o que foi pago no ato (entradas e troca). Venda toda financiada ou no
  // carnê não tem recibo da loja (o banco e o Asaas dão o deles).
  const temRecibo = !pagamentos || pagamentos.some((p) => p.tipo === "entrada" || p.tipo === "troca");
  return (
    <div className="space-y-2">
      <div className="flex flex-wrap gap-2">
        <Link href={`/vendas/${vendaId}/documento/contrato`} className={BOTAO}>
          Contrato
        </Link>
        {temRecibo && (
          <Link href={`/vendas/${vendaId}/documento/recibo`} className={BOTAO}>
            Recibo
          </Link>
        )}
        <Link href={`/vendas/${vendaId}/documento/garantia`} className={BOTAO}>
          Termo de garantia
        </Link>
      </div>
      {entradas.length > 0 && (pagamentos ?? []).length > 1 && (
        <p className="flex flex-wrap items-center gap-x-3 gap-y-1 text-sm">
          <span className="text-suave">Recibo por entrada:</span>
          {entradas.map((p) => (
            <Link
              key={p.id}
              href={`/vendas/${vendaId}/documento/recibo?parte=${p.id}`}
              className="font-semibold text-azul hover:underline"
            >
              {moeda(p.valor)}
              {p.meio ? ` (${MEIO[p.meio]})` : ""}
              {p.recebido_em ? ` em ${data(p.recebido_em)}` : ""}
            </Link>
          ))}
        </p>
      )}
    </div>
  );
}

/** Partes do pagamento em lista (detalhe da venda). */
export function PartesDaVenda({ pagamentos }: { pagamentos: PagamentoVenda[] }) {
  return (
    <ul className="space-y-1.5">
      {pagamentos.map((p) => (
        <li key={p.id} className="text-sm">
          {p.tipo === "troca" && p.veiculo_troca_id ? (
            <>
              {p.descricao}{" "}
              <Link href={`/estoque/${p.veiculo_troca_id}`} className="font-semibold text-azul hover:underline">
                ver no estoque
              </Link>
            </>
          ) : (
            p.descricao
          )}
          {p.tipo === "parcelado_loja" && p.total_parcelado && (
            <span className="block text-xs text-suave">Total do carnê: {moeda(p.total_parcelado)}</span>
          )}
        </li>
      ))}
    </ul>
  );
}
