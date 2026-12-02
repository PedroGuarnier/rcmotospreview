"use client";

import Link from "next/link";
import { useState } from "react";
import useSWR from "swr";
import { Aviso, Botao, Campo, Carregando, Cartao, useAcao } from "@/components/ui";
import { api, buscar, mensagemDe } from "@/lib/api";
import { moeda, percentual, percentualParaApi } from "@/lib/formato";
import type { ConfigVenda as Config } from "@/lib/tipos";
import { parcelaPrice } from "@/lib/venda";

// Só para mostrar a conta na tela; não é dado da loja.
const EXEMPLO = { valor: 1000000, parcelas: 10 }; // R$ 10.000,00 em 10×

function Crediario({ c, aoSalvar }: { c: Config; aoSalvar: (c: Config) => void }) {
  const [taxa, setTaxa] = useState(() => Number(c.crediario_taxa_mes).toLocaleString("pt-BR"));
  const [dias, setDias] = useState(c.garantia_dias?.toString() ?? "");
  const [km, setKm] = useState(c.garantia_km?.toString() ?? "");
  const [cobertura, setCobertura] = useState(c.garantia_cobertura ?? "");
  const [salvo, setSalvo] = useState(false);
  const acao = useAcao();
  const taxaApi = percentualParaApi(taxa);
  const taxaInvalida = taxa.trim() !== "" && (taxaApi === null || Number(taxaApi) > 10);
  const parcela = taxaApi !== null ? parcelaPrice(EXEMPLO.valor, Number(taxaApi), EXEMPLO.parcelas) : null;

  function salvar(e: React.FormEvent) {
    e.preventDefault();
    if (taxaApi === null) return;
    setSalvo(false);
    acao.executar(async () => {
      aoSalvar(
        await api<Config>("/configuracoes/venda", {
          metodo: "PUT",
          corpo: {
            crediario_taxa_mes: taxaApi,
            garantia_dias: dias ? Number(dias) : null,
            garantia_km: km ? Number(km) : null,
            garantia_cobertura: cobertura.trim() || null,
          },
        }),
      );
      setSalvo(true);
    });
  }

  return (
    <form onSubmit={salvar} className="space-y-4">
      <div>
        <h3 className="text-lg font-semibold">Crediário (parcelado na loja)</h3>
        <p className="mt-1 text-sm text-suave">
          Juros ao mês da venda parcelada na loja, pela Tabela Price. Com 0, as parcelas são sem juros. Cada venda guarda a
          taxa do dia; mudar aqui não altera carnês já criados.
        </p>
      </div>
      <Campo
        rotulo="Taxa do crediário (% ao mês)"
        inputMode="decimal"
        className="sm:max-w-xs"
        value={taxa}
        onChange={(e) => {
          setSalvo(false);
          setTaxa(e.target.value.replace(/[^\d.,]/g, ""));
        }}
        dica={taxaInvalida ? "Informe um percentual de 0 a 10, com até duas casas." : undefined}
      />
      {parcela !== null && (
        <p className="num rounded-bloco bg-gelo px-5 py-3.5 text-sm">
          Exemplo ilustrativo: {moeda(EXEMPLO.valor / 100)} em {EXEMPLO.parcelas}× ={" "}
          <b className="font-semibold">{moeda(parcela / 100)}</b> por mês ({moeda((parcela * EXEMPLO.parcelas) / 100)} no total
          {Number(taxaApi) > 0 ? `, ${percentual(taxaApi ?? 0)} ao mês` : ", sem juros"}).
        </p>
      )}

      <div className="divisor mt-8 pt-6">
        <h3 className="text-lg font-semibold">Garantia</h3>
        <p className="mt-1 text-sm text-suave">
          Vai no termo de garantia e no contrato, contada da entrega. Deixe dias ou km vazio se não usar; com os dois
          vazios, a loja não dá garantia contratual: o contrato diz que vale a garantia legal do Código de Defesa do
          Consumidor e não sai termo de garantia. Confirme o prazo e a cobertura com o advogado da loja.
        </p>
      </div>
      <div className="grid grid-cols-2 items-end gap-4 sm:max-w-md">
        <Campo
          rotulo="Dias"
          inputMode="numeric"
          value={dias}
          onChange={(e) => {
            setSalvo(false);
            setDias(e.target.value.replace(/\D/g, "").slice(0, 4));
          }}
        />
        <Campo
          rotulo="Km (o que vier primeiro)"
          inputMode="numeric"
          value={km}
          onChange={(e) => {
            setSalvo(false);
            setKm(e.target.value.replace(/\D/g, "").slice(0, 7));
          }}
        />
      </div>
      <Campo
        rotulo="O que a garantia cobre"
        placeholder="Ex.: motor e câmbio"
        maxLength={300}
        value={cobertura}
        onChange={(e) => {
          setSalvo(false);
          setCobertura(e.target.value);
        }}
      />
      <Aviso>{acao.erro}</Aviso>
      {salvo && <Aviso tom="info">Salvo. Vale para as vendas registradas a partir de agora.</Aviso>}
      <Botao type="submit" ocupado={acao.ocupado} disabled={taxaApi === null || taxaInvalida}>
        Salvar crediário e garantia
      </Botao>
    </form>
  );
}

/** Configurações da venda (só o dono): crediário e garantia. Os modelos dos documentos ficam
 * na biblioteca (Configurações → Modelos de documentos). */
export function ConfigVenda() {
  const { data, error, mutate } = useSWR<Config>("/configuracoes/venda", buscar);
  if (error) return <Aviso>{mensagemDe(error)}</Aviso>;
  if (!data) return <Carregando />;

  return (
    <Cartao className="pad-cartao">
      <h2 className="titulo-display text-[26px] sm:text-[28px]">Venda: crediário e garantia</h2>
      <div className="mt-6">
        <Crediario c={data} aoSalvar={(c) => mutate(c, { revalidate: false })} />
      </div>
      <h3 className="divisor mt-8 pt-6 text-lg font-semibold">Contrato, recibo, termos e notificação</h3>
      <p className="mt-1 text-sm text-suave">
        Os textos dos documentos (os do advogado da loja) ficam em{" "}
        <Link href="/configuracoes/modelos" className="font-semibold underline">
          Modelos de documentos
        </Link>
        .
      </p>
    </Cartao>
  );
}
