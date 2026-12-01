"use client";

import { useState } from "react";
import useSWR from "swr";
import { TITULO_SECAO } from "@/components/gestao/visual";
import { Aviso, Botao, Carregando, Cartao, Etiqueta, useAcao } from "@/components/ui";
import { api, buscar, mensagemDe } from "@/lib/api";
import { dataHora } from "@/lib/formato";
import type { SessaoAparelho } from "@/lib/tipos";

/** "agora há pouco" nos primeiros minutos; depois, data e hora. */
function quando(iso: string): string {
  const minutos = (Date.now() - new Date(iso).getTime()) / 60000;
  return minutos < 10 ? "agora há pouco" : dataHora(iso);
}

/** Cartão "Aparelhos conectados" de Minha conta. */
export function Sessoes() {
  const { data: sessoes, error, mutate } = useSWR<SessaoAparelho[]>("/auth/sessoes", buscar);
  const [aviso, setAviso] = useState("");
  const acao = useAcao();
  const outras = sessoes?.filter((s) => !s.atual) ?? [];

  function sairDosOutros() {
    setAviso("");
    acao.executar(async () => {
      const r = await api<{ encerradas: number }>("/auth/sessoes/encerrar-outras", { metodo: "POST" });
      setAviso(r.encerradas === 1 ? "1 aparelho desconectado." : `${r.encerradas} aparelhos desconectados.`);
      await mutate();
    });
  }

  function encerrar(sessao: SessaoAparelho) {
    setAviso("");
    acao.executar(async () => {
      await api(`/auth/sessoes/${sessao.id}`, { metodo: "DELETE" });
      setAviso(`${sessao.dispositivo} desconectado.`);
      await mutate();
    });
  }

  return (
    <Cartao className="pad-cartao min-w-0">
      <h2 className={TITULO_SECAO}>Aparelhos conectados</h2>
      <p className="mt-2 text-sm text-suave">
        Onde a sua conta está aberta agora. Não reconhece algum? Saia dele e troque a senha.
      </p>
      {error && (
        <div className="mt-3">
          <Aviso>{mensagemDe(error)}</Aviso>
        </div>
      )}
      {!sessoes && !error && <Carregando />}
      {sessoes && (
        <ul className="lista-pontilhada mt-3">
          {sessoes.map((s) => (
            <li key={s.id} className="flex flex-wrap items-center justify-between gap-x-3 gap-y-2 py-3">
              <div className="min-w-0">
                <p className="flex flex-wrap items-center gap-2 font-semibold">
                  <span className="truncate">{s.dispositivo}</span>
                  {s.atual && <Etiqueta cor="azul">Este aparelho</Etiqueta>}
                </p>
                <p className="text-xs text-suave">
                  Último acesso: {s.atual ? "agora" : quando(s.ultimo_acesso)} · Entrou em {dataHora(s.criada_em)}
                  {s.ip_parcial && ` · Rede ${s.ip_parcial}`}
                  {s.dois_fatores && " · com duas etapas"}
                </p>
              </div>
              {!s.atual && (
                <Botao tom="neutro" pequeno disabled={acao.ocupado} onClick={() => encerrar(s)}>
                  Sair deste
                </Botao>
              )}
            </li>
          ))}
        </ul>
      )}
      {(acao.erro || aviso) && (
        <div className="mt-3 space-y-2">
          <Aviso>{acao.erro}</Aviso>
          {aviso && <Aviso tom="info">{aviso}</Aviso>}
        </div>
      )}
      {outras.length > 0 && (
        <Botao tom="perigo" className="mt-4" ocupado={acao.ocupado} onClick={sairDosOutros}>
          Sair de todos os outros aparelhos
        </Botao>
      )}
    </Cartao>
  );
}
