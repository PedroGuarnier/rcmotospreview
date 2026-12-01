"use client";

import Link from "next/link";
import { useCallback, useEffect, useRef, useState } from "react";
import { LaudoVisual } from "@/components/placa/Laudo";
import { numero } from "@/lib/formato";
import type { Loja } from "@/lib/loja";
import type { ProcedenciaPublica, VeiculoPublico } from "@/lib/tipos";
import {
  ROTULO_TIPO,
  anoVeiculo,
  caminhoVitrine,
  chegouEstaSemana,
  linkVeiculo,
  nomeComAno,
  queroEsse,
} from "./anuncio";
import { AviseMe } from "./AviseMe";
import { Cartao } from "./Cartao";
import { contarClique, contarVisita } from "./contagem";
import { Faixa } from "./Faixa";
import { Galeria } from "./Galeria";
import { Moldura } from "./Moldura";
import { JeitosDePagar } from "./Pagamento";
import { Barras, Etiqueta, Figurinha, IconeZap, LinhaInflada, Preco, Rastro, SeloLaudo, TituloColado } from "./pecas";

const parado = () => window.matchMedia("(prefers-reduced-motion: reduce)").matches;

/**
 * Fotos do anúncio: uma fita que se arrasta com o dedo (rolagem nativa com encaixe, sem prender a
 * rolagem da página), setas, contador e miniaturas. Tocar numa foto abre a galeria em tela cheia.
 */
