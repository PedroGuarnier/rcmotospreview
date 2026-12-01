"use client";

import { useState } from "react";
import { useSWRConfig } from "swr";
import { useEu } from "@/components/Sessao";
import { DoisFatores } from "@/components/seguranca/DoisFatores";
import { Sessoes } from "@/components/seguranca/Sessoes";
import { TITULO_SECAO } from "@/components/gestao/visual";
import { Aviso, Botao, Campo, Cartao, Titulo, useAcao } from "@/components/ui";
import { api } from "@/lib/api";
import { PERFIL, regraDescrita } from "@/lib/formato";

export default function Conta() {
  const eu = useEu();
  const { mutate } = useSWRConfig();
  const [atual, setAtual] = useState("");
  const [nova, setNova] = useState("");
  const [repetir, setRepetir] = useState("");
  const [feito, setFeito] = useState(false);
  const { ocupado, erro, executar } = useAcao();
  const diferentes = repetir !== "" && nova !== repetir;

  function trocar(e: React.FormEvent) {
    e.preventDefault();
    if (diferentes) return;
    setFeito(false);
    executar(async () => {
      await api("/auth/trocar-senha", { corpo: { senha_atual: atual, nova_senha: nova } });
      setAtual("");
      setNova("");
      setRepetir("");
      setFeito(true);
      await mutate("/auth/sessoes");
    });
  }

  return (
    <>
      <Titulo sobre={PERFIL[eu.perfil]}>Minha conta</Titulo>
      {eu.dois_fatores_pendente && (
        <div className="mb-4 lg:mb-6">
          <Aviso>
            O dono da loja exige a verificação em duas etapas para o perfil {PERFIL[eu.perfil]}. Ative abaixo para
            voltar a usar o sistema.
          </Aviso>
        </div>
      )}
      <div className="grid gap-4 lg:grid-cols-2 lg:gap-6">
        <Cartao className="pad-cartao min-w-0">
          <h2 className={`mb-3 ${TITULO_SECAO}`}>Seus dados</h2>
          <dl className="lista-pontilhada text-sm">
            <div className="flex justify-between gap-3 py-2.5">
              <dt className="text-suave">Nome</dt>
              <dd className="min-w-0 break-words text-right font-semibold">{eu.nome}</dd>
            </div>
            <div className="flex justify-between gap-3 py-2.5">
              <dt className="text-suave">E-mail</dt>
              <dd className="min-w-0 break-words text-right font-semibold">{eu.email}</dd>
            </div>
            <div className="flex justify-between gap-3 py-2.5">
              <dt className="text-suave">Comissão</dt>
              <dd className="min-w-0 break-words text-right font-semibold">
                {eu.comissao_regra && eu.comissao_valor
                  ? regraDescrita(eu.comissao_regra, eu.comissao_valor)
                  : "Sem comissão"}
              </dd>
            </div>
          </dl>
          <p className="mt-4 text-xs text-suave">Para mudar nome, e-mail ou comissão, fale com o dono da loja.</p>
        </Cartao>

        <Cartao className="pad-cartao min-w-0">
          <h2 className={`mb-4 ${TITULO_SECAO}`}>Trocar senha</h2>
          <form onSubmit={trocar} className="space-y-4">
            <Campo
              rotulo="Senha atual"
              type="password"
              autoComplete="current-password"
              required
              value={atual}
              onChange={(e) => setAtual(e.target.value)}
            />
            <Campo
              rotulo="Nova senha"
              type="password"
              autoComplete="new-password"
              minLength={8}
              required
              value={nova}
              onChange={(e) => setNova(e.target.value)}
              dica="Mínimo de 8 caracteres."
            />
            <Campo
              rotulo="Repita a nova senha"
              type="password"
              autoComplete="new-password"
              required
              value={repetir}
              onChange={(e) => setRepetir(e.target.value)}
            />
            <Aviso>{diferentes ? "As senhas não são iguais." : erro}</Aviso>
            {feito && <Aviso tom="info">Senha trocada. Os outros aparelhos foram desconectados.</Aviso>}
            <Botao type="submit" ocupado={ocupado} disabled={diferentes}>
              Trocar senha
            </Botao>
          </form>
        </Cartao>

        <DoisFatores />
        <Sessoes />
      </div>
      <p className="dica-instalar mt-5 text-center text-xs text-suave">
        Instale no celular: no navegador, toque em <b>Adicionar à tela inicial</b> (no iPhone, pelo
        botão Compartilhar).
      </p>
    </>
  );
}
