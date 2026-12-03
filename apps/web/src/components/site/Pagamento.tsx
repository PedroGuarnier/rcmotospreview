"use client";

import { useState } from "react";
import { moeda, valorParaApi, valorParaCampo } from "@/lib/formato";
import { linkWhats } from "@/lib/loja";
import type { VeiculoPublico } from "@/lib/tipos";
import { nomeComAno, precoVeiculo } from "./anuncio";
import { contarClique } from "./contagem";
import { Etiqueta, IconeZap, LinhaInflada } from "./pecas";

const FORMAS = [
  { valor: "avista", rotulo: "À vista", parcela: false },
  { valor: "banco", rotulo: "Financiado", parcela: true },
  { valor: "loja", rotulo: "Parcelado na loja", parcela: true },
] as const;
type Forma = (typeof FORMAS)[number]["valor"];
const PRAZOS = [6, 10, 12, 18, 24, 36, 48];

/** Os quatro jeitos de pagar, como figurinhas: o mesmo texto da loja, cada um com o seu desenho. */
const JEITOS = [
  {
    titulo: "À vista",
    texto: "Fechou o valor, é só levar.",
    icone: (
      <>
        <rect x="6" y="14" width="36" height="22" rx="5" />
        <circle cx="24" cy="25" r="5" />
        <path d="M12 20v10M36 20v10" />
      </>
    ),
  },
  {
    titulo: "Financiado pelo banco",
    texto: "A loja monta a proposta com o banco e avisa você da resposta.",
    icone: (
      <>
        <path d="M6 18 24 8l18 10Z" />
        <path d="M11 22v12M19 22v12M29 22v12M37 22v12M7 38h34" />
      </>
    ),
  },
  {
    titulo: "Parcelado na loja",
    texto: "Entrada e parcelas combinadas direto com a RC.",
    icone: (
      <>
        <rect x="7" y="11" width="34" height="29" rx="5" />
        <path d="M7 19h34M15 7v8M33 7v8" />
        <path d="M14 26h4M22 26h4M30 26h4M14 33h4M22 33h4" />
      </>
    ),
  },
  {
    titulo: "Sua usada na troca",
    texto: "A gente avalia sua moto ou carro como parte do pagamento.",
    icone: (
      <>
        <path d="M8 18h28l-7-7M40 30H12l7 7" />
      </>
    ),
  },
];

export function JeitosDePagar() {
  return (
    <ol className="jeitos">
      {JEITOS.map((j, i) => (
        <li key={j.titulo} className="jeito" data-n={i}>
          <svg
            className="jeito__icone"
            viewBox="0 0 48 48"
            fill="none"
            stroke="currentColor"
            strokeWidth="3"
            strokeLinecap="round"
            strokeLinejoin="round"
            aria-hidden
          >
            {j.icone}
          </svg>
          <strong className="display jeito__titulo">{j.titulo}</strong>
          <span>{j.texto}</span>
        </li>
      ))}
    </ol>
  );
}