function Fotos({ veiculo, aoAbrir }: { veiculo: VeiculoPublico; aoAbrir: (i: number) => void }) {
  const fotos = veiculo.fotos;
  const nome = `${veiculo.marca} ${veiculo.modelo}`;
  const fita = useRef<HTMLDivElement>(null);
  const [atual, setAtual] = useState(0);

  function ir(i: number) {
    const el = fita.current;
    if (!el) return;
    const alvo = (i + fotos.length) % fotos.length;
    el.scrollTo({ left: alvo * el.clientWidth, behavior: parado() ? "auto" : "smooth" });
  }

  return (
    <div className="fotos">
      <div className="fotos__palco">
        <div
          ref={fita}
          className="fotos__fita"
          onScroll={(e) => {
            const el = e.currentTarget;
            setAtual(Math.round(el.scrollLeft / Math.max(el.clientWidth, 1)));
          }}
        >
          {fotos.map((foto, i) => (
            <button
              key={foto.id}
              type="button"
              className="fotos__quadro"
              onClick={() => aoAbrir(i)}
              aria-label={`Ampliar a foto ${i + 1} de ${fotos.length}`}
              tabIndex={i === atual ? 0 : -1}
            >
              {/* eslint-disable-next-line @next/next/no-img-element -- fotos já redimensionadas pela API */}
              <img
                src={foto.url}
                srcSet={`${foto.miniatura_url} 480w, ${foto.url} 1920w`}
                sizes="(min-width: 1000px) 56vw, 94vw"
                alt={`${nome}, foto ${i + 1} de ${fotos.length}`}
                loading={i === 0 ? "eager" : "lazy"}
                decoding="async"
              />
            </button>
          ))}
        </div>
        {fotos.length > 1 && (
          <>
            <button type="button" className="redondo fotos__seta fotos__seta--antes" onClick={() => ir(atual - 1)} aria-label="Foto anterior">
              <span aria-hidden>←</span>
            </button>
            <button type="button" className="redondo fotos__seta fotos__seta--depois" onClick={() => ir(atual + 1)} aria-label="Próxima foto">
              <span aria-hidden>→</span>
            </button>
          </>
        )}
        <span className="fotos__conta" aria-hidden>
          {atual + 1}/{fotos.length} · ampliar
        </span>
      </div>

      {fotos.length > 1 && (
        <ul className="fotos__miniaturas" aria-label="Fotos do veículo">
          {fotos.map((foto, i) => (
            <li key={foto.id}>
              <button type="button" aria-pressed={i === atual} aria-label={`Mostrar a foto ${i + 1}`} onClick={() => ir(i)}>
                {/* eslint-disable-next-line @next/next/no-img-element -- miniatura da API */}
                <img src={foto.miniatura_url} alt="" loading="lazy" />
              </button>
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}

/** Página de um veículo da vitrine: fotos (ou a ilustração), preço, ficha, WhatsApp, como pagar, laudo e outros. */
export function Produto({
  veiculo,
  laudo,
  outros,
  ilustrativo,
  loja,
  pagina,
}: {
  veiculo: VeiculoPublico;
  /** null quando não deu para carregar o laudo: o bloco simplesmente não aparece */
  laudo: ProcedenciaPublica | null;
  outros: VeiculoPublico[];
  ilustrativo: boolean;
  loja: Loja;
  /** endereço completo desta página (só com SITE_URL), para ir junto na mensagem */
  pagina?: string;
}) {
  const [aberta, setAberta] = useState<number | null>(null);
  const fechar = useCallback(() => setAberta(null), []);
  const contarZap = useCallback(() => contarClique(veiculo.id, "pagina"), [veiculo.id]);

  // conta a visita ao anúncio (uma vez por aba; robô que não roda JavaScript não conta)
  useEffect(() => contarVisita(veiculo.id), [veiculo.id]);

  const linkQuero = linkVeiculo(loja.whatsapp, veiculo, pagina);
  // direto no formulário da proposta, com o veículo já escolhido (não nos cartões de "Como pagar")
  const linkProposta = `/?veiculo=${veiculo.id}#proposta`;

  // No celular e no tablet, quando os botões do painel saem da tela, uma barra fixa embaixo
  // mantém o preço e o "Quero essa" à mão (some de novo quando os botões voltam à vista).
  const acoes = useRef<HTMLDivElement>(null);
  const [barra, setBarra] = useState(false);
  useEffect(() => {
    const el = acoes.current;
    if (!el || !("IntersectionObserver" in window)) return;
    const estreita = window.matchMedia("(max-width: 999px)");
    const rodape = document.querySelector(".rodape");
    let acoesFora = false;
    let rodapeVisivel = false;
    const observador = new IntersectionObserver((itens) => {
      for (const item of itens) {
        if (item.target === el) acoesFora = !item.isIntersecting;
        else rodapeVisivel = item.isIntersecting;
      }
      // no rodapé ela sai: lá embaixo o WhatsApp da loja já está à vista e nada fica coberto
      setBarra(estreita.matches && acoesFora && !rodapeVisivel);
    });
    observador.observe(el);
    if (rodape) observador.observe(rodape);
    return () => observador.disconnect();
  }, []);
  const ano = anoVeiculo(veiculo);
  const artigo = veiculo.tipo === "moto" ? "a" : "o";

  // o tipo já está no selo logo acima do nome: a ficha começa pelo ano
  const ficha: [string, React.ReactNode][] = [];
  if (ano) ficha.push(["Ano", ano]); // "2021/2022" = fabricação/modelo
  if (veiculo.km !== null) ficha.push(["Quilometragem", `${numero(veiculo.km)} km`]);
  if (veiculo.cor) ficha.push(["Cor", veiculo.cor]);
  if (veiculo.placa_mascarada) {
    ficha.push([
      "Placa",
      <span key="placa" className="produto__placa" aria-label="Placa parcialmente oculta">
        {veiculo.placa_mascarada}
      </span>,
    ]);
  }

  const descricaoArte = `Ilustração de ${veiculo.tipo === "moto" ? "uma moto" : "um carro"}${
    veiculo.cor ? ` ${veiculo.cor.toLowerCase()}` : ""
  }: as fotos deste veículo ainda não estão no site`;

  return (
    <Moldura loja={loja} linkZap={linkQuero} aoClicarZap={contarZap}>
      <article className="faixa-secao faixa-secao--amarelo produto" aria-labelledby="titulo-veiculo">
        <nav className="trilha" aria-label="Você está em">
          {/* a seta anda junto do item seguinte: nunca fica sozinha no fim da linha */}
          <Link href={caminhoVitrine()}>Vitrine</Link>
          <span className="trilha__passo">
            <span aria-hidden>→</span>
            <Link href={caminhoVitrine(veiculo.tipo)}>{veiculo.tipo === "moto" ? "Motos" : "Carros"}</Link>
          </span>
          <span className="trilha__passo trilha__passo--atual">
            <span aria-hidden>→</span>
            <span aria-current="page">
              {veiculo.marca} {veiculo.modelo}
            </span>
          </span>
        </nav>

        <div className="produto__grade">
          <div className="produto__midia">
            {veiculo.fotos.length > 0 ? (
              <Fotos veiculo={veiculo} aoAbrir={setAberta} />
            ) : (
              <div className="produto__arte">
                <Figurinha veiculo={veiculo} titulo={descricaoArte} />
              </div>
            )}
          </div>

          <div className="produto__painel">
            {/* as barras do R coladas no canto do cartão, vindo da borda direita da página */}
            <Rastro className="produto__rastro" />
            <p className="produto__selos">
              <span className="chip chip--estatico">{ROTULO_TIPO[veiculo.tipo]}</span>
              {chegouEstaSemana(veiculo) && <span className="etiqueta">Chegou esta semana</span>}
            </p>
            <h1 id="titulo-veiculo" className="display produto__nome">
              <span className="produto__marca">{veiculo.marca}</span> {veiculo.modelo}
            </h1>
            <Preco valor={veiculo.preco} className="produto__preco" />

            {/* a ação de compra fica junto do preço; a ficha vem depois */}
            <div ref={acoes} className="produto__acoes">
              <a className="botao botao--grande" href={linkQuero} target="_blank" rel="noopener" onClick={contarZap}>
                <IconeZap /> {queroEsse(veiculo.tipo)}
              </a>
              <Link className="botao botao--linha botao--grande" href={linkProposta}>
                Montar proposta
              </Link>
            </div>

            <dl className="produto__ficha">
              {ficha.map(([rotulo, valor]) => (
                <div key={rotulo}>
                  <dt>{rotulo}</dt>
                  <dd>{valor}</dd>
                </div>
              ))}
            </dl>

            {laudo?.semaforo && (
              <a className="produto__laudo" href="#laudo">
                <SeloLaudo cor={laudo.semaforo} />
                <span>
                  Ver o laudo <span aria-hidden>↓</span>
                </span>
              </a>
            )}
            {ilustrativo && (
              <p className="nota-demo">Ambiente de demonstração: veículo, preço e laudo ilustrativos.</p>
            )}
          </div>
        </div>
      </article>

      <Faixa
        cor="azul"
        frases={["À vista", "Financiado pelo banco", "Parcelado na loja", "Sua usada na troca", `${queroEsse(veiculo.tipo)}? Chama no WhatsApp`]}
      />

      <section className="faixa-secao faixa-secao--lavanda pagar pagar--curto" aria-labelledby="titulo-como-pagar">
        <div className="cabeca cabeca--linha">
          <h2 id="titulo-como-pagar" className="display cabeca__titulo">
            <LinhaInflada cor="azul">Como</LinhaInflada> <Etiqueta>pagar.</Etiqueta>
          </h2>
          <Link className="botao botao--linha" href={linkProposta}>
            Montar proposta com {artigo} {veiculo.modelo}
          </Link>
        </div>
        <JeitosDePagar />
      </section>

      {laudo?.semaforo && (
        <section id="laudo" className="faixa-secao faixa-secao--branco laudo-anuncio" aria-labelledby="titulo-laudo">
          <div className="laudo-anuncio__cartao">
            <div>
              <h2 id="titulo-laudo" className="display laudo-anuncio__titulo">
                Laudo de <Etiqueta>procedência.</Etiqueta>
              </h2>
              <p className="laudo-anuncio__texto">
                A consulta pela placa confere roubo e furto, leilão, restrição judicial e dados cadastrais.
                {veiculo.placa_mascarada && " No site a placa aparece pela metade, para ninguém clonar."}
              </p>
            </div>
            <LaudoVisual
              semaforo={laudo.semaforo}
              itens={laudo.itens}
              historico={laudo.historico}
              consultadoEm={laudo.consultado_em}
              ilustrativo={laudo.ilustrativo}
            />
          </div>
        </section>
      )}
      {laudo && !laudo.semaforo && (
        // sem laudo, o anúncio não promete: diz que ainda não foi feito
        <section className="faixa-secao faixa-secao--branco procedencia-curta" aria-labelledby="titulo-sem-laudo">
          <div className="procedencia-curta__cartao">
            <h2 id="titulo-sem-laudo" className="display procedencia-curta__titulo">
              <Barras /> Procedência
            </h2>
            <p>A consulta de procedência deste veículo ainda não foi feita. Quer saber mais? Pergunte à loja.</p>
            <a className="botao botao--linha" href={linkQuero} target="_blank" rel="noopener" onClick={contarZap}>
              <IconeZap /> Perguntar à loja
            </a>
          </div>
        </section>
      )}

      {/* Não é bem este? A pessoa deixa o WhatsApp e a loja avisa quando chegar um parecido. */}
      <section className="faixa-secao faixa-secao--creme avise-secao" aria-labelledby="titulo-avise">
        <div className="avise-secao__grade">
          <div className="cabeca">
            <h2 id="titulo-avise" className="display cabeca__titulo">
              Quer algo <Etiqueta cor="azul">parecido?</Etiqueta>
            </h2>
            <p className="cabeca__apoio">
              Conte o que você procura. Quando chegar {veiculo.tipo === "moto" ? "uma moto parecida" : "um carro parecido"},
              a loja chama você no WhatsApp.
            </p>
          </div>
          <AviseMe
            procuraInicial={`Algo parecido com ${artigo} ${nomeComAno(veiculo)}`}
            tipo={veiculo.tipo}
            veiculoId={veiculo.id}
          />
        </div>
      </section>

      {outros.length > 0 && (
        <section className="faixa-secao faixa-secao--gelo outros" aria-labelledby="titulo-outros">
          <div className="cabeca cabeca--linha">
            <h2 id="titulo-outros" className="display cabeca__titulo">
              <TituloColado linhas={["Outros na", "vitrine."]} />
            </h2>
            <Link className="botao botao--linha" href={caminhoVitrine()}>
              Ver a vitrine toda
            </Link>
          </div>
          <div className="grade" data-total={outros.length}>
            {outros.map((v) => (
              <Cartao key={v.id} veiculo={v} whatsapp={loja.whatsapp} />
            ))}
          </div>
        </section>
      )}

      {aberta !== null && <Galeria veiculo={veiculo} inicial={aberta} aoFechar={fechar} />}

      <div className="barra-compra" data-visivel={barra || undefined} aria-hidden={!barra || undefined} inert={!barra}>
        <Preco valor={veiculo.preco} className="barra-compra__preco" />
        <a className="botao" href={linkQuero} target="_blank" rel="noopener" onClick={contarZap}>
          <IconeZap /> {queroEsse(veiculo.tipo)}
        </a>
      </div>
    </Moldura>
  );
}
