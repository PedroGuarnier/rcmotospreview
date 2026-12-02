import Link from "next/link";
import useSWR from "swr";
import { Etiqueta, classeBotao } from "@/components/ui";
import { buscar } from "@/lib/api";
import { data, moeda } from "@/lib/formato";
import type { PagamentoVenda, Venda } from "@/lib/tipos";
import { MEIO } from "@/lib/venda";

const BOTAO = classeBotao("neutro", true);

/** Os documentos da venda, para imprimir ou baixar em Word: contrato, recibo (e um por entrada),
 * termo de garantia e termo de responsabilidade. Na venda cancelada, o termo de devolução vem
 * em destaque e os da venda original continuam acessíveis, marcados "venda cancelada". */
export function DocumentosDaVenda({
  vendaId,
  pagamentos: recebidos,
  cancelada: canceladaRecebida,
  temGarantia: temGarantiaRecebido,
}: {
  vendaId: number;
  pagamentos?: PagamentoVenda[];
  cancelada?: boolean;
  /** a loja dá garantia contratual (sem ela, não há termo de garantia) */
  temGarantia?: boolean;
}) {
  // Sem as partes (ex.: página do veículo), busca a venda; sem acesso, mostra os da venda ativa.
  const { data: venda } = useSWR<Venda>(recebidos ? null : `/vendas/${vendaId}`, buscar, {
    revalidateOnFocus: false,
    shouldRetryOnError: false,
  });
  const pagamentos = recebidos ?? venda?.pagamentos;
  const cancelada = canceladaRecebida ?? venda?.status === "cancelada";
  const temGarantia = temGarantiaRecebido ?? venda?.tem_garantia ?? true;
  const entradas = (pagamentos ?? []).filter((p) => p.tipo === "entrada");
  // Recibo da venda = o que foi pago no ato (entradas e troca). Venda toda financiada ou no
  // carnê não tem recibo da loja (o banco e o Asaas dão o deles).
  const temRecibo = !pagamentos || pagamentos.some((p) => p.tipo === "entrada" || p.tipo === "troca");
  const documentos = (
    <>
      <div className="flex flex-wrap gap-2">
        <Link href={`/vendas/${vendaId}/documento/contrato`} className={BOTAO}>
          Contrato
        </Link>
        {temRecibo && (
          <Link href={`/vendas/${vendaId}/documento/recibo`} className={BOTAO}>
            Recibo
          </Link>
        )}
        {temGarantia && (
          <Link href={`/vendas/${vendaId}/documento/garantia`} className={BOTAO}>
            Termo de garantia
          </Link>
        )}
        <Link href={`/vendas/${vendaId}/documento/responsabilidade`} className={BOTAO}>
          Termo de responsabilidade
        </Link>
      </div>
      {entradas.length > 0 && (pagamentos ?? []).length > 1 && (
        <p className="flex flex-wrap items-center gap-x-3 gap-y-1 text-sm">
          <span className="text-suave">Recibo por entrada:</span>
          {entradas.map((p) => (
            <Link
              key={p.id}
              href={`/vendas/${vendaId}/documento/recibo?parte=${p.id}`}
              className="inline-flex min-h-11 items-center text-azul underline underline-offset-4 lg:min-h-0"
            >
              {moeda(p.valor)}
              {p.meio ? ` (${MEIO[p.meio]})` : ""}
              {p.recebido_em ? ` em ${data(p.recebido_em)}` : ""}
            </Link>
          ))}
        </p>
      )}
    </>
  );

  if (!cancelada) return <div className="space-y-3">{documentos}</div>;
  return (
    <div className="space-y-3">
      <Link href={`/vendas/${vendaId}/documento/devolucao`} className={classeBotao("primario", true)}>
        Termo de devolução
      </Link>
      <div className="rounded-bloco bg-gelo px-4 py-3.5 sm:px-5">
        <p className="mb-2.5 flex flex-wrap items-center gap-2 text-sm text-suave">
          Da venda original <Etiqueta cor="vermelho">venda cancelada</Etiqueta>
        </p>
        <div className="space-y-3">{documentos}</div>
      </div>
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
              <Link href={`/estoque/${p.veiculo_troca_id}`} className="text-azul underline underline-offset-4">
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
