"use client";

import Link from "next/link";
import { useRef, useState } from "react";
import { flushSync } from "react-dom";
import { LaudoVisual } from "@/components/placa/Laudo";
import { type FormatoPlaca, PlacaMercosul, placaCompleta } from "@/components/placa/PlacaMercosul";
import type { ProcedenciaPublica } from "@/lib/tipos";
import { caminhoVeiculo, fichaVeiculo, linkVeiculo, nomeVeiculo, queroEsse } from "./anuncio";
import { contarClique } from "./contagem";
import { BarrasInfladas, Preco } from "./pecas";

type Estado =
  | { fase: "espera" }
  | { fase: "consultando" }
  | { fase: "laudo"; laudo: ProcedenciaPublica }
  | { fase: "fora"; placa: string }
  | { fase: "erro"; mensagem: string };

const CONFERIDOS = ["Roubo e furto", "Leilão", "Restrição judicial (Renajud)", "Dados cadastrais"];
const pausa = (ms: number) => new Promise((ok) => setTimeout(ok, ms));
const semMovimento = () => window.matchMedia("(prefers-reduced-motion: reduce)").matches;

/**
 * A procedência: o que a consulta pela placa confere e a consulta para quem tem a placa em mãos.
 * O laudo de cada anúncio aparece na página dele quando a loja já fez a consulta — nem todo
 * veículo tem (pôr à venda sem laudo é permitido), então o texto não promete que todos têm.
 */
