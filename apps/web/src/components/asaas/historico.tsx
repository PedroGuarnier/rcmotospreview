"use client";
/*
 * Peças da tela "Histórico do Asaas" (espelho da conta, só leitura; a conta de TI até liberar
 * para a equipe, depois dono, gerente e financeiro).
 */
import Link from "next/link";
import { useState } from "react";
import { Etiqueta, Resumo } from "@/components/ui";
import { data, mesCurto, mesLongo, moeda, moedaCurta } from "@/lib/formato";
import type { AsaasCobranca, AsaasMes, GrupoAsaas } from "@/lib/tipos";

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
              <Link href={`/vendas?venda=${c.venda_id}`} className="text-xs font-semibold text-azul hover:underline">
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

function teto(valor: number): number {
  if (valor <= 0) return 1;
  const base = 10 ** Math.floor(Math.log10(valor));
  return [1, 2, 2.5, 5, 10].map((m) => m * base).find((v) => v >= valor) ?? 10 * base;
}

const COR_RECEBIDO = "var(--color-azul)";
const COR_A_RECEBER = "var(--color-tinta)";

/** Mês a mês: o que entrou nos 12 meses passados e o que vence (e não foi pago) nos 12 seguintes.
 * Uma coluna por mês; azul = recebido (passado), tinta = a receber (do mês atual em diante). */