export function Pagamento({
  veiculos,
  whatsapp,
  veiculoInicial = "",
}: {
  veiculos: VeiculoPublico[];
  whatsapp: string | null;
  /** id do veículo que já vem escolhido ("Fazer proposta" na página do anúncio) */
  veiculoInicial?: string;
}) {
  const [veiculoId, setVeiculoId] = useState(() =>
    veiculos.some((v) => String(v.id) === veiculoInicial) ? veiculoInicial : "",
  );
  const [forma, setForma] = useState<Forma>("loja");
  const [entrada, setEntrada] = useState("");
  const [prazo, setPrazo] = useState(2); // índice em PRAZOS
  const [troca, setTroca] = useState(false);
  const [usada, setUsada] = useState("");
  const [oferta, setOferta] = useState("");

  const veiculo = veiculos.find((v) => String(v.id) === veiculoId);
  const parcelado = FORMAS.find((f) => f.valor === forma)!.parcela;
  const entradaApi = valorParaApi(entrada);
  const ofertaApi = valorParaApi(oferta);

  const linhas = [
    "Olá! Quero fazer uma proposta pelo site.",
    veiculo
      ? `• Veículo: ${nomeComAno(veiculo)}${veiculo.preco ? ` (R$ ${precoVeiculo(veiculo.preco)})` : ""}`
      : "• Veículo: ainda estou escolhendo",
  ];
  if (ofertaApi && Number(ofertaApi) > 0) linhas.push(`• Minha oferta: ${moeda(ofertaApi)}`);
  linhas.push(`• Pagamento: ${FORMAS.find((f) => f.valor === forma)!.rotulo.toLowerCase()}`);
  if (parcelado) {
    if (entradaApi && Number(entradaApi) > 0) linhas.push(`• Entrada: ${moeda(entradaApi)}`);
    linhas.push(`• Parcelas: em ${PRAZOS[prazo]} vezes`);
  }
  if (troca) linhas.push(`• Tenho uma usada para a troca${usada.trim() ? `: ${usada.trim()}` : ""}`);
  const mensagem = linhas.join("\n");

  return (
    <section id="pagamento" className="faixa-secao faixa-secao--lavanda pagar" aria-labelledby="titulo-pagamento">
      <div className="cabeca">
        <h2 id="titulo-pagamento" className="display cabeca__titulo">
          <LinhaInflada cor="azul">Do jeito</LinhaInflada> <Etiqueta>que cabe.</Etiqueta>
        </h2>
        <p className="cabeca__apoio">Quatro jeitos de levar. Escolha o seu e faça sua proposta: a loja responde no WhatsApp.</p>
      </div>
      <div className="pagar__grade">
        <JeitosDePagar />

        <form
          id="proposta"
          className="proposta"
          onSubmit={(e) => {
            e.preventDefault();
            if (veiculo) contarClique(veiculo.id, "proposta"); // só conta proposta de um veículo
            window.open(linkWhats(whatsapp, mensagem), "_blank", "noopener");
          }}
        >
          <div>
            <p className="display proposta__titulo">Faça sua proposta</p>
            <p className="proposta__apoio">
              Diga quanto quer pagar e como. A loja responde no WhatsApp com o valor e as condições.
            </p>
          </div>

          <div>
            <label htmlFor="proposta-veiculo">Veículo</label>
            <select id="proposta-veiculo" value={veiculoId} onChange={(e) => setVeiculoId(e.target.value)}>
              <option value="">Ainda estou escolhendo</option>
              {veiculos.map((v) => (
                <option key={v.id} value={v.id}>
                  {nomeComAno(v)}
                  {v.preco ? ` — R$ ${precoVeiculo(v.preco)}` : ""}
                </option>
              ))}
            </select>
          </div>

          <div>
            <label htmlFor="proposta-oferta">Quanto você oferece? (R$)</label>
            <input
              id="proposta-oferta"
              type="text"
              inputMode="decimal"
              placeholder="Opcional"
              autoComplete="off"
              value={oferta}
              onChange={(e) => setOferta(e.target.value.replace(/[^\d.,]/g, ""))}
              onBlur={() => ofertaApi && setOferta(valorParaCampo(ofertaApi))}
            />
          </div>

          <fieldset>
            <legend>Pagamento</legend>
            <div className="proposta__opcoes">
              {FORMAS.map((f) => (
                <button key={f.valor} type="button" aria-pressed={forma === f.valor} onClick={() => setForma(f.valor)}>
                  {f.rotulo}
                </button>
              ))}
            </div>
          </fieldset>

          {parcelado && (
            <div className="proposta__dupla">
              <div>
                <label htmlFor="proposta-entrada">Entrada (R$)</label>
                <input
                  id="proposta-entrada"
                  type="text"
                  inputMode="decimal"
                  placeholder="Sem entrada"
                  autoComplete="off"
                  value={entrada}
                  onChange={(e) => setEntrada(e.target.value.replace(/[^\d.,]/g, ""))}
                  onBlur={() => entradaApi && setEntrada(valorParaCampo(entradaApi))}
                />
              </div>
              <div>
                <label id="rotulo-prazo">Parcelas</label>
                <div className="passo" role="group" aria-labelledby="rotulo-prazo">
                  <button type="button" aria-label="Menos parcelas" disabled={prazo === 0} onClick={() => setPrazo(prazo - 1)}>
                    −
                  </button>
                  <output aria-live="polite">{PRAZOS[prazo]}×</output>
                  <button
                    type="button"
                    aria-label="Mais parcelas"
                    disabled={prazo === PRAZOS.length - 1}
                    onClick={() => setPrazo(prazo + 1)}
                  >
                    +
                  </button>
                </div>
              </div>
            </div>
          )}

          <div>
            <label className="troca">
              <input type="checkbox" checked={troca} onChange={(e) => setTroca(e.target.checked)} />
              Tenho uma usada para dar na troca
            </label>
            {troca && (
              <input
                type="text"
                aria-label="Qual é a sua usada? (modelo e ano)"
                placeholder="Qual? Ex.: CG 150, 2015"
                value={usada}
                onChange={(e) => setUsada(e.target.value)}
                className="troca__qual"
                maxLength={80}
              />
            )}
          </div>

          <div>
            <p className="proposta__rotulo">A mensagem que vai para a loja</p>
            <p className="balao" aria-live="polite">
              {mensagem}
            </p>
          </div>

          <button type="submit" className="botao botao--grande">
            <IconeZap /> Enviar proposta no WhatsApp
          </button>
        </form>
      </div>
    </section>
  );
}