export function Procedencia({ whatsapp, linkLoja }: { whatsapp: string | null; linkLoja: string }) {
  const [placa, setPlaca] = useState("");
  const [formato, setFormato] = useState<FormatoPlaca>("moto");
  const [estado, setEstado] = useState<Estado>({ fase: "espera" });
  const resultado = useRef<HTMLDivElement>(null);
  const corrida = useRef(0); // descarta respostas de consultas antigas

  function trocarFormato(novo: FormatoPlaca) {
    if (novo === formato) return;
    // os caracteres viajam até o novo lugar (onde o navegador suporta)
    if (document.startViewTransition && !semMovimento()) {
      document.startViewTransition(() => flushSync(() => setFormato(novo)));
    } else {
      setFormato(novo);
    }
  }

  async function conferir() {
    const vez = ++corrida.current;
    setEstado({ fase: "consultando" });
    try {
      // a leitura dura pelo menos o tempo do feixe passar uma vez pela chapa
      const [resposta] = await Promise.all([
        fetch(`/api/publico/procedencia/${placa}`),
        pausa(semMovimento() ? 0 : 1150),
      ]);
      if (vez !== corrida.current) return;
      if (resposta.status === 404) setEstado({ fase: "fora", placa });
      else if (!resposta.ok) {
        const corpo = await resposta.json().catch(() => null);
        setEstado({ fase: "erro", mensagem: corpo?.detail ?? "Não deu para consultar agora. Tente de novo." });
      } else setEstado({ fase: "laudo", laudo: await resposta.json() });
    } catch {
      if (vez !== corrida.current) return;
      setEstado({ fase: "erro", mensagem: "Sem conexão. Tente de novo." });
    }
    // o resultado abre logo abaixo: traz para a tela quem estava olhando para a placa
    requestAnimationFrame(() =>
      resultado.current?.scrollIntoView({ block: "nearest", behavior: semMovimento() ? "auto" : "smooth" }),
    );
  }

  function digitar(valor: string) {
    corrida.current++;
    setPlaca(valor);
    if (estado.fase !== "espera") setEstado({ fase: "espera" });
  }

  const consultando = estado.fase === "consultando";
  const pronta = placaCompleta(placa);

  return (
    <section id="procedencia" className="faixa-secao faixa-secao--branco garantia" aria-labelledby="titulo-procedencia">
      <div className="garantia__grade">
        <div className="garantia__texto">
          <h2 id="titulo-procedencia" className="display cabeca__titulo">
            <BarrasInfladas className="cabeca__barras" cor="lavanda" />
            Consulte o laudo <span>pela placa.</span>
          </h2>
          <p className="cabeca__apoio">
            A consulta de procedência confere a placa nas bases abaixo. Cada anúncio mostra o laudo quando ele já foi
            feito; se tiver a placa de um veículo da loja, confira aqui.
          </p>
          <ul className="garantia__itens">
            {CONFERIDOS.map((item) => (
              <li key={item} className="chip chip--estatico">
                {item}
              </li>
            ))}
          </ul>
        </div>

        <div className="garantia__consulta">
          <p className="garantia__rotulo">Confira o laudo pela placa</p>
          <div className="formato" role="group" aria-label="Formato da placa">
            <button type="button" aria-pressed={formato === "moto"} onClick={() => trocarFormato("moto")}>
              Moto
            </button>
            <button type="button" aria-pressed={formato === "carro"} onClick={() => trocarFormato("carro")}>
              Carro
            </button>
          </div>
          <div className="garantia__placa" data-formato={formato}>
            <PlacaMercosul
              valor={placa}
              formato={formato}
              aoMudar={digitar}
              aoConfirmar={conferir}
              estado={consultando ? "consultando" : "livre"}
              rotulo="Placa de um veículo da loja (7 caracteres)"
              transicao
            />
          </div>
          <button type="button" className="botao botao--amarelo botao--grande" disabled={!pronta || consultando} onClick={conferir}>
            {consultando ? "Lendo a placa" : "Conferir o laudo"}
          </button>
        </div>
      </div>

      <div ref={resultado} className="garantia__resultado" aria-live="polite">
        {estado.fase === "laudo" && (
          // a chave refaz a coreografia a cada novo laudo
          <div key={`${estado.laudo.veiculo.id}-${estado.laudo.placa}`} className="garantia__laudo">
            <div className="achado">
              <div>
                <p className="achado__rotulo">Na vitrine da RC</p>
                <p className="display achado__nome">{nomeVeiculo(estado.laudo.veiculo)}</p>
                {fichaVeiculo(estado.laudo.veiculo).length > 0 && (
                  <p className="ficha">
                    {fichaVeiculo(estado.laudo.veiculo).map((item) => (
                      <span key={item}>{item}</span>
                    ))}
                  </p>
                )}
              </div>
              <Preco valor={estado.laudo.veiculo.preco} />
            </div>
            <LaudoVisual
              semaforo={estado.laudo.semaforo}
              itens={estado.laudo.itens}
              historico={estado.laudo.historico}
              consultadoEm={estado.laudo.consultado_em}
              ilustrativo={estado.laudo.ilustrativo}
              semLaudo="A loja ainda não fez a consulta de procedência deste veículo. Pergunte no WhatsApp."
            />
            <div className="garantia__fecho">
              <Link className="botao botao--amarelo" href={caminhoVeiculo(estado.laudo.veiculo)} prefetch={false}>
                Ver o veículo
              </Link>
              <a
                className="botao botao--claro"
                href={linkVeiculo(whatsapp, estado.laudo.veiculo)}
                target="_blank"
                rel="noopener"
                onClick={() => contarClique(estado.laudo.veiculo.id, "cartao")}
              >
                {queroEsse(estado.laudo.veiculo.tipo)}
              </a>
            </div>
          </div>
        )}

        {estado.fase === "fora" && (
          <div className="fora">
            <p>Essa não é da nossa vitrine.</p>
            <p>
              A placa {estado.placa} não está entre os veículos à venda na RC Motos. O laudo daqui vale para o que
              está na loja — confira a placa ou escolha um veículo da vitrine.
            </p>
            <div className="garantia__fecho">
              <a className="botao botao--amarelo" href="#vitrine">
                Ver a vitrine
              </a>
              <a className="botao botao--claro" href={linkLoja} target="_blank" rel="noopener">
                Falar com a loja
              </a>
            </div>
          </div>
        )}

        {estado.fase === "erro" && (
          <div className="fora" role="alert">
            <p>Não deu para ler.</p>
            <p>{estado.mensagem}</p>
            <div className="garantia__fecho">
              <button type="button" className="botao botao--amarelo" onClick={conferir} disabled={!pronta}>
                Tentar de novo
              </button>
            </div>
          </div>
        )}
      </div>
    </section>
  );
}
