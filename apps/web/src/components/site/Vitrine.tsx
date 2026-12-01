"use client";

import { useEffect, useRef, useState } from "react";
import type { TipoVeiculo, VeiculoPublico } from "@/lib/tipos";
import { FAIXAS_PRECO, type FaixaPreco, ORDENS, type Ordem, naFaixa, semAcento } from "./anuncio";
import { AviseMe } from "./AviseMe";
import { Cartao } from "./Cartao";
import { IlustracaoVeiculo } from "./ilustracao";
import { IconeZap, TituloRastro } from "./pecas";

const POR_VEZ = 12;

function IconeLupa() {
  return (
    <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2.6" strokeLinecap="round" aria-hidden>
      <circle cx="10.5" cy="10.5" r="6.5" />
      <path d="m15.5 15.5 5 5" />
    </svg>
  );
}

/** Vitrine vazia ou filtro sem resultado: figurinha com a ilustração e a pergunta. */
function Vazio({ tipo, titulo, children }: { tipo: TipoVeiculo | ""; titulo: string; children: React.ReactNode }) {
  return (
    <div className="vazio">
      <div className="vazio__arte" aria-hidden>
        <IlustracaoVeiculo tipo={tipo || "moto"} marca="" modelo="" cor={null} />
        <span className="vazio__balao display">?</span>
      </div>
      <p className="display vazio__titulo">{titulo}</p>
      {children}
    </div>
  );
}

