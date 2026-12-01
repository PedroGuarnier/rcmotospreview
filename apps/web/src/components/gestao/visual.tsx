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

/** Número de destaque (painel, financeiro, despesas): rótulo pequeno, valor na display. */
export function Numero({
  rotulo,
  valor,
  detalhe,
  destaque,
  largo,
  className = "",
}: {
  rotulo: string;
  valor: string;
  detalhe?: string;
  /** navy com texto branco (o número principal da tela) */
  destaque?: boolean;
  /** ocupa a linha inteira no celular (grade de 2 colunas) */
  largo?: boolean;
  className?: string;
}) {
  return (
    <div
      className={`flex min-w-0 flex-col rounded-cartao ${largo ? "p-5" : "p-4"} sm:p-6 lg:p-7 ${
        destaque ? "superficie-destaque fundo-escuro" : "superficie"
      } ${largo ? "col-span-2 lg:col-span-1" : ""} ${className}`}
    >
      <p className={`sobre ${destaque ? "text-amarelo" : "text-suave"}`}>{rotulo}</p>
      <p
        className={`titulo-display mt-3 break-words leading-none ${
          largo
            ? "text-[30px] sm:text-[34px]"
            : // meia largura: display a 26px (o mínimo da Anton); no celular bem estreito (< 380px) não cabe
              // R$ 99.999,99, e o número sai em DM Sans 600 de 20px
              "text-[26px] max-[379px]:font-sans max-[379px]:text-[20px] max-[379px]:font-semibold max-[379px]:normal-case max-[379px]:tracking-normal sm:text-[34px]"
        }`}
      >
        {valor}
      </p>
      {detalhe && <p className={`mt-2 text-xs ${destaque ? "text-nevoa" : "text-suave"}`}>{detalhe}</p>}
    </div>
  );
}