export function GraficoAsaas({ meses, mesAtual }: { meses: AsaasMes[]; mesAtual: string }) {
  const [foco, setFoco] = useState<number | null>(null);
  const valor = (m: AsaasMes) => (m.mes < mesAtual ? Number(m.recebido) : Number(m.a_receber));
  const maximo = teto(Math.max(...meses.map(valor), 0));
  const y = (v: number) => ((maximo - v) / maximo) * 100;
  const linhas = [maximo, maximo / 2, 0];
  const atual = meses.findIndex((m) => m.mes === mesAtual);
  const total = (de: "recebido" | "a_receber", passado: boolean) =>
    meses
      .filter((m) => (passado ? m.mes < mesAtual : m.mes >= mesAtual))
      .reduce((soma, m) => soma + Number(m[de]), 0);

  return (
    <figure>
      <figcaption className="mb-4 flex flex-wrap items-center gap-x-5 gap-y-1 text-xs text-suave">
        <span className="inline-flex items-center gap-1.5">
          <i className="inline-block size-2.5 rounded-full" style={{ background: COR_RECEBIDO }} /> Recebido nos
          últimos 12 meses: <b className="num text-tinta">{moeda(total("recebido", true))}</b>
        </span>
        <span className="inline-flex items-center gap-1.5">
          <i className="inline-block size-2.5 rounded-full" style={{ background: COR_A_RECEBER }} /> A receber nos
          próximos 12 meses: <b className="num text-tinta">{moeda(total("a_receber", false))}</b>
        </span>
      </figcaption>
      <div className="flex gap-2">
        <div className="relative h-48 w-12 shrink-0 text-right text-xs text-suave" aria-hidden>
          {linhas.map((v) => (
            <span key={v} className="num absolute right-0 -translate-y-1/2" style={{ top: `${y(v)}%` }}>
              {v === 0 ? "0" : moedaCurta(v).replace("R$ ", "")}
            </span>
          ))}
        </div>
        <div className="relative h-48 flex-1">
          {linhas.map((v) => (
            <i
              key={v}
              aria-hidden
              className={`absolute inset-x-0 block h-px ${v === 0 ? "bg-suave/50" : "bg-borda"}`}
              style={{ top: `${y(v)}%` }}
            />
          ))}
          {atual > 0 && (
            <i
              aria-hidden
              className="absolute inset-y-0 block w-px border-l-[1.5px] border-dashed border-suave/60"
              style={{ left: `${(atual / meses.length) * 100}%` }}
            />
          )}
          <div className="absolute inset-0 flex">
            {meses.map((m, i) => {
              const passado = m.mes < mesAtual;
              const v = valor(m);
              return (
                <button
                  key={m.mes}
                  type="button"
                  onMouseEnter={() => setFoco(i)}
                  onMouseLeave={() => setFoco(null)}
                  onFocus={() => setFoco(i)}
                  onBlur={() => setFoco(null)}
                  aria-label={`${mesLongo(m.mes)}: ${passado ? "recebido" : "a receber"} ${moeda(v)}`}
                  className={`relative min-w-0 flex-1 rounded-bloco outline-offset-0 ${foco === i ? "bg-azul/5" : ""}`}
                >
                  <i
                    className="absolute left-1/2 block w-[60%] max-w-6 -translate-x-1/2 rounded-t"
                    style={{
                      top: `${y(v)}%`,
                      height: `${(v / maximo) * 100}%`,
                      background: passado ? COR_RECEBIDO : COR_A_RECEBER,
                    }}
                  />
                </button>
              );
            })}
          </div>
          {foco !== null && (
            <div
              role="status"
              className="pointer-events-none absolute top-0 z-10 w-48 -translate-x-1/2 rounded-bloco border-[1.5px] border-borda bg-white p-3.5 text-xs"
              style={{ left: `clamp(6rem, ${((foco + 0.5) / meses.length) * 100}%, calc(100% - 6rem))` }}
            >
              <p className="mb-1.5 font-semibold first-letter:uppercase">{mesLongo(meses[foco].mes)}</p>
              {Number(meses[foco].recebido) > 0 && (
                <p className="num flex justify-between gap-2">
                  <span className="text-suave">Recebido</span>
                  <b>{moeda(meses[foco].recebido)}</b>
                </p>
              )}
              {Number(meses[foco].a_receber) > 0 && (
                <p className="num flex justify-between gap-2">
                  <span className="text-suave">{meses[foco].mes < mesAtual ? "Vencido" : "A receber"}</span>
                  <b>{moeda(meses[foco].a_receber)}</b>
                </p>
              )}
              {!Number(meses[foco].recebido) && !Number(meses[foco].a_receber) && <p className="text-suave">Nada</p>}
            </div>
          )}
        </div>
      </div>
      <div className="ml-14 flex overflow-hidden text-center text-[11px] tracking-tight text-suave" aria-hidden>
        {meses.map((m, i) => (
          // 24 colunas: no celular, o rótulo de um mês a cada três; no computador, de um sim e outro não
          <span
            key={m.mes}
            className={`flex min-w-0 flex-1 justify-center whitespace-nowrap pt-1.5 ${
              i % 3 ? "max-sm:invisible" : ""
            } ${i % 2 ? "sm:max-lg:invisible" : ""}`}
          >
            {mesCurto(m.mes).split("/")[0]}
          </span>
        ))}
      </div>
      <details className="group divisor mt-5 pt-2 text-sm">
        <Resumo>Ver em tabela</Resumo>
        <div className="mt-2 w-0 min-w-full overflow-x-auto">
          <table className="num w-full min-w-[360px] text-left text-sm">
            <thead className="text-xs uppercase text-suave">
              <tr className="divisor-baixo">
                <th className="py-2 font-semibold">Mês</th>
                <th className="py-2 text-right font-semibold">Recebido</th>
                <th className="py-2 text-right font-semibold">Em aberto</th>
              </tr>
            </thead>
            <tbody className="lista-pontilhada">
              {meses.map((m) => (
                <tr key={m.mes} className={m.mes === mesAtual ? "font-semibold" : ""}>
                  <td className="py-2">{mesCurto(m.mes)}</td>
                  <td className="py-2 text-right">{Number(m.recebido) ? moeda(m.recebido) : "—"}</td>
                  <td className={`py-2 text-right ${m.mes < mesAtual && Number(m.a_receber) ? "text-vermelho" : ""}`}>
                    {Number(m.a_receber) ? moeda(m.a_receber) : "—"}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </details>
    </figure>
  );
}