/** A vitrine: grade de figurinhas igual ao estoque, com seletor de tipo, faixa de preço, busca e ordem. */
export function Vitrine({
  veiculos,
  ilustrativo,
  whatsapp,
  linkLoja,
  tipo,
  aoMudarTipo,
  ordemInicial = "recentes",
  buscaInicial = "",
  faixaInicial = "",
}: {
  veiculos: VeiculoPublico[];
  ilustrativo: boolean;
  whatsapp: string | null;
  linkLoja: string;
  /** o filtro de tipo mora na página: os atalhos da primeira dobra também mexem nele */
  tipo: TipoVeiculo | "";
  aoMudarTipo: (tipo: TipoVeiculo | "") => void;
  ordemInicial?: Ordem;
  buscaInicial?: string;
  faixaInicial?: FaixaPreco | "";
}) {
  const [ordem, setOrdem] = useState<Ordem>(ordemInicial);
  const [busca, setBusca] = useState(buscaInicial);
  const [faixa, setFaixa] = useState<FaixaPreco | "">(faixaInicial);
  const [limite, setLimite] = useState(POR_VEZ);
  const conta = useRef<HTMLParagraphElement>(null);

  /**
   * Depois de tocar num filtro: se a contagem (e o primeiro veículo) ficou abaixo da tela, desce
   * até ela, para a pessoa ver o resultado e não só o botão mudar de cor.
   */
  function mostrarResultado() {
    window.requestAnimationFrame(() => {
      const el = conta.current;
      if (!el) return;
      const caixa = el.getBoundingClientRect();
      if (caixa.top >= 0 && caixa.bottom <= window.innerHeight - 140) return;
      const parado = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
      el.scrollIntoView({ block: "start", behavior: parado ? "auto" : "smooth" });
    });
  }

  const motos = veiculos.filter((v) => v.tipo === "moto").length;
  const carros = veiculos.length - motos;

  const termos = semAcento(busca).split(/\s+/).filter(Boolean);
  const doTipo = veiculos.filter((v) => !tipo || v.tipo === tipo);
  let lista = doTipo.filter((v) => {
    if (faixa && !naFaixa(v, faixa)) return false;
    const texto = semAcento(`${v.marca} ${v.modelo} ${v.ano_modelo ?? ""}`);
    return termos.every((termo) => texto.includes(termo));
  });
  if (ordem !== "recentes") {
    const sentido = ordem === "menor" ? 1 : -1;
    lista = [...lista].sort((a, b) => sentido * (Number(a.preco) - Number(b.preco)));
  }
  const visiveis = lista.slice(0, limite);
  const filtrando = tipo !== "" || termos.length > 0 || faixa !== "";

  // Os filtros viajam no endereço: voltar de um anúncio (ou mandar o link) abre a vitrine igual.
  // Sem a âncora, para o "voltar" devolver a rolagem onde estava e não o topo da seção.
  const gravado = useRef({ tipo, ordem, busca, faixa });
  useEffect(() => {
    const antes = gravado.current;
    // Só quando um filtro muda de verdade: ao montar, o histórico ainda é do roteador.
    if (antes.tipo === tipo && antes.ordem === ordem && antes.busca === busca && antes.faixa === faixa) return;
    gravado.current = { tipo, ordem, busca, faixa };
    const consulta = new URLSearchParams(window.location.search);
    const por = (nome: string, valor: string) => (valor ? consulta.set(nome, valor) : consulta.delete(nome));
    por("tipo", tipo);
    por("preco", faixa);
    por("ordem", ordem === "recentes" ? "" : ordem);
    por("busca", busca.trim());
    const texto = consulta.toString();
    try {
      window.history.replaceState(null, "", `${window.location.pathname}${texto ? `?${texto}` : ""}`);
    } catch {
      // alguns navegadores limitam trocas de endereço seguidas; o filtro funciona do mesmo jeito
    }
  }, [tipo, ordem, busca, faixa]);

  function limpar() {
    aoMudarTipo("");
    setBusca("");
    setFaixa("");
    setLimite(POR_VEZ);
  }

  const tipos: [TipoVeiculo | "", string, number][] = [
    ["", "Tudo", veiculos.length],
    ["moto", "Motos", motos],
    ["carro", "Carros", carros],
  ];

  return (
    <section id="vitrine" className="faixa-secao faixa-secao--creme vitrine" aria-labelledby="titulo-vitrine">
      <div className="cabeca">
        <h2 id="titulo-vitrine" className="display cabeca__titulo">
          <TituloRastro linhas={["Na loja", "agora."]} cor="amarelo" />
        </h2>
        <p className="cabeca__apoio">
          {veiculos.length === 0
            ? "A vitrine do site é o estoque da loja. Ela está sendo atualizada: deixe seu WhatsApp e a loja avisa quando chegar o que você procura."
            : "A vitrine do site é o estoque da loja: o que está aqui, está no pátio. Toque num veículo para ver tudo dele."}
        </p>
      </div>

      {veiculos.length === 0 ? (
        <div className="vitrine__sem-resultado">
          <Vazio tipo={tipo} titulo="Vitrine em atualização.">
            <p>A vitrine está sendo atualizada neste momento. Chame a loja e a gente diz o que tem no pátio hoje.</p>
            <a className="botao" href={linkLoja} target="_blank" rel="noopener">
              <IconeZap /> Perguntar no WhatsApp
            </a>
          </Vazio>
          <AviseMe tipo={tipo} />
        </div>
      ) : (
        <>
          {veiculos.length > 1 && (
            <div className="filtros">
              {motos > 0 && carros > 0 && (
                <div className="seletor" role="group" aria-label="Filtrar por tipo">
                  {tipos.map(([valor, rotulo, quantos]) => (
                    <button
                      key={valor}
                      type="button"
                      className="seletor__opcao"
                      data-tipo={valor || "tudo"}
                      aria-pressed={tipo === valor}
                      onClick={() => {
                        aoMudarTipo(valor);
                        setLimite(POR_VEZ);
                        mostrarResultado();
                      }}
                    >
                      <span className="seletor__arte" aria-hidden>
                        {valor ? (
                          <IlustracaoVeiculo
                            tipo={valor}
                            marca=""
                            modelo={valor === "moto" ? "CG 160" : "Renegade"}
                            cor={valor === "moto" ? "Vermelha" : "Azul"}
                          />
                        ) : (
                          <>
                            <IlustracaoVeiculo tipo="moto" marca="" modelo="" cor="Vermelha" />
                            <IlustracaoVeiculo tipo="carro" marca="" modelo="Renegade" cor="Azul" />
                          </>
                        )}
                      </span>
                      <span className="display seletor__rotulo">{rotulo}</span>
                      <span className="seletor__n">{quantos}</span>
                    </button>
                  ))}
                </div>
              )}

              <div className="filtros__linha">
                <div className="faixas-preco" role="group" aria-label="Faixa de preço">
                  {FAIXAS_PRECO.map((f) => {
                    const quantos = doTipo.filter((v) => naFaixa(v, f.valor)).length;
                    const ativa = faixa === f.valor;
                    return (
                      <button
                        key={f.valor}
                        type="button"
                        className="chip chip--preco"
                        aria-pressed={ativa}
                        disabled={!ativa && quantos === 0}
                        onClick={() => {
                          setFaixa(ativa ? "" : f.valor);
                          setLimite(POR_VEZ);
                          mostrarResultado();
                        }}
                      >
                        {f.rotulo} <span>{quantos}</span>
                      </button>
                    );
                  })}
                </div>
                <div className="filtros__campos">
                  <label className="campo campo--busca">
                    <span className="so-leitor">Buscar por marca ou modelo</span>
                    <IconeLupa />
                    <input
                      type="search"
                      placeholder="Marca ou modelo"
                      autoComplete="off"
                      enterKeyHint="search"
                      value={busca}
                      onChange={(e) => {
                        setBusca(e.target.value);
                        setLimite(POR_VEZ);
                      }}
                    />
                  </label>
                  <label className="campo campo--ordem">
                    <span className="so-leitor">Ordenar</span>
                    <select value={ordem} onChange={(e) => setOrdem(e.target.value as Ordem)}>
                      {ORDENS.map((o) => (
                        <option key={o.valor} value={o.valor}>
                          {o.rotulo}
                        </option>
                      ))}
                    </select>
                  </label>
                </div>
              </div>
            </div>
          )}

          <p ref={conta} className="vitrine__conta" role="status">
            <span>
              {filtrando
                ? `${lista.length} de ${veiculos.length} ${veiculos.length === 1 ? "veículo" : "veículos"}`
                : `${veiculos.length} ${veiculos.length === 1 ? "veículo" : "veículos"}`}
            </span>
            {filtrando && (
              <button type="button" className="vitrine__limpar" onClick={limpar}>
                Limpar filtros <span aria-hidden>✕</span>
              </button>
            )}
          </p>

          {lista.length === 0 ? (
            <div className="vitrine__sem-resultado">
              <Vazio tipo={tipo} titulo="Nada por aqui… ainda.">
                <p>
                  Nada encontrado com esse filtro. Pode ser que o veículo que você procura esteja chegando: deixe seu
                  WhatsApp e a loja avisa quando chegar.
                </p>
                <div className="vazio__acoes">
                  <button type="button" className="botao" onClick={limpar}>
                    Limpar filtros
                  </button>
                  <a className="botao botao--linha" href={linkLoja} target="_blank" rel="noopener">
                    <IconeZap /> Perguntar no WhatsApp
                  </a>
                </div>
              </Vazio>
              {/* a busca que não achou nada já vira o "o que procura" */}
              <AviseMe procuraInicial={busca.trim()} tipo={tipo} />
            </div>
          ) : (
            <div className="grade">
              {visiveis.map((v) => (
                <Cartao key={v.id} veiculo={v} whatsapp={whatsapp} />
              ))}
            </div>
          )}

          {lista.length > limite && (
            <div className="vitrine__mais">
              <button type="button" className="botao botao--linha" onClick={() => setLimite(limite + POR_VEZ)}>
                Mostrar mais {Math.min(POR_VEZ, lista.length - limite)}
              </button>
              <p>
                {visiveis.length} de {lista.length}
              </p>
            </div>
          )}

          {ilustrativo && (
            <p className="nota-demo">Ambiente de demonstração: veículos, preços e laudos ilustrativos.</p>
          )}
        </>
      )}
    </section>
  );
}
