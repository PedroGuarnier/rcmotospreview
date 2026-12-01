"use client";

import Link from "next/link";
import useSWR from "swr";
import { MARCA_PROVISORIO } from "@/components/linha/ConfigLinha";
import { Exigir } from "@/components/Sessao";
import { Aviso, Botao, Carregando } from "@/components/ui";
import { buscar, mensagemDe } from "@/lib/api";
import { data } from "@/lib/formato";
import type { Notificacao as DadosNotificacao } from "@/lib/tipos";

type ValoresLoja = Record<"loja" | "cnpj" | "endereco_loja" | "cidade_loja", string | null>;

const VARIAVEL = /\{(\w+)\}/g;

/** "CNPJ da loja (LOJA_CNPJ)" → "CNPJ da loja" */
function semFonte(descricao: string): string {
  return descricao.replace(/\s*\([^)]*\)\s*$/, "");
}

function Linha({
  linha,
  valores,
  variaveis,
}: {
  linha: string;
  valores: Record<string, string | null>;
  variaveis: Record<string, string>;
}) {
  if (!linha.trim()) return <p aria-hidden className="h-[1em]" />;
  if (linha.includes(MARCA_PROVISORIO)) {
    return (
      <p className="my-1 border-2 border-vermelho px-3 py-2 text-center font-bold uppercase tracking-wide text-vermelho">
        {linha}
      </p>
    );
  }
  const partes: React.ReactNode[] = [];
  let ultimo = 0;
  for (const m of linha.matchAll(VARIAVEL)) {
    partes.push(linha.slice(ultimo, m.index));
    const nome = m[1];
    const valor = valores[nome];
    if (valor) {
      partes.push(<span key={`${nome}-${m.index}`}>{valor}</span>);
    } else if (nome in variaveis) {
      partes.push(
        <mark
          key={`${nome}-${m.index}`}
          className="rounded bg-amarelo/50 px-1 text-tinta print:bg-transparent print:px-0"
        >
          [preencher: {semFonte(variaveis[nome])}]
        </mark>,
      );
    } else {
      partes.push(m[0]);
    }
    ultimo = (m.index ?? 0) + m[0].length;
  }
  partes.push(linha.slice(ultimo));
  // Linha só de maiúsculas ("NOTIFICAÇÃO EXTRAJUDICIAL"): título centralizado.
  const titulo = /^[A-ZÀ-Ý ]{4,60}$/.test(linha.trim());
  return <p className={titulo ? "my-2 text-center text-lg font-bold tracking-wide" : ""}>{partes}</p>;
}

function Conteudo({ vendaId, loja }: { vendaId: string; loja: ValoresLoja }) {
  const { data: n, error } = useSWR<DadosNotificacao>(`/linha/vendas/${vendaId}/notificacao`, buscar);
  if (error) return <Aviso>{mensagemDe(error)}</Aviso>;
  if (!n) return <Carregando />;

  const valores: Record<string, string | null> = { ...n.valores, ...loja };
  const usadas = [...new Set([...n.modelo.matchAll(VARIAVEL)].map((m) => m[1]))];
  const faltando = usadas.filter((v) => v in n.variaveis && !valores[v]).map((v) => n.variaveis[v]);

  return (
    <>
      {/* A4 e sem a altura mínima da tela (senão sai uma página em branco no fim) */}
      <style>
        {"@page { size: A4; margin: 18mm; } @media print { html, body { height: auto !important; min-height: 0 !important; } }"}
      </style>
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

      <article className="mx-auto max-w-[210mm] rounded-2xl bg-white px-6 py-8 text-[15px] leading-relaxed text-black shadow-sm sm:px-[18mm] sm:py-[16mm] print:max-w-none print:rounded-none print:p-0 print:shadow-none">
        {n.modelo.split("\n").map((linha, i) => (
          <Linha key={i} linha={linha} valores={valores} variaveis={n.variaveis} />
        ))}
      </article>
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
