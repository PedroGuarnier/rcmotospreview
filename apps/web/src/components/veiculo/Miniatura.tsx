import { IlustracaoVeiculo, silhuetaEscolhida } from "@/components/site/ilustracao";
import type { IlustracaoEscolha, TipoVeiculo } from "@/lib/tipos";

export type DadosImagemVeiculo = {
  tipo: TipoVeiculo;
  marca: string;
  modelo: string;
  cor?: string | null;
  foto_capa: string | null;
  ilustracao_url?: string | null;
  ilustracao_escolha?: IlustracaoEscolha | null;
};

/** Ícone de câmera (veículo sem foto e com "sem ilustração") */
export function IconeCamera({ className = "" }: { className?: string }) {
  return (
    <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.6" className={className} aria-hidden>
      <path
        d="M4 8.5A1.5 1.5 0 0 1 5.5 7h2l1.2-1.8A1.5 1.5 0 0 1 10 4.5h4a1.5 1.5 0 0 1 1.3.7L16.5 7h2A1.5 1.5 0 0 1 20 8.5v9a1.5 1.5 0 0 1-1.5 1.5h-13A1.5 1.5 0 0 1 4 17.5z"
        strokeLinejoin="round"
      />
      <circle cx="12" cy="12.5" r="3.5" />
    </svg>
  );
}

/**
 * O desenho de um veículo sem foto, pela escolha do cadastro: "automatica" = o desenho enviado
 * ou, sem ele, a silhueta pelo modelo; uma silhueta = ela; "nenhuma" = null (quem chama mostra o
 * vazio). Na cor do cadastro.
 */
export function ArteSemFoto({ v, className = "" }: { v: DadosImagemVeiculo; className?: string }) {
  const escolha = v.ilustracao_escolha ?? "automatica";
  if (escolha === "automatica" && v.ilustracao_url) {
    return (
      // eslint-disable-next-line @next/next/no-img-element -- desenho já preparado pela API
      <img src={v.ilustracao_url} alt="" loading="lazy" draggable={false} className={`object-contain ${className}`} />
    );
  }
  const silhueta = silhuetaEscolhida(v);
  if (!silhueta) return null;
  return (
    <IlustracaoVeiculo
      tipo={v.tipo}
      marca={v.marca}
      modelo={v.modelo}
      cor={v.cor}
      silhueta={silhueta}
      className={className}
    />
  );
}

/**
 * Miniatura do veículo nas listas do sistema: a primeira foto; sem foto, o desenho escolhido no
 * cadastro (`ArteSemFoto`); com "sem ilustração", o ícone de câmera.
 * O tamanho vem de `className` (ex.: "size-16 rounded-bloco").
 */
export function MiniaturaVeiculo({ v, className = "" }: { v: DadosImagemVeiculo; className?: string }) {
  if (v.foto_capa) {
    return (
      // eslint-disable-next-line @next/next/no-img-element -- miniatura já otimizada pela API
      <img src={v.foto_capa} alt="" loading="lazy" draggable={false} className={`shrink-0 object-cover ${className}`} />
    );
  }
  return (
    <span className={`flex shrink-0 items-center justify-center bg-nevoa/25 p-1.5 ${className}`}>
      {ArteSemFoto({ v, className: "max-h-full w-full" }) ?? <IconeCamera className="size-6 text-suave/70" />}
    </span>
  );
}
