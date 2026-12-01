"use client";

import Link from "next/link";
import useSWR from "swr";
import { DocumentoImpresso, faltando as faltandoNoModelo } from "@/components/impressao/DocumentoImpresso";
import { MARCA_PROVISORIO } from "@/components/linha/ConfigLinha";
import { Exigir } from "@/components/Sessao";
import { Aviso, Botao, Carregando } from "@/components/ui";
import { buscar, mensagemDe } from "@/lib/api";
import { data } from "@/lib/formato";
import type { Notificacao as DadosNotificacao } from "@/lib/tipos";

type ValoresLoja = Record<"loja" | "cnpj" | "endereco_loja" | "cidade_loja", string | null>;

function Conteudo({ vendaId, loja }: { vendaId: string; loja: ValoresLoja }) {
  const { data: n, error } = useSWR<DadosNotificacao>(`/linha/vendas/${vendaId}/notificacao`, buscar);
  if (error) return <Aviso>{mensagemDe(error)}</Aviso>;
  if (!n) return <Carregando />;

  const valores: Record<string, string | null> = { ...n.valores, ...loja };
  const faltando = faltandoNoModelo(n.modelo, valores, n.variaveis);

  return (
    <>
      <div className="mb-5 space-y-3 print:hidden">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <Link href={`/estoque/${n.veiculo_id}#linha`} className="text-sm font-semibold text-azul hover:underline">
            ‹ Voltar ao veículo
          </Link>
          <Botao onClick={() => window.print()}>Imprimir / Salvar em PDF</Botao>
        </div>
        {n.provisorio && (
          <p className="rounded-xl bg-amarelo/30 px-4 py-3 text-sm font-semibold">
            {MARCA_PROVISORIO}. Este texto é um rascunho do sistema e precisa da revisão do advogado da loja antes de ser
            usado. O dono troca o modelo em Configurações.
          </p>
        )}
        {n.transferido_em ? (
          <Aviso tom="info">A transferência já foi registrada como feita em {data(n.transferido_em)}.</Aviso>
        ) : (
          !n.vencido && (
            <Aviso tom="info">O prazo de transferência ainda não venceu: vai até {data(n.prazo)}.</Aviso>
          )
        )}
        {faltando.length > 0 && (
          <p className="rounded-xl bg-vermelho/10 px-4 py-3 text-sm text-vermelho">
            <b>Faltam dados:</b> {faltando.join("; ")}. Os da loja vêm da configuração do site (LOJA_*); os do comprador e
            do veículo, dos cadastros. Ficam marcados para preencher à mão.
          </p>
        )}
      </div>

      <DocumentoImpresso modelo={n.modelo} valores={valores} variaveis={n.variaveis} />
    </>
  );
}

export function Notificacao({ vendaId, loja }: { vendaId: string; loja: ValoresLoja }) {
  return (
    <Exigir permissao="linha.pos_venda">
      <Conteudo vendaId={vendaId} loja={loja} />
    </Exigir>
  );
}
