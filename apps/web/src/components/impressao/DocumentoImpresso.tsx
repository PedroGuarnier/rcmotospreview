/**
 * Documento de modelo com variáveis ({comprador}, {placa}…), pronto para imprimir ou salvar em
 * PDF (A4). Usado pela notificação extrajudicial, pelos documentos da venda (contrato, recibo,
 * termos) e pela prévia do editor de modelos. O que não tiver valor sai marcado "[preencher: …]"
 * para completar à mão; `**trecho**` sai em negrito; a linha "MODELO PROVISÓRIO…" sai em destaque.
 * A leitura do texto é a mesma do Word (.docx): lib/modeloTexto.ts.
 */

import { inicioDoFecho, montarDocumento, type Paragrafo, type Trecho } from "@/lib/modeloTexto";

export { faltando } from "@/lib/modeloTexto";

/** Linha de assinatura ("______") ou "1. ______" (testemunha): nunca quebra no meio; na tela
 * estreita do celular, o traço é cortado na largura em vez de deixar um pedaço na linha de baixo. */
const TRACO_NUMERADO = /(\d+\.\s*_{3,})/;
const SEM_QUEBRA = "inline-block max-w-full overflow-hidden whitespace-nowrap align-bottom";

function semQuebrarTraco(texto: string, chave: string): React.ReactNode[] {
  return texto.split(TRACO_NUMERADO).map((pedaco, i) =>
    i % 2 === 1 ? (
      <span key={`${chave}-${i}`} className={SEM_QUEBRA}>
        {pedaco}
      </span>
    ) : (
      pedaco
    ),
  );
}

function Pedaco({ t, chave }: { t: Trecho; chave: string }) {
  const conteudo =
    t.tipo === "preencher" ? (
      <mark className="rounded bg-amarelo/50 px-1 text-tinta print:bg-transparent print:px-0">{t.texto}</mark>
    ) : t.tipo === "valor" ? (
      // valor de várias linhas (observações da devolução): as quebras ficam
      /\n/.test(t.texto) ? <span className="whitespace-pre-line">{t.texto}</span> : t.texto
    ) : (
      semQuebrarTraco(t.texto, chave)
    );
  return t.negrito ? <strong className="font-bold">{conteudo}</strong> : <>{conteudo}</>;
}

function ParagrafoImpresso({ p, i }: { p: Paragrafo; i: number }) {
  if (p.tipo === "vazio") return <p aria-hidden className="h-[1em]" />;
  if (p.tipo === "traco") return <p className="overflow-hidden whitespace-nowrap">{p.texto}</p>;
  if (p.tipo === "provisorio")
    return (
      <p className="my-1 border-2 border-vermelho px-3 py-2 text-center font-bold uppercase tracking-wide text-vermelho">
        {p.texto}
      </p>
    );
  // \t do Word e espaços seguidos ("(   ) CRLV"): como foram escritos (pre-wrap só nessa
  // linha, para não mexer no resto)
  const tab = p.trechos.some((t) => t.tipo === "texto" && /\t| {2,}/.test(t.texto));
  return (
    <p
      className={`${p.tipo === "titulo" ? "my-2 break-after-avoid text-center text-lg font-bold tracking-wide" : ""} ${
        tab ? "whitespace-pre-wrap [tab-size:4]" : ""
      }`}
    >
      {p.trechos.map((t, j) => (
        <Pedaco key={j} t={t} chave={`${i}-${j}`} />
      ))}
    </p>
  );
}

export function DocumentoImpresso({
  modelo,
  valores,
  variaveis,
  compacto,
  semPagina,
}: {
  modelo: string;
  valores: Record<string, string | null>;
  variaveis: Record<string, string>;
  /** letra e espaços menores, para caber numa página A4 (contrato) */
  compacto?: boolean;
  /** prévia dentro de outra tela: sem as regras de página de impressão */
  semPagina?: boolean;
}) {
  const paragrafos = montarDocumento(modelo, valores, variaveis);
  const fecho = inicioDoFecho(paragrafos);
  return (
    <>
      {/* A4 e sem a altura mínima da tela (senão sai uma página em branco no fim) */}
      {!semPagina && (
        <style>
          {`@page { size: A4; margin: ${compacto ? "12mm 14mm" : "18mm"}; } @media print { html, body { height: auto !important; min-height: 0 !important; } }`}
        </style>
      )}
      <article
        className={`mx-auto max-w-[210mm] rounded-bloco bg-white text-black break-words print:max-w-none print:rounded-none print:p-0 ${
          semPagina ? "px-5 py-6 sm:px-8 sm:py-8" : "px-5 py-8 sm:px-[18mm] sm:py-[16mm]"
        } ${
          compacto ? "text-[14px] leading-snug print:text-[11.5px]" : "text-[15px] leading-relaxed"
        }`}
      >
        {fecho < 0 ? (
          paragrafos.map((p, i) => <ParagrafoImpresso key={i} p={p} i={i} />)
        ) : (
          <>
            {paragrafos.slice(0, fecho).map((p, i) => (
              <ParagrafoImpresso key={i} p={p} i={i} />
            ))}
            {/* local e data, assinaturas e testemunhas: a quebra de página não separa */}
            <div className="break-inside-avoid">
              {paragrafos.slice(fecho).map((p, i) => (
                <ParagrafoImpresso key={fecho + i} p={p} i={fecho + i} />
              ))}
            </div>
          </>
        )}
      </article>
    </>
  );
}
