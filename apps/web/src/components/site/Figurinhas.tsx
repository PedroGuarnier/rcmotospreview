"use client";

import Image from "next/image";
import { useRef } from "react";
import { IlustracaoVeiculo } from "./ilustracao";
import { Barras } from "./pecas";

/** Cores de figurinha para a troca sem movimento (a última volta à cor original). */
const CORES = ["var(--coral)", "var(--menta)", "var(--lilas)", "#fff"];

/**
 * Figurinha decorativa: um clique ou toque dá um giro nela; com o mouse (ou caneta) também dá para
 * arrastar e soltar em outro lugar. No toque não arrasta: arrastar com o dedo seria rolar a página,
 * e a rolagem é de quem lê. Com movimento reduzido, em vez do giro a figurinha troca de cor.
 * Volta ao lugar ao recarregar. Decorativa: fora do teclado e do leitor de tela.
 */
function Arrastavel({ className, children }: { className: string; children: React.ReactNode }) {
  const el = useRef<HTMLSpanElement>(null);
  const arrasto = useRef<{
    x: number;
    y: number;
    dx: number;
    dy: number;
    id: number;
    moveu: boolean;
  } | null>(null);
  const pos = useRef({ x: 0, y: 0 });

  function aplicar() {
    el.current?.style.setProperty("--arrasto-x", `${pos.current.x}px`);
    el.current?.style.setProperty("--arrasto-y", `${pos.current.y}px`);
  }

  function girar(alvo: HTMLSpanElement) {
    if (window.matchMedia("(prefers-reduced-motion: reduce)").matches) {
      // sem animação: a figurinha troca de cor, na hora
      const i = (Number(alvo.dataset.cor ?? 0) + 1) % (CORES.length + 1);
      if (i === 0) {
        delete alvo.dataset.cor;
        alvo.style.removeProperty("background");
      } else {
        alvo.dataset.cor = String(i);
        alvo.style.background = CORES[i - 1];
      }
      return;
    }
    delete alvo.dataset.giro;
    void alvo.offsetWidth;
    alvo.dataset.giro = "";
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
        arrasto.current = {
          x: e.clientX,
          y: e.clientY,
          dx: pos.current.x,
          dy: pos.current.y,
          id: e.pointerId,
          moveu: false,
        };
      }}
      onPointerMove={(e) => {
        const a = arrasto.current;
        if (!a || a.id !== e.pointerId) return;
        if (!a.moveu) {
          // só vira arrasto depois de andar uns pixels; antes disso, é clique
          if (Math.hypot(e.clientX - a.x, e.clientY - a.y) < 5) return;
          a.moveu = true;
          e.currentTarget.dataset.arrastando = "";
        }
        pos.current = { x: a.dx + e.clientX - a.x, y: a.dy + e.clientY - a.y };
        aplicar();
      }}
      onPointerUp={(e) => {
        if (e.pointerType === "touch") {
          girar(e.currentTarget);
          return;
        }
        const a = arrasto.current;
        if (!a || a.id !== e.pointerId) return;
        arrasto.current = null;
        delete e.currentTarget.dataset.arrastando;
        if (!a.moveu) girar(e.currentTarget);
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
