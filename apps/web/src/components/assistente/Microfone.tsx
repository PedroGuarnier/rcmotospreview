"use client";

import { useEffect, useRef, useState } from "react";
import { api, mensagemDe } from "@/lib/api";
import type { AssistenteAudio } from "@/lib/tipos";

// Falar com o assistente: grava no navegador, manda para /assistente/audio (o servidor
// transcreve e não guarda o áudio) e o texto segue como uma mensagem digitada. Nada é
// gravado no sistema sem a confirmação de sempre.

const MAXIMO_SEGUNDOS = 120;
const MINIMO_MS = 800;
// Chrome/Edge/Android: webm; Safari/iPhone: mp4; Firefox: ogg.
const FORMATOS = ["audio/webm;codecs=opus", "audio/webm", "audio/mp4", "audio/ogg;codecs=opus"];
const EXTENSAO: Record<string, string> = { "audio/webm": "webm", "audio/mp4": "m4a", "audio/ogg": "ogg" };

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
 * para a conversa.
 */
export function useMicrofone(aoTranscrever: (texto: string) => void, aoErro: (mensagem: string) => void) {
  const [fase, setFase] = useState<FaseMicrofone>("parado");
  const [segundos, setSegundos] = useState(0);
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

  function soltarMicrofone() {
    window.clearInterval(relogio.current);
    fluxo.current?.getTracks().forEach((t) => t.stop());
    fluxo.current = null;
  }

  // Saiu da tela gravando: para sem mandar nada.
  useEffect(
    () => () => {
      descartar.current = true;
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
    if (fase !== "parado") return;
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
        callbacks.current.aoErro("O áudio ficou curto demais. Toque no microfone, fale e toque em Enviar.");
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
      if (s >= MAXIMO_SEGUNDOS) terminar();
    }, 250);
  }

  /** Para e manda para o assistente. */
  function terminar() {
    window.clearInterval(relogio.current);
    if (gravador.current?.state === "recording") gravador.current.stop();
  }

  /** Para sem mandar. */
  function cancelar() {
    descartar.current = true;
    terminar();
  }

  return { fase, segundos, comecar, terminar, cancelar };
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
