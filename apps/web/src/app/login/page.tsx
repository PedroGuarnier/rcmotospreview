"use client";

import Image from "next/image";
import { useRouter } from "next/navigation";
import { useState } from "react";
import { useSWRConfig } from "swr";
import { paginaInicial } from "@/components/Sessao";
import { Aviso, Barras, Botao, Campo, useAcao } from "@/components/ui";
import { api } from "@/lib/api";
import type { Eu, SegundaEtapa } from "@/lib/tipos";

export default function Login() {
  const router = useRouter();
  const { mutate } = useSWRConfig();
  const [email, setEmail] = useState("");
  const [senha, setSenha] = useState("");
  // Verificação em duas etapas: depois da senha certa, pede o código do aplicativo.
  const [segundaEtapa, setSegundaEtapa] = useState<SegundaEtapa | null>(null);
  const [codigo, setCodigo] = useState("");
  const [recuperacao, setRecuperacao] = useState(false);
  const { ocupado, erro, executar, limparErro } = useAcao();

  async function concluir(eu: Eu) {
    await mutate("/auth/eu", eu, { revalidate: false });
    router.replace(paginaInicial(eu));
  }

  function entrar(e: React.FormEvent) {
    e.preventDefault();
    executar(async () => {
      const resposta = await api<Eu | SegundaEtapa>("/auth/entrar", { corpo: { email, senha } });
      if ("segunda_etapa" in resposta) {
        setSenha("");
        setCodigo("");
        setRecuperacao(false);
        setSegundaEtapa(resposta);
        return;
      }
      await concluir(resposta);
    });
  }

  function confirmarCodigo(e: React.FormEvent) {
    e.preventDefault();
    executar(async () => {
      const eu = await api<Eu>("/auth/entrar/codigo", { corpo: { codigo } });
      await concluir(eu);
    });
  }

  function voltar() {
    limparErro();
    setSegundaEtapa(null);
    setCodigo("");
  }

  return (
    <div className="relative grid min-h-dvh place-items-center overflow-hidden bg-tinta px-4 py-10">
      <div
        aria-hidden
        className="absolute -right-40 -top-40 size-[520px] rounded-full bg-azul/50 blur-3xl"
      />
      <div className="relative w-full max-w-sm">
        <div className="mb-8 text-center text-white">
          <Image src="/logo.png" alt="RC Motos — Deus é fiel" width={112} height={112} priority className="mx-auto" />
          <p className="mt-6 flex items-center justify-center gap-2 text-xs font-bold uppercase tracking-[0.25em] text-amarelo">
            <Barras /> Sistema da loja
          </p>
          <h1 className="display mt-2 text-4xl">
            RC Motos <span className="text-amarelo">Digital</span>
          </h1>
        </div>
        {segundaEtapa ? (
          <form onSubmit={confirmarCodigo} className="space-y-4 rounded-3xl bg-white p-6 shadow-2xl">
            <div>
              <h2 className="text-lg font-bold">Verificação em duas etapas</h2>
              <p className="mt-1 text-sm text-suave">
                {recuperacao
                  ? "Digite um dos códigos de recuperação que você guardou. Cada um vale uma vez."
                  : "Abra o aplicativo autenticador no celular e digite o código de 6 dígitos da RC Motos."}
              </p>
            </div>
            {recuperacao ? (
              <Campo
                key="recuperacao"
                rotulo="Código de recuperação"
                autoComplete="off"
                autoCapitalize="characters"
                spellCheck={false}
                required
                autoFocus
                placeholder="XXXXX-XXXXX"
                maxLength={14}
                value={codigo}
                onChange={(e) => setCodigo(e.target.value.toUpperCase())}
              />
            ) : (
              <Campo
                key="aplicativo"
                rotulo="Código do aplicativo"
                inputMode="numeric"
                autoComplete="one-time-code"
                pattern="[0-9 ]{6,7}"
                required
                autoFocus
                placeholder="000000"
                maxLength={7}
                value={codigo}
                onChange={(e) => setCodigo(e.target.value.replace(/[^\d ]/g, ""))}
                className="num"
              />
            )}
            <Aviso>{erro}</Aviso>
            <Botao type="submit" ocupado={ocupado} className="w-full">
              Confirmar
            </Botao>
            <div className="flex flex-wrap items-center justify-between gap-2 text-sm">
              <button type="button" onClick={voltar} className="font-semibold text-azul hover:underline">
                ← Voltar
              </button>
              <button
                type="button"
                onClick={() => {
                  limparErro();
                  setCodigo("");
                  setRecuperacao((r) => !r);
                }}
                className="font-semibold text-azul hover:underline"
              >
                {recuperacao ? "Usar o código do aplicativo" : "Perdi o celular"}
              </button>
            </div>
            <p className="text-center text-xs text-suave">
              Você tem {segundaEtapa.minutos} minutos para digitar o código. Sem o celular e sem os
              códigos de recuperação, peça ao dono da loja para redefinir.
            </p>
          </form>
        ) : (
          <form onSubmit={entrar} className="space-y-4 rounded-3xl bg-white p-6 shadow-2xl">
            <Campo
              rotulo="E-mail"
              type="email"
              autoComplete="username"
              required
              autoFocus
              value={email}
              onChange={(e) => setEmail(e.target.value)}
            />
            <Campo
              rotulo="Senha"
              type="password"
              autoComplete="current-password"
              required
              value={senha}
              onChange={(e) => setSenha(e.target.value)}
            />
            <Aviso>{erro}</Aviso>
            <Botao type="submit" ocupado={ocupado} className="w-full">
              Entrar
            </Botao>
            <p className="text-center text-xs text-suave">
              Esqueceu a senha? Peça ao dono da loja para redefinir.
            </p>
          </form>
        )}
      </div>
    </div>
  );
}
