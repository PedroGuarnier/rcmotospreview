/**
 * Ilustração-figurinha do veículo, para quando ainda não há foto: o tipo certo (scooter, trail,
 * sedã, picape...) pela marca/modelo, pintado na cor do cadastro.
 *
 * O desenho mora em `arte.ts` como dados; daqui saem o componente React (site) e o texto SVG
 * (imagem de compartilhamento do next/og). Uma fonte só: os dois nunca divergem.
 * Sem hook nem estado: serve em server e client component.
 */
import { createElement, type ReactElement, type ReactNode } from "react";
import { ALTURA, LARGURA, arteDaSilhueta, corDaPintura, silhuetaDoVeiculo, svgTexto, type Elemento } from "./arte";

export type { Pintura, Silhueta } from "./arte";
export { corDaPintura, silhuetaDoVeiculo } from "./arte";

/** tamanho natural (viewBox) de todas as ilustrações: motos e carros alinham na mesma grade */
export const TAMANHO_ILUSTRACAO = { largura: LARGURA, altura: ALTURA } as const;

type Veiculo = { tipo: "moto" | "carro"; marca: string; modelo: string; cor?: string | null };

/** "stroke-width" → "strokeWidth" (o React quer camelCase nos atributos de apresentação) */
const camel = (nome: string) => nome.replace(/-([a-z])/g, (_, letra: string) => letra.toUpperCase());

function paraReact(el: Elemento, chave: number): ReactNode {
  const props: Record<string, string | number> = { key: chave };
  for (const [k, v] of Object.entries(el.a)) props[camel(k)] = v;
  return createElement(el.t, props, ...(el.filhos ?? []).map(paraReact));
}

export function IlustracaoVeiculo({
  tipo,
  marca,
  modelo,
  cor,
  className,
  titulo,
}: Veiculo & {
  className?: string;
  /** texto alternativo; sem ele a ilustração é decorativa (aria-hidden) */
  titulo?: string;
}): ReactElement {
  const silhueta = silhuetaDoVeiculo({ tipo, marca, modelo });
  const arte = arteDaSilhueta(silhueta, corDaPintura(cor));
  const acessivel = titulo
    ? { role: "img", "aria-label": titulo }
    : { "aria-hidden": true as const, focusable: "false" as const };
  return (
    <svg
      xmlns="http://www.w3.org/2000/svg"
      viewBox={`0 0 ${LARGURA} ${ALTURA}`}
      width="100%"
      className={className}
      data-silhueta={silhueta}
      {...acessivel}
    >
      {titulo ? <title>{titulo}</title> : null}
      {paraReact(arte, 0)}
    </svg>
  );
}

/** mesma arte como string SVG (para o next/og montar a imagem de compartilhamento) */
export function svgDaIlustracao({ tipo, marca, modelo, cor }: Veiculo): string {
  return svgTexto(silhuetaDoVeiculo({ tipo, marca, modelo }), corDaPintura(cor));
}
