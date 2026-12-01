"use client";

import { useState } from "react";
import useSWR from "swr";
import { TITULO_SECAO } from "@/components/gestao/visual";
import { Aviso, Botao, Carregando, Cartao, useAcao } from "@/components/ui";
import { api, buscar, mensagemDe } from "@/lib/api";
import { PERFIL } from "@/lib/formato";
import type { ConfiguracaoSeguranca, Perfil } from "@/lib/tipos";

function Formulario({
  atual,
  aoSalvar,
}: {
  atual: ConfiguracaoSeguranca;
  aoSalvar: (nova: ConfiguracaoSeguranca) => void;
}) {
  const [perfis, setPerfis] = useState<Perfil[]>(atual.dois_fatores_perfis);
  const [salvo, setSalvo] = useState(false);
  const acao = useAcao();
  const mudou =
    perfis.length !== atual.dois_fatores_perfis.length || perfis.some((p) => !atual.dois_fatores_perfis.includes(p));

  function alternar(perfil: Perfil, marcado: boolean) {
    setSalvo(false);
    setPerfis((lista) => (marcado ? [...lista, perfil] : lista.filter((p) => p !== perfil)));
  }

  function salvar(e: React.FormEvent) {
    e.preventDefault();
    setSalvo(false);
    acao.executar(async () => {
      const nova = await api<ConfiguracaoSeguranca>("/seguranca/configuracao", {
        metodo: "PUT",
        corpo: { dois_fatores_perfis: perfis },
      });
      aoSalvar(nova);
      setPerfis(nova.dois_fatores_perfis);
      setSalvo(true);
    });
  }

  return (
    <form onSubmit={salvar} className="mt-5 space-y-4">
      <fieldset>
        <legend className="mb-2 pl-1 text-sm font-semibold">Exigir para</legend>
        <ul className="lista-pontilhada rounded-bloco border-[1.5px] border-borda">
          {atual.perfis.map((linha) => (
            <li key={linha.perfil}>
              <label className="flex cursor-pointer items-start gap-3 px-4 py-3.5 sm:px-5">
                <input
                  type="checkbox"
                  checked={perfis.includes(linha.perfil)}
                  onChange={(e) => alternar(linha.perfil, e.target.checked)}
                  className="mt-0.5 size-4 accent-azul"
                />
                <span className="min-w-0 text-sm">
                  <span className="block font-semibold">{PERFIL[linha.perfil]}</span>
                  <span className="text-xs text-suave">
                    {linha.pessoas === 0
                      ? "Ninguém com este perfil agora."
                      : linha.sem_dois_fatores === 0
                        ? `${linha.pessoas === 1 ? "A pessoa já ativou" : `Todas as ${linha.pessoas} pessoas já ativaram`}.`
                        : `${linha.sem_dois_fatores} de ${linha.pessoas} ainda não ${linha.sem_dois_fatores === 1 ? "ativou" : "ativaram"}.`}
                  </span>
                </span>
              </label>
            </li>
          ))}
        </ul>
      </fieldset>
      <Aviso>{acao.erro}</Aviso>
      {salvo && <Aviso tom="info">Salvo. Quem ainda não ativou vai ver só “Minha conta” até ativar.</Aviso>}
      <Botao type="submit" ocupado={acao.ocupado} disabled={!mudou}>
        Salvar exigência
      </Botao>
      <ul className="list-disc space-y-1 pl-5 text-xs text-suave">
        <li>
          Quem é de um perfil marcado e ainda não ativou continua conectado, mas só consegue abrir “Minha conta” até
          ativar. Ninguém perde o que estava fazendo.
        </li>
        <li>Para exigir do perfil Dono, ative antes a sua própria verificação em “Minha conta”.</li>
        <li>Perdeu o celular? Em Equipe, abra a pessoa e use “Redefinir duas etapas”.</li>
      </ul>
    </form>
  );
}

/** Bloco "Segurança" de Configurações (só o dono). */
export function ConfigSeguranca() {
  const { data, error, mutate } = useSWR<ConfiguracaoSeguranca>("/seguranca/configuracao", buscar);
  return (
    <Cartao className="pad-cartao">
      <h2 className={TITULO_SECAO}>Verificação em duas etapas</h2>
      <p className="mt-2 text-sm text-suave">
        Exige, além da senha, o código do aplicativo autenticador no celular para entrar. Recomendado para quem vê
        custos, lucro e dados de clientes.
      </p>
      {error && (
        <div className="mt-3">
          <Aviso>{mensagemDe(error)}</Aviso>
        </div>
      )}
      {!data && !error && <Carregando />}
      {data && <Formulario atual={data} aoSalvar={(nova) => mutate(nova, { revalidate: false })} />}
    </Cartao>
  );
}
