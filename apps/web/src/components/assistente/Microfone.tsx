"use client";

import { useEffect, useRef, useState } from "react";
import { api, mensagemDe } from "@/lib/api";
import type { AssistenteAudio } from "@/lib/tipos";

// Falar com o assistente, como no WhatsApp: segura o botão para gravar, solta para enviar e
// arrasta para o lado para cancelar. Grava no navegador, manda para /assistente/audio (o servidor
// transcreve e não guarda o áudio) e o texto segue como uma mensagem digitada. Nada é
// gravado no sistema sem a confirmação de sempre.

const MAXIMO_SEGUNDOS = 120;
const MINIMO_MS = 800;
/** Quanto arrastar para a esquerda (px) para cancelar a gravação. */
export const ARRASTE_CANCELA = 90;
// Chrome/Edge/Android: webm; Safari/iPhone: mp4; Firefox: ogg.
const FORMATOS = ["audio/webm;codecs=opus", "audio/webm", "audio/mp4", "audio/ogg;codecs=opus"];
const EXTENSAO: Record<string, string> = { "audio/webm": "webm", "audio/mp4": "m4a", "audio/ogg": "ogg" };
const DICA_SEGURAR = "Segure o microfone enquanto fala e solte para enviar.";

export type FaseMicrofone = "parado" | "pedindo" | "gravando" | "transcrevendo";

export function microfoneDisponivel(): boolean {
  return (
    typeof window !== "undefined" &&
    typeof window.MediaRecorder !== "undefined" &&
    !!navigator.mediaDevices?.getUserMedia
  );
}

function formatoSuportado(): string {
  return FORMATOS.find((f) => MediaRecorder.isTypeSupported?.(f)) ?? "";
}

function erroDoMicrofone(erro: unknown): string {
  const nome = erro instanceof DOMException ? erro.name : "";
  if (nome === "NotAllowedError" || nome === "SecurityError") {
    return "O navegador não liberou o microfone. Toque no cadeado ao lado do endereço, permita o microfone e tente de novo.";
  }
  if (nome === "NotFoundError" || nome === "OverconstrainedError") {
    return "Nenhum microfone encontrado neste aparelho.";
  }
  if (nome === "NotReadableError") {
    return "O microfone está sendo usado por outro aplicativo. Feche o outro e tente de novo.";
  }
  return "Não deu para usar o microfone. Escreva a mensagem ou tente de novo.";
}

/**
 * Gravador do assistente. `aoTranscrever` recebe o texto entendido; `aoErro`, a mensagem pronta
 * para a conversa. `dica` é um aviso curto para mostrar perto do botão (some sozinho).
 */
export function useMicrofone(aoTranscrever: (texto: string) => void, aoErro: (mensagem: string) => void) {
  const [fase, setFaseEstado] = useState<FaseMicrofone>("parado");
  const [segundos, setSegundos] = useState(0);
  const [dica, setDica] = useState<string | null>(null);
  // A fase também numa ref: o "soltar" pode chegar antes de a tela redesenhar.
  const faseAtual = useRef<FaseMicrofone>("parado");
  const soltouAntes = useRef(false); // soltou enquanto o navegador pedia o microfone
  const tempoDica = useRef<number | undefined>(undefined);
  const gravador = useRef<MediaRecorder | null>(null);
  const fluxo = useRef<MediaStream | null>(null);
  const pedacos = useRef<Blob[]>([]);
  const inicio = useRef(0);
  const descartar = useRef(false);
  const relogio = useRef<number | undefined>(undefined);
  const callbacks = useRef({ aoTranscrever, aoErro });
  useEffect(() => {
    callbacks.current = { aoTranscrever, aoErro };
  });

  function setFase(nova: FaseMicrofone) {
    faseAtual.current = nova;
    setFaseEstado(nova);
  }

  function mostrarDica(texto: string) {
    window.clearTimeout(tempoDica.current);
    setDica(texto);
    tempoDica.current = window.setTimeout(() => setDica(null), 4500);
  }

  function soltarMicrofone() {
    window.clearInterval(relogio.current);
    fluxo.current?.getTracks().forEach((t) => t.stop());
    fluxo.current = null;
  }

  // Saiu da tela gravando: para sem mandar nada.
  useEffect(
    () => () => {
      descartar.current = true;
      window.clearTimeout(tempoDica.current);
      if (gravador.current?.state === "recording") gravador.current.stop();
      soltarMicrofone();
    },
    [],
  );

  async function transcrever(audio: Blob) {
    setFase("transcrevendo");
    const tipo = audio.type.split(";")[0] || "audio/webm";
    const arquivo = new File([audio], `audio.${EXTENSAO[tipo] ?? "webm"}`, { type: audio.type || tipo });
    try {
      const { texto } = await api<AssistenteAudio>("/assistente/audio", { arquivo });
      callbacks.current.aoTranscrever(texto);
    } catch (erro) {
      callbacks.current.aoErro(mensagemDe(erro));
    } finally {
      setFase("parado");
    }
  }

  async function comecar() {
    if (faseAtual.current !== "parado") return;
    soltouAntes.current = false;
    window.clearTimeout(tempoDica.current);
    setDica(null);
    setFase("pedindo");
    let stream: MediaStream;
    try {
      stream = await navigator.mediaDevices.getUserMedia({
        audio: { echoCancellation: true, noiseSuppression: true, autoGainControl: true },
      });
    } catch (erro) {
      setFase("parado");
      callbacks.current.aoErro(erroDoMicrofone(erro));
      return;
    }
    fluxo.current = stream;
    if (soltouAntes.current) {
      // Primeira vez: o navegador perguntou e a pessoa já tinha soltado o botão.
      soltarMicrofone();
      setFase("parado");
      mostrarDica("Microfone liberado. Agora segure o botão enquanto fala e solte para enviar.");
      return;
    }
    const formato = formatoSuportado();
    let rec: MediaRecorder;
    try {
      rec = new MediaRecorder(stream, formato ? { mimeType: formato } : undefined);
    } catch (erro) {
      soltarMicrofone();
      setFase("parado");
      callbacks.current.aoErro(erroDoMicrofone(erro));
      return;
    }
    pedacos.current = [];
    descartar.current = false;
    rec.ondataavailable = (e) => {
      if (e.data.size > 0) pedacos.current.push(e.data);
    };
    rec.onstop = () => {
      soltarMicrofone();
      const duracao = Date.now() - inicio.current;
      if (descartar.current) {
        setFase("parado");
        return;
      }
      if (duracao < MINIMO_MS) {
        setFase("parado");
        mostrarDica(DICA_SEGURAR);
        return;
      }
      transcrever(new Blob(pedacos.current, { type: rec.mimeType || formato }));
    };
    gravador.current = rec;
    inicio.current = Date.now();
    setSegundos(0);
    rec.start(1000);
    setFase("gravando");
    relogio.current = window.setInterval(() => {
      const s = Math.floor((Date.now() - inicio.current) / 1000);
      setSegundos(s);
      if (s >= MAXIMO_SEGUNDOS) parar();
    }, 250);
  }

  function parar() {
    window.clearInterval(relogio.current);
    if (gravador.current?.state === "recording") gravador.current.stop();
  }

  /** Soltou o botão: manda o que gravou (se o microfone ainda não abriu, não grava). */
  function soltar() {
    if (faseAtual.current === "pedindo") soltouAntes.current = true;
    else if (faseAtual.current === "gravando") parar();
  }

  /** Arrastou para o lado (ou o toque foi interrompido): para sem mandar. */
  function cancelar() {
    if (faseAtual.current === "pedindo") {
      soltouAntes.current = true;
      return;
    }
    if (faseAtual.current !== "gravando") return;
    descartar.current = true;
    parar();
    mostrarDica("Áudio cancelado.");
  }

  return { fase, segundos, dica, comecar, soltar, cancelar };
}

