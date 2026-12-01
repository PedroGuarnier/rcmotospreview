import Link from "next/link";
import { caminhoVitrine } from "@/components/site/anuncio";
import { IlustracaoVeiculo } from "@/components/site/ilustracao";
import { Moldura } from "@/components/site/Moldura";
import { BarrasInfladas, IconeZap } from "@/components/site/pecas";
import { linkWhats, obterLoja } from "@/lib/loja";

/** Anúncio que saiu da vitrine (vendido, retirado) ou endereço que nunca existiu. */
export default function ForaDaVitrine() {
  const loja = obterLoja();
  return (
    <Moldura loja={loja}>
      <section className="faixa-secao faixa-secao--amarelo aviso-pagina" aria-labelledby="titulo-fora">
        <BarrasInfladas className="aviso-pagina__barras" />
        <div className="aviso-pagina__arte" aria-hidden>
          <span className="aviso-pagina__adesivo aviso-pagina__adesivo--moto">
            <IlustracaoVeiculo tipo="moto" marca="" modelo="" cor="Vermelha" />
          </span>
          <span className="aviso-pagina__adesivo aviso-pagina__adesivo--carro">
            <IlustracaoVeiculo tipo="carro" marca="" modelo="" cor="Azul" />
          </span>
          <span className="vazio__balao display">?</span>
        </div>
        <div className="aviso-pagina__texto">
          <h1 id="titulo-fora" className="display aviso-pagina__titulo">
            Não está mais <span className="etiqueta-titulo etiqueta-titulo--branca">na vitrine.</span>
          </h1>
          <p>
            Ele pode ter sido vendido ou saído do anúncio. A vitrine do site é o estoque da loja: o que está lá, está
            no pátio.
          </p>
          <div className="aviso-pagina__acoes">
            <Link className="botao botao--grande" href={caminhoVitrine()}>
              Ver a vitrine
            </Link>
            <a
              className="botao botao--linha botao--grande"
              href={linkWhats(loja.whatsapp, "Olá! Vim pelo site da RC Motos.")}
              target="_blank"
              rel="noopener"
            >
              <IconeZap /> Falar no WhatsApp
            </a>
          </div>
        </div>
      </section>
    </Moldura>
  );
}
