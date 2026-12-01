import Link from "next/link";
import { moeda } from "@/lib/formato";
import type { TipoVeiculo, VeiculoPublico } from "@/lib/tipos";
import { Abrindo } from "./Abrindo";
import { caminhoVeiculo, caminhoVitrine, chegouEstaSemana, fichaVeiculo, nomeVeiculo } from "./anuncio";
import { Figurinhas } from "./Figurinhas";
import { BarrasInfladas, Capa, IconeZap, Preco } from "./pecas";

/** Figurinha-cartão da primeira dobra: o cartão inteiro é o link para a página do veículo. */
function Destaque({ veiculo, posicao }: { veiculo: VeiculoPublico; posicao: number }) {
  const ficha = fichaVeiculo(veiculo);
  const chegou = chegouEstaSemana(veiculo);
  // o cartão inteiro é um link: o nome acessível diz o essencial, em ordem
  const rotulo = [nomeVeiculo(veiculo), ...ficha, moeda(veiculo.preco), chegou ? "chegou esta semana" : null]
    .filter(Boolean)
    .join(", ");
  return (
    <Link
      href={caminhoVeiculo(veiculo)}
      prefetch={false}
      className="destaque"
      data-posicao={posicao}
      aria-label={rotulo}
    >
      <Abrindo />
      <span className="destaque__midia">
        <Capa veiculo={veiculo} urgente tamanhos="(min-width: 1000px) 300px, 260px" />
        {chegou && <span className="etiqueta">Chegou esta semana</span>}
      </span>
      <span className="destaque__corpo">
        <span className="display destaque__nome">
          <span className="cartao__marca">{veiculo.marca}</span>
          {veiculo.modelo}
        </span>
        {ficha.length > 0 && (
          <span className="ficha">
            {ficha.map((item) => (
              <span key={item}>{item}</span>
            ))}
          </span>
        )}
      </span>
      <Preco valor={veiculo.preco} className="destaque__preco" />
    </Link>
  );
}

/**
 * Primeira dobra: faixa amarela de ponta a ponta, o título display gigante com as barras do "R"
 * infladas passando atrás, e os veículos que chegaram por último como figurinhas-cartão.
 */
export function Dobra({
  veiculos,
  local,
  linkLoja,
  aoFiltrar,
}: {
  veiculos: VeiculoPublico[];
  local: string;
  linkLoja: string;
  /** atalho "Motos (n)" / "Carros (n)": filtra a vitrine e desce até ela */
  aoFiltrar: (tipo: TipoVeiculo, evento: React.MouseEvent<HTMLAnchorElement>) => void;
}) {
  const destaques = veiculos.slice(0, 3);
  const motos = veiculos.filter((v) => v.tipo === "moto").length;
  const carros = veiculos.length - motos;
  const vazia = veiculos.length === 0;

  return (
    <section id="topo" className="dobra" aria-labelledby="titulo-site" data-vazia={vazia || undefined}>
      <BarrasInfladas className="dobra__barras-azuis" cor="azul" />
      <Figurinhas motos={motos > 0 || vazia} carros={carros > 0 || vazia} />

      <div className="dobra__grade">
        <div className="dobra__texto">
          <p className="pilula-rotulo">
            Motos e carros seminovos <span aria-hidden>·</span> {local}
          </p>
          <h1 id="titulo-site" className="display dobra__titulo">
            <BarrasInfladas className="dobra__barras" cor="branco" />
            <span>Escolha</span> <span>a sua.</span>
          </h1>
          <p className="dobra__apoio">
            {vazia
              ? "Seminovos revisados. Chame a loja no WhatsApp e a gente diz o que tem no pátio hoje."
              : "Seminovos revisados, com preço no site. Escolheu, chama a loja no WhatsApp."}
          </p>
          <div className="dobra__acoes">
            {!vazia && (
              <a className="botao botao--grande" href="#vitrine">
                Ver a vitrine
              </a>
            )}
            <a
              className={vazia ? "botao botao--grande" : "botao botao--linha botao--grande"}
              href={linkLoja}
              target="_blank"
              rel="noopener"
            >
              <IconeZap /> Falar no WhatsApp
            </a>
          </div>
          {!vazia && (
            <div className="dobra__fatos">
              <p className="dobra__conta">
                <b>{veiculos.length}</b> {veiculos.length === 1 ? "veículo" : "veículos"} na loja agora
              </p>
              {/* com um tipo só na loja não há o que filtrar */}
              {motos > 0 && carros > 0 && (
                <nav className="dobra__atalhos" aria-label="Atalhos da vitrine">
                  <a className="chip" href={caminhoVitrine("moto")} onClick={(e) => aoFiltrar("moto", e)}>
                    Motos <span>{motos}</span>
                  </a>
                  <a className="chip" href={caminhoVitrine("carro")} onClick={(e) => aoFiltrar("carro", e)}>
                    Carros <span>{carros}</span>
                  </a>
                </nav>
              )}
            </div>
          )}
        </div>

        {!vazia && (
          <div className="dobra__vitrine">
            <p className="dobra__rotulo">
              <span>Chegaram por último</span>
              <a href="#vitrine">
                Ver {veiculos.length === 1 ? "o veículo" : `todos os ${veiculos.length}`}
                <span aria-hidden> →</span>
              </a>
            </p>
            <div className="pilha" data-total={destaques.length}>
              {destaques.map((v, i) => (
                <Destaque key={v.id} veiculo={v} posicao={i} />
              ))}
            </div>
          </div>
        )}
      </div>
    </section>
  );
}
