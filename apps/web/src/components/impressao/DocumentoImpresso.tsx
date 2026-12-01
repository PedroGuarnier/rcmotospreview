/**
 * Documento de modelo com variáveis ({comprador}, {placa}…), pronto para imprimir ou salvar em
 * PDF (A4). Usado pela notificação extrajudicial e pelos documentos da venda (contrato, recibo,
 * termo de garantia). O que não tiver valor sai marcado "[preencher: …]" para completar à mão;
 * a linha "MODELO PROVISÓRIO…" sai em destaque.
 */

const VARIAVEL = /\{(\w+)\}/g;

/** "CNPJ da loja (LOJA_CNPJ)" → "CNPJ da loja" */
function semFonte(descricao: string): string {
  return descricao.replace(/\s*\([^)]*\)\s*$/, "");
}

/** Variáveis usadas no modelo que estão sem valor (descrições, para o aviso de "faltam dados"). */
export function faltando(modelo: string, valores: Record<string, string | null>, variaveis: Record<string, string>) {
  const usadas = [...new Set([...modelo.matchAll(VARIAVEL)].map((m) => m[1]))];
  return usadas.filter((v) => v in variaveis && !valores[v]).map((v) => semFonte(variaveis[v]));
}

/** Linha de assinatura ("______") ou "1. ______" (testemunha): nunca quebra no meio; na tela
 * estreita do celular, o traço é cortado na largura em vez de deixar um pedaço na linha de baixo. */
const SO_TRACO = /^\s*_{5,}\s*$/;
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
  if (SO_TRACO.test(linha)) return <p className="overflow-hidden whitespace-nowrap">{linha}</p>;
  if (linha.startsWith("MODELO PROVISÓRIO")) {
    return (
      <p className="my-1 border-2 border-vermelho px-3 py-2 text-center font-bold uppercase tracking-wide text-vermelho">
        {linha}
      </p>
    );
  }
  const partes: React.ReactNode[] = [];
  let ultimo = 0;
  for (const m of linha.matchAll(VARIAVEL)) {
    partes.push(...semQuebrarTraco(linha.slice(ultimo, m.index), `t${ultimo}`));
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
  partes.push(...semQuebrarTraco(linha.slice(ultimo), `t${ultimo}`));
  // Linha só de maiúsculas ("CONTRATO DE COMPRA E VENDA"): título centralizado.
  const titulo = /^[A-ZÀ-Ý() ]{4,60}$/.test(linha.trim());
  return <p className={titulo ? "my-2 text-center text-lg font-bold tracking-wide" : ""}>{partes}</p>;
}

export function DocumentoImpresso({
  modelo,
  valores,
  variaveis,
  compacto,
}: {
  modelo: string;
  valores: Record<string, string | null>;
  variaveis: Record<string, string>;
  /** letra e espaços menores, para caber numa página A4 (contrato) */
  compacto?: boolean;
}) {
  return (
    <>
      {/* A4 e sem a altura mínima da tela (senão sai uma página em branco no fim) */}
      <style>
        {`@page { size: A4; margin: ${compacto ? "12mm 14mm" : "18mm"}; } @media print { html, body { height: auto !important; min-height: 0 !important; } }`}
      </style>
      <article
        className={`mx-auto max-w-[210mm] rounded-bloco bg-white px-5 py-8 text-black break-words sm:px-[18mm] sm:py-[16mm] print:max-w-none print:rounded-none print:p-0 ${
          compacto ? "text-[14px] leading-snug print:text-[11.5px]" : "text-[15px] leading-relaxed"
        }`}
      >
        {modelo.split("\n").map((linha, i) => (
          <Linha key={i} linha={linha} valores={valores} variaveis={variaveis} />
        ))}
      </article>
    </>
  );
}
