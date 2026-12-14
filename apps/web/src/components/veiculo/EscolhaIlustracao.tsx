"use client";

import { IlustracaoVeiculo, NOME_SILHUETA, SILHUETAS, silhuetaDoVeiculo } from "@/components/site/ilustracao";
import type { IlustracaoEscolha, TipoVeiculo } from "@/lib/tipos";
import { IconeCamera } from "./Miniatura";

type Props = {
  tipo: TipoVeiculo;
  marca: string;
  modelo: string;
  cor: string | null;
  valor: IlustracaoEscolha;
  aoMudar: (valor: IlustracaoEscolha) => void;
  /** desenho enviado pela equipe: é o que a "Automática" mostra */
  desenhoUrl?: string | null;
  desativado?: boolean;
};

/**
 * O que aparece no site e nas telas enquanto o veículo não tem foto: a automática (o desenho
 * enviado ou a silhueta pelo modelo), uma das silhuetas do tipo, ou nenhuma ("Fotos em breve").
 * As prévias saem na cor do cadastro. A primeira foto sempre passa na frente.
 */
export function EscolhaIlustracao({ tipo, marca, modelo, cor, valor, aoMudar, desenhoUrl, desativado }: Props) {
  const automatica = silhuetaDoVeiculo({ tipo, marca, modelo });
  const opcoes: { valor: IlustracaoEscolha; rotulo: string; arte: React.ReactNode }[] = [
    {
      valor: "automatica",
      rotulo: desenhoUrl ? "Desenho enviado" : "Automática",
      arte: desenhoUrl ? (
        // eslint-disable-next-line @next/next/no-img-element -- desenho já preparado pela API
        <img src={desenhoUrl} alt="" className="max-h-full w-full object-contain" />
      ) : (
        <IlustracaoVeiculo tipo={tipo} marca={marca} modelo={modelo} cor={cor} silhueta={automatica} />
      ),
    },
    ...SILHUETAS.filter((s) => s.startsWith(`${tipo}-`)).map((s) => ({
      valor: s as IlustracaoEscolha,
      rotulo: NOME_SILHUETA[s],
      arte: <IlustracaoVeiculo tipo={tipo} marca={marca} modelo={modelo} cor={cor} silhueta={s} />,
    })),
    {
      valor: "nenhuma",
      rotulo: "Sem ilustração",
      arte: <IconeCamera className="size-9 text-suave/70" />,
    },
  ];

  return (
    <div role="radiogroup" aria-label="Imagem enquanto não há foto" className="grid grid-cols-3 gap-2 sm:grid-cols-4 lg:grid-cols-8">
      {opcoes.map((o) => {
        const ativa = valor === o.valor;
        return (
          <button
            key={o.valor}
            type="button"
            role="radio"
            aria-checked={ativa}
            disabled={desativado}
            onClick={() => aoMudar(o.valor)}
            className={`group flex min-w-0 flex-col items-center gap-1 rounded-bloco border-[1.5px] bg-white p-1.5 pb-2 text-center transition-colors disabled:opacity-60 ${
              ativa ? "border-azul ring-2 ring-azul/20" : "border-tinta/10 hover:border-tinta/30"
            }`}
          >
            <span className="flex aspect-[4/3] w-full items-center justify-center rounded-[0.6rem] bg-nevoa/25 p-1.5">
              {o.arte}
            </span>
            <span className={`w-full truncate text-xs leading-tight ${ativa ? "font-semibold text-azul" : "text-suave"}`}>
              {o.rotulo}
            </span>
          </button>
        );
      })}
    </div>
  );
}
