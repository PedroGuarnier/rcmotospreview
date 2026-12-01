"use client";

import Image from "next/image";
import { useRef } from "react";
import { IlustracaoVeiculo } from "./ilustracao";
import { Barras } from "./pecas";

/**
 * Figurinha decorativa que dá para arrastar com o mouse (ou caneta) e soltar em outro lugar.
 * No toque ela só dá um giro: arrastar com o dedo seria rolar a página, e a rolagem é de quem lê.
 * Volta ao lugar ao recarregar. Decorativa: fora do teclado e do leitor de tela.
 */
function Arrastavel({ className, children }: { className: string; children: React.ReactNode }) {
  const el = useRef<HTMLSpanElement>(null);
  const arrasto = useRef<{ x: number; y: number; dx: number; dy: number; id: number } | null>(null);
  const pos = useRef({ x: 0, y: 0 });

  function aplicar() {
    el.current?.style.setProperty("--arrasto-x", `${pos.current.x}px`);
    el.current?.style.setProperty("--arrasto-y", `${pos.current.y}px`);
  }

  return (
    <span
      ref={el}
      className={`adesivo ${className}`}
      aria-hidden
      onPointerDown={(e) => {
        if (e.pointerType === "touch" || e.button !== 0) return;
        e.preventDefault();
        e.currentTarget.setPointerCapture(e.pointerId);
        arrasto.current = { x: e.clientX, y: e.clientY, dx: pos.current.x, dy: pos.current.y, id: e.pointerId };
        e.currentTarget.dataset.arrastando = "";
      }}
      onPointerMove={(e) => {
        const a = arrasto.current;
        if (!a || a.id !== e.pointerId) return;
        pos.current = { x: a.dx + e.clientX - a.x, y: a.dy + e.clientY - a.y };
        aplicar();
      }}
      onPointerUp={(e) => {
        if (e.pointerType === "touch") {
          // no toque: um giro rápido (a animação some com prefers-reduced-motion)
          const alvo = e.currentTarget;
          delete alvo.dataset.giro;
          void alvo.offsetWidth;
          alvo.dataset.giro = "";
          return;
        }
        arrasto.current = null;
        delete e.currentTarget.dataset.arrastando;
      }}
      onPointerCancel={(e) => {
        arrasto.current = null;
        delete e.currentTarget.dataset.arrastando;
      }}
      onAnimationEnd={(e) => delete e.currentTarget.dataset.giro}
    >
      {children}
    </span>
  );
}

/** As figurinhas soltas da primeira dobra: o selo da loja, uma moto, um carro e as barras. */
export function Figurinhas({ motos, carros }: { motos: boolean; carros: boolean }) {
  return (
    <div className="adesivos" aria-hidden>
      <Arrastavel className="adesivo--selo">
        <Image src="/logo.png" alt="" width={150} height={150} draggable={false} />
      </Arrastavel>
      {motos && (
        <Arrastavel className="adesivo--moto">
          <IlustracaoVeiculo tipo="moto" marca="Honda" modelo="CG 160" cor="Vermelha" />
        </Arrastavel>
      )}
      {carros && (
        <Arrastavel className="adesivo--carro">
          <IlustracaoVeiculo tipo="carro" marca="Fiat" modelo="Uno" cor="Branco" />
        </Arrastavel>
      )}
      <Arrastavel className="adesivo--barras">
        <Barras />
      </Arrastavel>
    </div>
  );
}
