"use client";

import { useState } from "react";
import { Barras } from "./pecas";

/**
 * Faixa de tinta com frases rolando em loop (marquee). Para no hover, no foco e no botão; com
 * `prefers-reduced-motion`, fica parada e as frases quebram em linhas. Só frases verdadeiras:
 * quem chama passa o que o site já diz (quantidade na loja, cidade, horário configurado).
 */
export function Faixa({ frases, cor = "tinta" }: { frases: string[]; cor?: "tinta" | "azul" }) {
  const [pausada, setPausada] = useState(false);
  const lista = (copia: boolean) => (
    <ul className="faixa__lista" aria-hidden={copia || undefined}>
      {frases.map((frase, i) => (
        <li key={i}>
          <span>{frase}</span>
          <Barras />
        </li>
      ))}
    </ul>
  );
  return (
    <div className={`faixa faixa--${cor}`} data-pausada={pausada || undefined}>
      <div className="faixa__trilho">
        {lista(false)}
        {lista(true)}
      </div>
      <button
        type="button"
        className="faixa__pausa"
        aria-pressed={pausada}
        aria-label={pausada ? "Continuar a faixa de avisos" : "Pausar a faixa de avisos"}
        onClick={() => setPausada(!pausada)}
      >
        <span aria-hidden>{pausada ? "▶" : "❚❚"}</span>
      </button>
    </div>
  );
}
