/*
 * Peças visuais repetidas nas telas de gestão, financeiro e cobrança (painel, financeiro,
 * despesas, cobrança, metas…). Seguem o "Sistema visual" de components/ui.tsx.
 */

/** Título de cartão/seção dentro da página: display condensada (Anton), 26px no celular e 28px acima. */
export const TITULO_SECAO = "titulo-display text-[26px] sm:text-[28px]";

/** Linha clicável de lista dentro de um cartão com pad-cartao: o realce do hover passa um pouco
 * da margem do texto, em bloco de 20px. Use com a lista em "lista-pontilhada". */
export const LINHA_CLICAVEL = "-mx-3 rounded-bloco px-3 transition-colors hover:bg-gelo";

/** Link pequeno de ação no canto de um cartão ("Relatório", "Ver todos"): pílula fantasma, 44px no celular.
 * -mx-3 compensa o respiro da pílula dos dois lados: alinha à direita na linha do título e à esquerda
 * quando quebra para a linha de baixo (celular). */
export const LINK_CANTO =
  "-mx-3 inline-flex min-h-11 shrink-0 items-center rounded-full px-3 text-sm font-medium text-azul transition-colors hover:bg-azul/10 lg:min-h-9";

/** Valor grande de um cartão de número, sempre numa linha só: o tamanho acompanha a largura do cartão
 * (o cartão precisa da classe `@container`) e o comprimento do texto. Na Anton, "R$ 99.999,99" mede
 * 5,34em, "R$ 216.414,96" 5,52em e "R$ 1.234.567,89" 6,45em: daí 18,5cqi, 18cqi e 14cqi. Abaixo de 26px
 * (o mínimo da Anton) o número sai em DM Sans 600, mais largo: 1/1,25 do tamanho. Teto de 34px; "30 no celular"
 * e "30 sempre" limitam a 30px. Classes escritas por inteiro para o Tailwind encontrar. */
const ENCAIXE = {
  curto: {
    base: "@max-[141px]:font-sans @max-[141px]:font-semibold @max-[141px]:normal-case @max-[141px]:tracking-normal @max-[141px]:!text-[length:clamp(13px,14.5cqi,22px)]",
    "34": "text-[length:clamp(26px,18.5cqi,34px)]",
    "30 no celular": "text-[length:clamp(26px,18.5cqi,30px)] sm:text-[length:clamp(26px,18.5cqi,34px)]",
    "30 sempre": "text-[length:clamp(26px,18.5cqi,30px)]",
  },
  medio: {
    base: "@max-[145px]:font-sans @max-[145px]:font-semibold @max-[145px]:normal-case @max-[145px]:tracking-normal @max-[145px]:!text-[length:clamp(13px,14cqi,22px)]",
    "34": "text-[length:clamp(26px,18cqi,34px)]",
    "30 no celular": "text-[length:clamp(26px,18cqi,30px)] sm:text-[length:clamp(26px,18cqi,34px)]",
    "30 sempre": "text-[length:clamp(26px,18cqi,30px)]",
  },
  longo: {
    base: "@max-[186px]:font-sans @max-[186px]:font-semibold @max-[186px]:normal-case @max-[186px]:tracking-normal @max-[186px]:!text-[length:clamp(13px,11cqi,22px)]",
    "34": "text-[length:clamp(26px,14cqi,34px)]",
    "30 no celular": "text-[length:clamp(26px,14cqi,30px)] sm:text-[length:clamp(26px,14cqi,34px)]",
    "30 sempre": "text-[length:clamp(26px,14cqi,30px)]",
  },
};
export type TetoValor = "34" | "30 no celular" | "30 sempre";
export function valorEncaixado(valor: string, teto: TetoValor = "34"): string {
  const e = ENCAIXE[valor.length <= 12 ? "curto" : valor.length === 13 ? "medio" : "longo"];
  return `titulo-display num whitespace-nowrap leading-none ${e.base} ${e[teto]}`;
}

/** Número de destaque (painel, financeiro, despesas): rótulo pequeno, valor na display. */
export function Numero({
  rotulo,
  valor,
  detalhe,
  destaque,
  largo,
  cor = "",
  className = "",
}: {
  rotulo: string;
  valor: string;
  detalhe?: string;
  /** cor do valor (ex.: text-verde no lucro, text-vermelho no prejuízo) */
  cor?: string;
  /** navy com texto branco (o número principal da tela) */
  destaque?: boolean;
  /** ocupa a linha inteira no celular (grade de 2 colunas) */
  largo?: boolean;
  className?: string;
}) {
  return (
    <div
      className={`@container flex min-w-0 flex-col rounded-cartao ${largo ? "p-5" : "p-4"} sm:p-6 lg:p-7 ${
        destaque ? "superficie-destaque fundo-escuro" : "superficie"
      } ${largo ? "col-span-2 lg:col-span-1" : ""} ${className}`}
    >
      <p className={`sobre ${destaque ? "text-amarelo" : "text-suave"}`}>{rotulo}</p>
      <p className={`mt-3 ${valorEncaixado(valor, largo ? "30 no celular" : "34")} ${cor}`}>{valor}</p>
      {detalhe && <p className={`mt-2 text-xs ${destaque ? "text-nevoa" : "text-suave"}`}>{detalhe}</p>}
    </div>
  );
}
