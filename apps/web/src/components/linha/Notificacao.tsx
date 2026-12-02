"use client";

import Link from "next/link";
import useSWR from "swr";
import { AcoesDocumento, AvisoEmissao, SeletorModelo } from "@/components/impressao/BarraDocumento";
import { DocumentoImpresso, faltando as faltandoNoModelo } from "@/components/impressao/DocumentoImpresso";
import { MARCA_PROVISORIO } from "@/components/linha/ConfigLinha";
import { Exigir, usePode } from "@/components/Sessao";
import { Aviso, Carregando, classeBotao } from "@/components/ui";
import { buscar, mensagemDe } from "@/lib/api";
import { data } from "@/lib/formato";
import type { Notificacao as DadosNotificacao } from "@/lib/tipos";

type ValoresLoja = Record<"loja" | "cnpj" | "endereco_loja" | "cidade_loja", string | null>;

/** ?modelo_id=ID ou ?provisorio=true: o modelo escolhido no seletor (sem nada, o padrão). */
export type EscolhaModelo = { modeloId: string | null; provisorio: boolean };

function Conteudo({ vendaId, loja, escolha }: { vendaId: string; loja: ValoresLoja; escolha: EscolhaModelo }) {
  const pode = usePode();
  const consulta = escolha.modeloId
    ? `?modelo_id=${escolha.modeloId}`
    : escolha.provisorio
      ? "?provisorio=true"
      : "";
  const { data: n, error, mutate } = useSWR<DadosNotificacao>(`/linha/vendas/${vendaId}/notificacao${consulta}`, buscar, {
    keepPreviousData: true,
  });
  if (error) return <Aviso>{mensagemDe(error)}</Aviso>;
  if (!n) return <Carregando />;

  const valores: Record<string, string | null> = { ...n.valores, ...loja };
  const faltando = faltandoNoModelo(n.modelo, valores, n.variaveis);

  return (
    <>
      <div className="mx-auto mb-6 max-w-[210mm] space-y-4 print:hidden">
        <Link href={`/estoque/${n.veiculo_id}#linha`} className={`${classeBotao("fantasma", true)} -ml-4`}>
          ‹ Voltar ao veículo
        </Link>
        <div className="flex flex-wrap items-end justify-between gap-3">
          <SeletorModelo opcoes={n.opcoes} atual={n.modelo_id} />
          <AcoesDocumento
            modelo={n.modelo}
            valores={valores}
            variaveis={n.variaveis}
            titulo={`Notificação extrajudicial — venda nº ${n.venda_id}`}
            emissao={`/linha/vendas/${vendaId}/notificacao/emissao${consulta}`}
            aoEmitir={() => void mutate()}
          />
        </div>
        <AvisoEmissao
          emitido={n.emitido}
          usaEmitido={n.usa_emitido}
          emUso={n.em_uso_nome}
          difere={n.difere_do_em_uso}
          modeloNome={n.modelo_nome}
        />
        {n.provisorio && (
          <p className="rounded-bloco bg-amarelo/30 px-5 py-3.5 text-sm">
            {MARCA_PROVISORIO}. Este texto é um rascunho do sistema e precisa da revisão do advogado da loja antes de ser
            usado.{" "}
            {pode("documentos.modelos") ? (
              <>
                O texto do advogado entra em{" "}
                <Link href="/configuracoes/modelos#notificacao" className="font-semibold underline underline-offset-4">
                  Modelos de documentos
                </Link>
                .
              </>
            ) : (
              "O dono ou o gerente coloca o texto do advogado em Modelos de documentos."
            )}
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
          <p className="rounded-bloco bg-vermelho/10 px-5 py-3.5 text-sm text-vermelho">
            <b className="font-semibold">Faltam dados:</b> {faltando.join("; ")}. Os da loja vêm da configuração do site (LOJA_*); os do comprador e
            do veículo, dos cadastros. Ficam marcados para preencher à mão.
          </p>
        )}
      </div>

      {/* as linhas de assinatura (____) quebram no celular em vez de empurrar a página para o lado */}
      <div className="[overflow-wrap:anywhere] print:[overflow-wrap:normal]">
        <DocumentoImpresso modelo={n.modelo} valores={valores} variaveis={n.variaveis} />
      </div>
    </>
  );
}

export function Notificacao({
  vendaId,
  loja,
  escolha,
}: {
  vendaId: string;
  loja: ValoresLoja;
  escolha: EscolhaModelo;
}) {
  return (
    <Exigir permissao="linha.pos_venda">
      <Conteudo vendaId={vendaId} loja={loja} escolha={escolha} />
    </Exigir>
  );
}
