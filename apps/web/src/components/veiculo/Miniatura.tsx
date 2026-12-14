import { IlustracaoVeiculo } from "@/components/site/ilustracao";
import type { TipoVeiculo } from "@/lib/tipos";

type DadosMiniatura = {
  tipo: TipoVeiculo;
  marca: string;
  modelo: string;
  cor?: string | null;
  foto_capa: string | null;
  ilustracao_url?: string | null;
};

/**
 * Miniatura do veículo nas listas do sistema: a primeira foto; sem foto, o desenho enviado; sem
 * desenho, a silhueta do tipo (scooter, trail, sedã…) na cor do cadastro. Nunca um "Sem foto" vazio.
 * O tamanho vem de `className` (ex.: "size-16 rounded-bloco").
 */
export function MiniaturaVeiculo({ v, className = "" }: { v: DadosMiniatura; className?: string }) {
  if (v.foto_capa) {
    return (
      // eslint-disable-next-line @next/next/no-img-element -- miniatura já otimizada pela API
      <img src={v.foto_capa} alt="" loading="lazy" draggable={false} className={`shrink-0 object-cover ${className}`} />
    );
  }
  if (v.ilustracao_url) {
    return (
      // eslint-disable-next-line @next/next/no-img-element -- desenho já preparado pela API
      <img
        src={v.ilustracao_url}
        alt=""
        loading="lazy"
        draggable={false}
        className={`shrink-0 bg-nevoa/25 object-contain p-1.5 ${className}`}
      />
    );
  }
  return (
    <span className={`flex shrink-0 items-center justify-center bg-nevoa/25 p-1.5 ${className}`}>
      <IlustracaoVeiculo tipo={v.tipo} marca={v.marca} modelo={v.modelo} cor={v.cor} />
    </span>
  );
}
