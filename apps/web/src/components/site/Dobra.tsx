import Link from "next/link";
import type { TipoVeiculo, VeiculoPublico } from "@/lib/tipos";
import { Abrindo } from "./Abrindo";
import { caminhoVeiculo, caminhoVitrine, chegouEstaSemana, fichaVeiculo, nomeVeiculo, precoVeiculo } from "./anuncio";
import { Figurinhas } from "./Figurinhas";
import { Capa, IconeZap, LinhaInflada } from "./pecas";

/** Figurinha-cartão da primeira dobra: o cartão inteiro é o link para a página do veículo. */
function Destaque({ veiculo, posicao }: { veiculo: VeiculoPublico; posicao: number }) {
  const ficha = fichaVeiculo(veiculo);
  const chegou = chegouEstaSemana(veiculo);
  // o cartão inteiro é um link: o nome acessível diz o essencial, em ordem
  const preco = veiculo.preco ? `R$ ${precoVeiculo(veiculo.preco)}` : null;
  const rotulo = [nomeVeiculo(veiculo), ...ficha, preco, chegou ? "chegou esta semana" : null]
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
      <span className="destaque__saiba" data-preco={preco ? "" : undefined} aria-hidden>
        {preco ?? "Saiba mais"}
      </span>
    </Link>
  );
}

/**
 * Primeira dobra: faixa amarela de ponta a ponta, o título display gigante escrito sobre as barras
 * do "R" infladas (vindas da borda da página, em três comprimentos, como na logo), e os veículos
 * que chegaram por último como figurinhas-cartão, logo abaixo do título no celular.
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
  // com um veículo só, a vitrine repetiria o mesmo cartão: os links vão direto para a página dele
  const unico = veiculos.length === 1 ? veiculos[0] : null;

  return (
    <section id="topo" className="dobra" aria-labelledby="titulo-site" data-vazia={vazia || undefined}>
      <Figurinhas motos={motos > 0 || vazia} carros={carros > 0 || vazia} />

      {/* Ordem de leitura = ordem no celular: título, os últimos veículos, depois a conversa.
          No desktop a grade põe os veículos na coluna da direita. */}
      <div className="dobra__grade" data-total={destaques.length}>
        <p className="pilula-rotulo dobra__local">
          <span>Motos e carros seminovos</span> <span className="dobra__ponto" aria-hidden>·</span>{" "}
          <span>{local}</span>
        </p>
        <h1 id="titulo-site" className="display dobra__titulo">
          <LinhaInflada cor="azul">Escolha</LinhaInflada>{" "}
          <span className="dobra__linha2">
            <span className="dobra__rastro" aria-hidden>
              <i />
              <i />
            </span>
            <span className="dobra__sua">a sua.</span>
          </span>
        </h1>

        {!vazia && (
          <div className="dobra__vitrine">
            <p className="dobra__rotulo">
              <span>{veiculos.length === 1 ? "Chegou por último" : "Chegaram por último"}</span>
              {unico ? (
                <Link href={caminhoVeiculo(unico)} prefetch={false}>
                  Ver o anúncio
                  <span className="seta" aria-hidden>
                    →
                  </span>
                </Link>
              ) : (
                <a href="#vitrine">
                  Ver todos os {veiculos.length}
                  <span className="seta" aria-hidden>
                    →
                  </span>
                </a>
              )}
            </p>
            <div className="pilha" data-total={destaques.length}>
              {destaques.map((v, i) => (
                <Destaque key={v.id} veiculo={v} posicao={i} />
              ))}
            </div>
          </div>
        )}

        <p className="dobra__apoio">
          {vazia
            ? "Seminovos revisados. Chame a loja no WhatsApp e a gente diz o que tem no pátio hoje."
            : "Seminovos revisados. Gostou de algum? Chama a loja no WhatsApp ou mande sua proposta."}
        </p>
        <div className="dobra__acoes">
          {unico ? (
            <Link className="botao botao--grande" href={caminhoVeiculo(unico)} prefetch={false}>
              Ver {unico.tipo === "moto" ? "a" : "o"} {unico.modelo}
            </Link>
          ) : (
            !vazia && (
              <a className="botao botao--grande" href="#vitrine">
                Ver a vitrine
              </a>
            )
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
    </section>
  );
}