export type Microfone = ReturnType<typeof useMicrofone>;

/**
 * Botão de segurar: aperta e grava, solta e manda, arrasta para a esquerda e cancela.
 * Pelo teclado (Espaço ou Enter), segurar a tecla faz o mesmo; Esc cancela.
 * `aoArrastar` recebe quanto o dedo andou para a esquerda (para a tela acompanhar).
 */
export function BotaoSegurar({
  microfone,
  desligado,
  aoArrastar,
}: {
  microfone: Microfone;
  desligado: boolean;
  aoArrastar: (px: number) => void;
}) {
  const inicioX = useRef<number | null>(null);
  const ativo = microfone.fase === "gravando" || microfone.fase === "pedindo";

  function terminarToque(enviar: boolean) {
    if (inicioX.current === null) return;
    inicioX.current = null;
    aoArrastar(0);
    if (enviar) microfone.soltar();
    else microfone.cancelar();
  }

  return (
    <button
      type="button"
      disabled={desligado || microfone.fase === "transcrevendo"}
      aria-label="Segure para gravar um áudio e solte para enviar"
      title="Segure para falar"
      onContextMenu={(e) => e.preventDefault()}
      onPointerDown={(e) => {
        if (e.button !== 0 || microfone.fase !== "parado") return;
        e.preventDefault();
        e.currentTarget.setPointerCapture(e.pointerId);
        inicioX.current = e.clientX;
        aoArrastar(0);
        microfone.comecar();
      }}
      onPointerMove={(e) => {
        if (inicioX.current === null) return;
        const dx = Math.max(0, inicioX.current - e.clientX);
        if (dx > ARRASTE_CANCELA) terminarToque(false);
        else aoArrastar(dx);
      }}
      onPointerUp={() => terminarToque(true)}
      onPointerCancel={() => terminarToque(false)}
      onKeyDown={(e) => {
        if (e.key === "Escape") {
          microfone.cancelar();
          return;
        }
        if ((e.key === " " || e.key === "Enter") && !e.repeat) {
          e.preventDefault();
          if (microfone.fase === "parado") microfone.comecar();
        }
      }}
      onKeyUp={(e) => {
        if (e.key === " " || e.key === "Enter") {
          e.preventDefault();
          microfone.soltar();
        }
      }}
      onBlur={() => microfone.cancelar()}
      className={`assistente__segurar inline-flex size-11 shrink-0 items-center justify-center rounded-full transition-[transform,background-color] disabled:cursor-not-allowed disabled:opacity-50 ${
        ativo ? "scale-125 bg-vermelho text-white" : "bg-amarelo text-tinta hover:bg-amarelo-escuro"
      }`}
    >
      <IconeMicrofone className="size-6" />
    </button>
  );
}

export function IconeMicrofone({ className = "size-5" }: { className?: string }) {
  return (
    <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth={2} strokeLinecap="round" strokeLinejoin="round" aria-hidden className={className}>
      <rect x="9" y="2.5" width="6" height="12" rx="3" />
      <path d="M5 11a7 7 0 0 0 14 0M12 18v3.5" />
    </svg>
  );
}

export function tempo(segundos: number): string {
  return `${Math.floor(segundos / 60)}:${String(segundos % 60).padStart(2, "0")}`;
}

export const LIMITE_MICROFONE = MAXIMO_SEGUNDOS;
