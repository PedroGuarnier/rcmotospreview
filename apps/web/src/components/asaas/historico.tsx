/*
 * Peças da tela "Histórico do Asaas" (espelho da conta, só leitura; por enquanto só a TI vê).
 */
import Link from "next/link";
import { Etiqueta } from "@/components/ui";
import { data, moeda } from "@/lib/formato";
import type { AsaasCobranca, GrupoAsaas } from "@/lib/tipos";

export const GRUPO: Record<GrupoAsaas, string> = {
  recebida: "Recebidas",
  a_vencer: "A vencer",
  vencida: "Vencidas",
  estornada: "Estornadas",
  excluida: "Excluídas no Asaas",
  outra: "Outras",
};

export const COR_GRUPO: Record<GrupoAsaas, "verde" | "azul" | "vermelho" | "laranja" | "cinza"> = {
  recebida: "verde",
  a_vencer: "azul",
  vencida: "vermelho",
  estornada: "laranja",
  excluida: "cinza",
  outra: "cinza",
};

const FORMA: Record<string, string> = {
  BOLETO: "Boleto",
  PIX: "Pix",
  CREDIT_CARD: "Cartão",
  DEBIT_CARD: "Débito",
  TRANSFER: "Transferência",
  DEPOSIT: "Depósito",
  UNDEFINED: "Boleto ou Pix",
};

export function forma(valor: string | null): string {
  return valor ? (FORMA[valor] ?? valor) : "—";
}

/** Telefone como veio do Asaas (só dígitos, às vezes com outra máscara) → (86) 99999-0000. */
export function telefoneAsaas(valor: string | null): string {
  if (!valor) return "—";
  const d = valor.replace(/\D/g, "").replace(/^55(?=\d{10,11}$)/, "");
  if (d.length !== 10 && d.length !== 11) return valor;
  return `(${d.slice(0, 2)}) ${d.slice(2, -4)}-${d.slice(-4)}`;
}

/** Uma cobrança: o que é, quando vence, quando foi paga e quanto. */
export function LinhaCobranca({
  c,
  comCliente,
  linkVenda,
}: {
  c: AsaasCobranca;
  /** mostra o nome do cliente (lista geral); na ficha do cliente não precisa */
  comCliente?: boolean;
  /** quem vê as vendas do sistema ganha o link da venda */
  linkVenda?: boolean;
}) {
  const parcela =
    c.numero_parcela && c.total_parcelas
      ? `Parcela ${c.numero_parcela} de ${c.total_parcelas}`
      : c.numero_parcela
        ? `Parcela ${c.numero_parcela}`
        : "Cobrança avulsa";
  return (
    <div className={`grid gap-1.5 py-3.5 sm:grid-cols-[1fr_auto] sm:gap-4 ${c.excluida ? "opacity-60" : ""}`}>
      <div className="min-w-0">
        <p className="flex flex-wrap items-center gap-x-2 gap-y-1">
          {comCliente && c.cliente_id ? (
            <Link
              href={`/historico-asaas/cliente/${encodeURIComponent(c.cliente_id)}`}
              className="min-w-0 max-w-full truncate font-semibold text-azul hover:underline"
            >
              {c.cliente_nome}
            </Link>
          ) : (
            <span className="font-semibold">{parcela}</span>
          )}
          <Etiqueta cor={COR_GRUPO[c.grupo]}>{c.status_texto}</Etiqueta>
          {c.venda_id &&
            (linkVenda ? (
              <Link href={`/vendas/${c.venda_id}`} className="text-xs font-semibold text-azul hover:underline">
                Venda nº {c.venda_id}
              </Link>
            ) : (
              <Etiqueta cor="cinza">Venda nº {c.venda_id}</Etiqueta>
            ))}
        </p>
        <p className="mt-0.5 text-sm text-suave">
          {comCliente && <>{parcela} · </>}
          Vence {data(c.vencimento)}
          {c.pago_em && <> · paga {data(c.pago_em)}</>} · {forma(c.forma)}
        </p>
        {c.descricao && <p className="mt-0.5 line-clamp-2 break-words text-xs text-suave">{c.descricao}</p>}
      </div>
      <div className="flex items-baseline justify-between gap-3 sm:block sm:text-right">
        <b className={`num block font-semibold ${c.grupo === "vencida" ? "text-vermelho" : ""}`}>{moeda(c.valor)}</b>
        {c.link_fatura && (
          <a
            href={c.link_fatura}
            target="_blank"
            rel="noopener noreferrer"
            className="text-xs font-medium text-azul hover:underline"
          >
            Fatura no Asaas ↗
          </a>
        )}
      </div>
    </div>
  );
}
