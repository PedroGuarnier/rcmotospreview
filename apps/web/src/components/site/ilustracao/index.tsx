/**
 * STUB PROVISÓRIO — será substituído pela versão do ilustrador na integração.
 * Mesmo contrato (exportações e tipos); o desenho aqui é só uma forma qualquer na cor do veículo.
 */

export type Silhueta =
  | "moto-street"
  | "moto-scooter"
  | "moto-trail"
  | "moto-esportiva"
  | "moto-custom"
  | "carro-hatch"
  | "carro-sedan"
  | "carro-suv"
  | "carro-picape";

type Base = { tipo: "moto" | "carro"; marca: string; modelo: string };

export function silhuetaDoVeiculo(v: Base): Silhueta {
  return v.tipo === "moto" ? "moto-street" : "carro-hatch";
}

const CORES: Record<string, string> = {
  vermelh: "#D7262B",
  pret: "#1B1A3A",
  branc: "#FFFFFF",
  prat: "#C3C7D1",
  cinz: "#8A8FA0",
  azul: "#2D5BE3",
  amarel: "#ECD02F",
  verde: "#2E9E5B",
  vinho: "#7A1734",
  laranj: "#F08A24",
};

export function corDaPintura(cor: string | null | undefined): { pintura: string; detalhe: string; nome: string | null } {
  const texto = (cor ?? "")
    .normalize("NFD")
    .replace(/[̀-ͯ]/g, "")
    .toLowerCase();
  const chave = Object.keys(CORES).find((k) => texto.includes(k));
  if (!chave) return { pintura: "#ECD02F", detalhe: "#0A0940", nome: null };
  return { pintura: CORES[chave], detalhe: chave === "pret" ? "#E4E3FF" : "#0A0940", nome: cor ?? null };
}

function desenho(p: Base & { cor?: string | null }) {
  const { pintura } = corDaPintura(p.cor);
  const corpo =
    p.tipo === "moto"
      ? `<path d="M70 120 L120 70 L190 72 L210 120 Z" fill="${pintura}" stroke="#0A0940" stroke-width="6" stroke-linejoin="round"/>`
      : `<path d="M30 130 L50 95 L95 70 L185 70 L225 100 L250 130 Z" fill="${pintura}" stroke="#0A0940" stroke-width="6" stroke-linejoin="round"/>`;
  const rodas =
    p.tipo === "moto"
      ? `<circle cx="75" cy="140" r="30" fill="#fff" stroke="#0A0940" stroke-width="8"/><circle cx="205" cy="140" r="30" fill="#fff" stroke="#0A0940" stroke-width="8"/>`
      : `<circle cx="75" cy="135" r="24" fill="#fff" stroke="#0A0940" stroke-width="8"/><circle cx="205" cy="135" r="24" fill="#fff" stroke="#0A0940" stroke-width="8"/>`;
  return corpo + rodas;
}

export function IlustracaoVeiculo(props: {
  tipo: "moto" | "carro";
  marca: string;
  modelo: string;
  cor?: string | null;
  className?: string;
  /** texto alternativo; sem ele a ilustração é decorativa (aria-hidden) */
  titulo?: string;
}): React.ReactElement {
  return (
    <svg
      viewBox="0 0 280 180"
      className={props.className}
      role={props.titulo ? "img" : undefined}
      aria-label={props.titulo}
      aria-hidden={props.titulo ? undefined : true}
      dangerouslySetInnerHTML={{ __html: desenho(props) }}
    />
  );
}

/** mesma arte como string SVG (para o next/og montar a imagem de compartilhamento) */
export function svgDaIlustracao(props: { tipo: "moto" | "carro"; marca: string; modelo: string; cor?: string | null }): string {
  return `<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 280 180">${desenho(props)}</svg>`;
}
