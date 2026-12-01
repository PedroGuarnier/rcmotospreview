"use client";

import Image from "next/image";
import { useSearchParams } from "next/navigation";
import { useState } from "react";
import { type Loja, linkWhats } from "@/lib/loja";
import type { TipoVeiculo, VeiculoPublico } from "@/lib/tipos";
import { FAIXAS_PRECO, type FaixaPreco, ORDENS } from "./anuncio";
import { Dobra } from "./Dobra";
import { Faixa } from "./Faixa";
import { Moldura } from "./Moldura";
import { Pagamento } from "./Pagamento";
import { IconeZap, TituloRastro } from "./pecas";
import { Procedencia } from "./Procedencia";
import { Vitrine } from "./Vitrine";

/**
 * O que pode vir no endereço da página inicial (/?tipo=moto&preco=ate20&ordem=menor&busca=cg&veiculo=12):
 * atalhos da primeira dobra, link compartilhado, "Montar proposta" e a volta de um anúncio.
 */
function lerFiltros(consulta: URLSearchParams) {
  const tipo = consulta.get("tipo");
  return {
    tipo: (tipo === "moto" || tipo === "carro" ? tipo : "") as TipoVeiculo | "",
    faixa: (FAIXAS_PRECO.find((f) => f.valor === consulta.get("preco"))?.valor ?? "") as FaixaPreco | "",
    ordem: ORDENS.find((o) => o.valor === consulta.get("ordem"))?.valor ?? "recentes",
    busca: (consulta.get("busca") ?? "").slice(0, 60),
    /** veículo já escolhido em "Como pagar" */
    veiculo: consulta.get("veiculo") ?? "",
  };
}

/** "(86) 99999-0000" */
function telefone(numero: string): string {
  return `(${numero.slice(0, 2)}) ${numero.slice(2, -4)}-${numero.slice(-4)}`;
}

/** Página inicial: primeira dobra com os últimos → faixa → vitrine → como pagar → procedência → a loja. */
export function Site({
  veiculos,
  ilustrativo,
  loja,
}: {
  veiculos: VeiculoPublico[];
  ilustrativo: boolean;
  loja: Loja;
}) {
  // lidos uma vez, ao montar: depois disso quem manda são os controles da vitrine
  const consulta = useSearchParams();
  const [filtros] = useState(() => lerFiltros(consulta));
  const [tipo, setTipo] = useState(filtros.tipo);
  const linkLoja = linkWhats(loja.whatsapp, "Olá! Vim pelo site da RC Motos.");
  const local = loja.cidade ? `${loja.cidade}, Piauí` : "Piauí";

  /** Atalho da primeira dobra: filtra e desce até a vitrine sem recarregar a página. */
  function filtrar(novo: TipoVeiculo, evento: React.MouseEvent<HTMLAnchorElement>) {
    if (evento.metaKey || evento.ctrlKey || evento.shiftKey || evento.button !== 0) return; // abrir em outra aba
    evento.preventDefault();
    setTipo(novo); // a vitrine põe o filtro no endereço
    const parado = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
    // direto nos filtros: no celular o resultado (contagem e primeiro veículo) já aparece junto
    const alvo = document.querySelector("#vitrine .filtros") ?? document.getElementById("vitrine");
    alvo?.scrollIntoView({ behavior: parado ? "auto" : "smooth" });
  }

  // a faixa só repete o que o site já diz (e o que a loja configurou)
  const frases = [
    veiculos.length > 0 && `${veiculos.length} ${veiculos.length === 1 ? "veículo" : "veículos"} na loja agora`,
    "Motos e carros seminovos",
    local,
    loja.horario,
    "Preço no site",
    "Escolheu, chama no WhatsApp",
    "Laudo de procedência pela placa",
    "Deus é fiel",
  ].filter((f): f is string => Boolean(f));

  return (
    <Moldura loja={loja} inicio>
      <Dobra veiculos={veiculos} local={local} linkLoja={linkLoja} aoFiltrar={filtrar} />

      <Faixa frases={frases} />

      <Vitrine
        veiculos={veiculos}
        ilustrativo={ilustrativo}
        whatsapp={loja.whatsapp}
        linkLoja={linkLoja}
        tipo={tipo}
        aoMudarTipo={setTipo}
        ordemInicial={filtros.ordem}
        buscaInicial={filtros.busca}
        faixaInicial={filtros.faixa}
      />

      <Pagamento veiculos={veiculos} whatsapp={loja.whatsapp} veiculoInicial={filtros.veiculo} />

      <Procedencia whatsapp={loja.whatsapp} linkLoja={linkLoja} />

      <section id="loja" className="faixa-secao faixa-secao--amarelo loja" aria-labelledby="titulo-loja">
        <div className="loja__grade">
          <div className="loja__texto">
            <h2 id="titulo-loja" className="display cabeca__titulo">
              <TituloRastro linhas={["Venha ver", "de perto."]} />
            </h2>
            <p className="cabeca__apoio">
              Foto ajuda, laudo ajuda, mas nada substitui dar a partida. Passe na loja, ou chame antes para saber se
              o veículo que você quer ainda está no pátio.
            </p>
            <a className="botao botao--grande" href={linkLoja} target="_blank" rel="noopener">
              <IconeZap /> Chamar no WhatsApp
            </a>
          </div>
          <div className="loja__cartao">
            <Image className="loja__selo" src="/logo.png" alt="" width={120} height={120} />
            <dl className="contatos">
              {loja.endereco && (
                <div>
                  <dt>Endereço</dt>
                  <dd>
                    <a
                      href={`https://www.google.com/maps/search/?api=1&query=${encodeURIComponent(`RC Motos ${loja.endereco}`)}`}
                      target="_blank"
                      rel="noopener"
                    >
                      {loja.endereco}
                    </a>
                  </dd>
                </div>
              )}
              {loja.horario && (
                <div>
                  <dt>Horário</dt>
                  <dd>{loja.horario}</dd>
                </div>
              )}
              <div>
                <dt>WhatsApp</dt>
                <dd>
                  <a href={linkLoja} target="_blank" rel="noopener">
                    {loja.whatsapp ? telefone(loja.whatsapp) : "Abrir conversa"}
                  </a>
                </dd>
              </div>
              {loja.instagram && (
                <div>
                  <dt>Instagram</dt>
                  <dd>
                    <a href={`https://instagram.com/${loja.instagram}`} target="_blank" rel="noopener">
                      @{loja.instagram}
                    </a>
                  </dd>
                </div>
              )}
              <div>
                <dt>Onde</dt>
                <dd>{local}</dd>
              </div>
            </dl>
          </div>
        </div>
      </section>
    </Moldura>
  );
}
