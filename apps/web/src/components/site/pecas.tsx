/** Peças pequenas que se repetem pelo site: barras da marca, preço, selo do laudo, foto ou ilustração. */
import { Semaforo } from "@/components/placa/Laudo";
import type { Semaforo as Cor, VeiculoPublico } from "@/lib/tipos";
import { ROTULO_LAUDO, nomeVeiculo, precoVeiculo } from "./anuncio";
import { IlustracaoVeiculo, corDaPintura } from "./ilustracao";

/** As três barras de velocidade do "R" da logo, no tamanho do texto. */
export function Barras() {
  return (
    <span className="barras" aria-hidden>
      <i />
      <i />
      <i />
    </span>
  );
}

/**
 * As mesmas barras, grandes e "infladas": cápsulas chapadas com contorno de tinta e uma costura
 * por dentro (como um inflável). Decorativas; o tamanho vem do CSS de quem usa.
 */
export function BarrasInfladas({ className = "", cor = "branco" }: { className?: string; cor?: "branco" | "azul" | "amarelo" | "lavanda" }) {
  const barras = [
    [0, 0, 600],
    [170, 92, 430],
    [330, 184, 270],
  ];
  return (
    <svg className={`infladas infladas--${cor} ${className}`} viewBox="-4 -4 608 264" aria-hidden focusable="false">
      {barras.map(([x, y, w]) => (
        <g key={y}>
          <rect x={x} y={y} width={w} height={72} rx={36} className="infladas__corpo" />
          <rect x={x + 14} y={y + 14} width={w - 28} height={44} rx={22} className="infladas__costura" />
        </g>
      ))}
    </svg>
  );
}

export function IconeZap() {
  return (
    <svg viewBox="0 0 24 24" fill="currentColor" aria-hidden>
      <path d="M12 2a10 10 0 0 0-8.6 15.1L2 22l5.1-1.3A10 10 0 1 0 12 2Zm0 1.8a8.2 8.2 0 1 1-4.2 15.25l-.3-.18-3 .77.8-2.9-.2-.3A8.2 8.2 0 0 1 12 3.8Zm-3.1 3.9c-.2 0-.5.07-.75.35-.26.28-1 .97-1 2.37 0 1.4 1 2.75 1.16 2.94.14.19 2 3.05 4.84 4.27 2.36 1.01 2.84.81 3.35.76.51-.05 1.65-.67 1.88-1.32.23-.65.23-1.2.16-1.32-.07-.12-.26-.19-.54-.33-.28-.14-1.65-.81-1.9-.9-.26-.1-.44-.14-.63.14-.19.28-.72.9-.89 1.09-.16.19-.33.21-.6.07-.28-.14-1.19-.44-2.26-1.4-.84-.74-1.4-1.66-1.56-1.94-.16-.28-.02-.43.12-.57.13-.13.28-.33.42-.49.14-.16.19-.28.28-.47.09-.19.05-.35-.02-.49-.07-.14-.63-1.51-.86-2.07-.23-.54-.46-.47-.63-.48l-.54-.01Z" />
    </svg>
  );
}

export function Preco({ valor, className = "" }: { valor: string; className?: string }) {
  return (
    <p className={`preco ${className}`}>
      <small>R$</small>
      {precoVeiculo(valor)}
    </p>
  );
}

/** Selo discreto do laudo: o semáforo deitado e o veredito em três palavras. */
export function SeloLaudo({ cor }: { cor: Cor }) {
  return (
    <span className="selo-laudo">
      <Semaforo cor={cor} deitado tamanho="0.6rem" />
      {ROTULO_LAUDO[cor]}
    </span>
  );
}

/** Fundos de figurinha (paleta de papel e figurinhas): a grade parece um álbum. */
const FUNDOS = ["#ECD02F", "#E4E3FF", "#5BD6A0", "#FF6B4A", "#CFC8FF", "#FFF6CF", "#1610C4", "#F2F3FA"];

function distancia(a: string, b: string): number {
  const rgb = (h: string) => [1, 3, 5].map((i) => parseInt(h.slice(i, i + 2), 16));
  const [x, y] = [rgb(a), rgb(b)];
  return Math.hypot(x[0] - y[0], x[1] - y[1], x[2] - y[2]);
}

/**
 * Fundo da figurinha de um veículo sem foto: escolhido pelo ID (sempre o mesmo para o mesmo
 * veículo) e pulando os que se confundiriam com a cor da pintura.
 */
export function fundoDaFigurinha(id: number, cor: string | null | undefined): string {
  const pintura = corDaPintura(cor).pintura;
  for (let passo = 0; passo < FUNDOS.length; passo++) {
    const fundo = FUNDOS[(id * 5 + passo) % FUNDOS.length];
    if (/^#[0-9a-f]{6}$/i.test(pintura) ? distancia(fundo, pintura) > 90 : true) return fundo;
  }
  return FUNDOS[0];
}

/**
 * A imagem do anúncio: a primeira foto ou, enquanto não há foto, a ilustração do tipo certo na
 * cor do veículo sobre um fundo de figurinha. O elemento pai define o tamanho.
 */
export function Capa({
  veiculo,
  urgente = false,
  tamanhos = "(min-width: 1100px) 30vw, (min-width: 640px) 46vw, 92vw",
}: {
  veiculo: VeiculoPublico;
  urgente?: boolean;
  tamanhos?: string;
}) {
  const foto = veiculo.fotos[0];
  if (foto) {
    return (
      // eslint-disable-next-line @next/next/no-img-element -- foto já redimensionada pela API
      <img
        className="capa"
        src={foto.url}
        srcSet={`${foto.miniatura_url} 480w, ${foto.url} 1920w`}
        sizes={tamanhos}
        alt={`Foto: ${nomeVeiculo(veiculo)}`}
        loading={urgente ? "eager" : "lazy"}
        decoding="async"
      />
    );
  }
  return <Figurinha veiculo={veiculo} />;
}

/** Ilustração-figurinha de um veículo sem foto, sobre o fundo dele. */
export function Figurinha({ veiculo, titulo }: { veiculo: VeiculoPublico; titulo?: string }) {
  const fundo = fundoDaFigurinha(veiculo.id, veiculo.cor);
  return (
    <span className="figurinha" style={{ "--fundo": fundo } as React.CSSProperties} data-escuro={fundo === "#1610C4" || undefined}>
      <IlustracaoVeiculo
        tipo={veiculo.tipo}
        marca={veiculo.marca}
        modelo={veiculo.modelo}
        cor={veiculo.cor}
        className="figurinha__arte"
        titulo={titulo}
      />
      <span className="figurinha__aviso">Ilustração · fotos em breve</span>
    </span>
  );
}
