"use client";

import Link from "next/link";
import useSWR from "swr";
import { AcoesDocumento, AvisoEmissao, SeletorModelo } from "@/components/impressao/BarraDocumento";
import { DocumentoImpresso, faltando as faltandoNoModelo } from "@/components/impressao/DocumentoImpresso";
import { usePode } from "@/components/Sessao";
import { Aviso, Carregando, classeBotao, classeChip } from "@/components/ui";
import { ErroApi, buscar, mensagemDe } from "@/lib/api";
import type { DocumentoVenda as Dados, TipoDocumentoVenda } from "@/lib/tipos";

export type ValoresLoja = Record<"loja" | "cnpj" | "endereco_loja" | "cidade_loja", string | null>;

const OUTROS: Record<TipoDocumentoVenda, string> = {
  contrato: "Contrato",
  recibo: "Recibo",
  garantia: "Termo de garantia",
  responsabilidade: "Termo de responsabilidade",
  devolucao: "Termo de devolução",
};

/** Documento de uma venda (contrato, recibo, termos), pronto para imprimir, salvar em PDF ou
 * baixar em Word. O termo de devolução só existe na venda cancelada. */
export function DocumentoVenda({
  vendaId,
  tipo,
  parte,
  modeloId,
  provisorio,
  loja,
}: {
  vendaId: string;
  tipo: TipoDocumentoVenda;
  parte: string | null;
  /** modelo escolhido no seletor (?modelo_id=); sem ele, o padrão do tipo */
  modeloId: string | null;
  /** ?provisorio=true: o provisório do sistema */
  provisorio: boolean;
  loja: ValoresLoja;
}) {
  const pode = usePode();
  const params = new URLSearchParams();
  if (parte) params.set("parte", parte);
  if (modeloId) params.set("modelo_id", modeloId);
  else if (provisorio) params.set("provisorio", "true");
  const consulta = params.toString();
  const { data: d, error, mutate } = useSWR<Dados>(
    `/vendas/${vendaId}/documentos/${tipo}${consulta ? `?${consulta}` : ""}`,
    buscar,
    { keepPreviousData: true },
  );
  if (error) {
    return (
      <div className="mx-auto max-w-[210mm] space-y-4">
        <Link href="/vendas" className={`${classeBotao("fantasma", true)} -ml-4`}>
          ‹ Vendas
        </Link>
        <Aviso>
          {error instanceof ErroApi && error.status === 404 ? "Venda, recebimento ou modelo não encontrado." : mensagemDe(error)}
        </Aviso>
      </div>
    );
  }
  if (!d) return <Carregando />;

  const valores: Record<string, string | null> = { ...d.valores, ...loja };
  const faltando = faltandoNoModelo(d.modelo, valores, d.variaveis);
  const semEntrega = d.tipo === "responsabilidade" && !d.valores.data_entrega;
  const semDevolucao = d.tipo === "devolucao" && !d.valores.data_devolucao;
  const titulo = `${d.titulo} — venda nº ${d.venda_id}${d.parte_id ? ` (entrada ${d.parte_id})` : ""}`;
  // termos curtos também em letra menor: o fecho e as assinaturas cabem com o texto
  const compacto = tipo === "contrato" || tipo === "responsabilidade" || tipo === "devolucao";

  return (
    <>
      <div className="mx-auto mb-6 max-w-[210mm] space-y-4 print:hidden">
        <Link href={`/estoque/${d.veiculo_id}`} className={`${classeBotao("fantasma", true)} -ml-4`}>
          ‹ Voltar ao veículo
        </Link>
        <nav aria-label="Documentos da venda" className="flex flex-wrap gap-2">
          {(Object.keys(OUTROS) as TipoDocumentoVenda[])
            .filter((t) => (d.tipos.length ? d.tipos.includes(t) : t !== "devolucao" || d.cancelada))
            .map((t) => (
              <Link
                key={t}
                href={`/vendas/${d.venda_id}/documento/${t}`}
                aria-current={t === tipo && !parte ? "page" : undefined}
                className={classeChip(t === tipo && !parte)}
              >
                {OUTROS[t]}
              </Link>
            ))}
        </nav>
        <div className="flex flex-wrap items-end justify-between gap-3">
          <SeletorModelo opcoes={d.opcoes} atual={d.modelo_id} />
          <AcoesDocumento
            modelo={d.modelo}
            valores={valores}
            variaveis={d.variaveis}
            titulo={titulo}
            compacto={compacto}
            emissao={`/vendas/${vendaId}/documentos/${tipo}/emissao${consulta ? `?${consulta}` : ""}`}
            aoEmitir={() => void mutate()}
          />
        </div>
        <AvisoEmissao
          emitido={d.emitido}
          usaEmitido={d.usa_emitido}
          emUso={d.em_uso_nome}
          difere={d.difere_do_em_uso}
          modeloNome={d.modelo_nome}
        />
        {d.cancelada && d.tipo !== "devolucao" && (
          <Aviso>Venda cancelada: este documento é da venda original e fica só para consulta.</Aviso>
        )}
        {d.provisorio && (
          <p className="rounded-bloco bg-amarelo/30 px-5 py-3.5 text-sm">
            <b className="font-semibold">Modelo provisório</b> — rascunho do sistema, para revisar com o advogado da loja.
            {pode("documentos.modelos") ? (
              <>
                {" "}
                O texto do advogado entra em{" "}
                <Link href={`/configuracoes/modelos#${tipo}`} className="font-semibold underline underline-offset-4">
                  Modelos de documentos
                </Link>
                .
              </>
            ) : (
              " O dono ou o gerente coloca o texto do advogado em Modelos de documentos."
            )}
          </p>
        )}
        {semEntrega && (
          <Aviso tom="info">
            A data e a hora da entrega ainda não foram informadas: saem como linha para preencher à mão.{" "}
            <Link href={`/vendas?venda=${d.venda_id}`} className="font-semibold underline underline-offset-4">
              Informar a entrega na venda
            </Link>
            .
          </Aviso>
        )}
        {semDevolucao && (
          <Aviso tom="info">
            Os dados da devolução (data, km, valor devolvido) ainda não foram informados: saem como linha para preencher à
            mão.{" "}
            <Link href={`/vendas?venda=${d.venda_id}`} className="font-semibold underline underline-offset-4">
              Informar a devolução na venda
            </Link>
            .
          </Aviso>
        )}
        {faltando.length > 0 && (
          <p className="rounded-bloco bg-vermelho/10 px-5 py-3.5 text-sm text-vermelho">
            <b className="font-semibold">Faltam dados:</b> {faltando.join("; ")}. Os da loja vêm da configuração do site
            (LOJA_*); os do comprador e do veículo, dos cadastros. Ficam marcados para preencher à mão.
          </p>
        )}
      </div>
      <DocumentoImpresso modelo={d.modelo} valores={valores} variaveis={d.variaveis} compacto={compacto} />
    </>
  );
}
