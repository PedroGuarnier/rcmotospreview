"use client";

import { IlustracaoVeiculo } from "@/components/site/ilustracao";
import { BarrasInfladas } from "@/components/site/pecas";
import "@/components/site/site.css";

/** A vitrine (API) não respondeu: a página avisa e deixa tentar de novo, sem inventar anúncio. */
export default function Erro({ retry }: { error: unknown; retry: () => void }) {
  return (
    <div className="site">
      <main className="faixa-secao faixa-secao--amarelo aviso-pagina aviso-pagina--sozinho">
        <BarrasInfladas className="aviso-pagina__barras" />
        <div className="aviso-pagina__arte" aria-hidden>
          <span className="aviso-pagina__adesivo aviso-pagina__adesivo--moto">
            <IlustracaoVeiculo tipo="moto" marca="" modelo="" cor="Azul" />
          </span>
        </div>
        <div className="aviso-pagina__texto">
          <h1 className="display aviso-pagina__titulo">
            A vitrine não respondeu <span className="etiqueta-titulo etiqueta-titulo--branca">agora.</span>
          </h1>
          <p>Não deu para carregar este anúncio. Tente de novo em instantes.</p>
          <div className="aviso-pagina__acoes">
            <button type="button" className="botao botao--grande" onClick={() => retry()}>
              Tentar de novo
            </button>
            {/* eslint-disable-next-line @next/next/no-html-link-for-pages -- recarrega tudo de propósito */}
            <a className="botao botao--linha botao--grande" href="/#vitrine">
              Ver a vitrine
            </a>
          </div>
        </div>
      </main>
    </div>
  );
}
