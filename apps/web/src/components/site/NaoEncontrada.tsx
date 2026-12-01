import Link from "next/link";
import { linkWhats, obterLoja } from "@/lib/loja";
import { caminhoVitrine } from "./anuncio";
import { IlustracaoVeiculo } from "./ilustracao";
import { Moldura } from "./Moldura";
import { BarrasInfladas, Etiqueta, IconeZap } from "./pecas";

/**
 * Página "não encontrada" do site, com a nav, o rodapé e as barras do R: vale para o anúncio que
 * saiu da vitrine e para qualquer endereço do site que não existe (app/[...resto]).
 */
export function NaoEncontrada({ titulo, etiqueta, texto }: { titulo: string; etiqueta: string; texto: string }) {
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
            {titulo} <Etiqueta cor="branca">{etiqueta}</Etiqueta>
          </h1>
          <p>{texto}</p>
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
