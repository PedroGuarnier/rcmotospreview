"use client";

import Link from "next/link";
import { useState } from "react";
import useSWR from "swr";
import { Exigir } from "@/components/Sessao";
import { ConfigEncargos } from "@/components/cobranca/ConfigEncargos";
import { ConfigRegua } from "@/components/cobranca/ConfigRegua";
import { ConfigLinha } from "@/components/linha/ConfigLinha";
import { ConfigVenda } from "@/components/venda/ConfigVenda";
import { ConfigSeguranca } from "@/components/seguranca/ConfigSeguranca";
import { TITULO_SECAO } from "@/components/gestao/visual";
import { Aviso, Botao, Campo, Carregando, Cartao, Titulo, classeBotao, useAcao } from "@/components/ui";
import { api, buscar, mensagemDe } from "@/lib/api";
import { moeda, percentual, percentualParaApi } from "@/lib/formato";
import type { Configuracao } from "@/lib/tipos";

// Só para mostrar a conta na tela; não é dado da loja.
const EXEMPLO = { venda: 14500, compra: 11500 };

function Conteudo() {
  const { data, error, mutate } = useSWR<Configuracao>("/configuracoes", buscar);
  if (error) return <Aviso>{mensagemDe(error)}</Aviso>;
  if (!data) return <Carregando />;
  return (
    <>
      <Imposto atual={data.imposto_margem_aliquota} aoSalvar={(nova) => mutate(nova, { revalidate: false })} />
      {/* Textos dos documentos (contrato, recibo, termos, notificação): biblioteca própria */}
      <Cartao className="pad-cartao mt-4 max-w-3xl lg:mt-6">
        <h2 className={TITULO_SECAO}>Modelos de documentos</h2>
        <p className="mt-2 max-w-2xl text-sm text-suave">
          Contrato, recibo, termos de garantia, responsabilidade e devolução, e a notificação extrajudicial: importe o
          texto do advogado (Word), escolha o modelo em uso e volte a um anterior quando quiser.
        </p>
        <Link href="/configuracoes/modelos" className={`${classeBotao("secundario")} mt-5`}>
          Abrir modelos de documentos
        </Link>
      </Cartao>
      {/* Venda nova: crediário e garantia */}
      <div className="mt-4 max-w-3xl lg:mt-6">
        <ConfigVenda />
      </div>
      <div className="mt-4 max-w-3xl lg:mt-6">
        <ConfigEncargos />
      </div>
      <div className="mt-4 max-w-3xl lg:mt-6">
        <ConfigRegua />
      </div>
      <div className="mt-4 max-w-3xl lg:mt-6">
        <ConfigLinha />
      </div>
      {/* --- Segurança: exigir duas etapas por perfil --- */}
      <div className="mt-4 max-w-3xl lg:mt-6">
        <ConfigSeguranca />
      </div>
    </>
  );
}

function Imposto({ atual, aoSalvar }: { atual: string; aoSalvar: (nova: Configuracao) => void }) {
  const [aliquota, setAliquota] = useState(() => Number(atual).toLocaleString("pt-BR"));
  const [salvo, setSalvo] = useState(false);
  const { ocupado, erro, executar } = useAcao();

  const paraApi = percentualParaApi(aliquota);
  const invalida = aliquota.trim() !== "" && paraApi === null;
  const margem = EXEMPLO.venda - EXEMPLO.compra;

  function salvar(e: React.FormEvent) {
    e.preventDefault();
    if (paraApi === null) return;
    setSalvo(false);
    executar(async () => {
      aoSalvar(await api<Configuracao>("/configuracoes", { metodo: "PUT", corpo: { imposto_margem_aliquota: paraApi } }));
      setSalvo(true);
    });
  }

  return (
    <>
      <Titulo sobre="Só o dono altera">Configurações</Titulo>
      <Cartao className="pad-cartao max-w-3xl">
        <h2 className={TITULO_SECAO}>Imposto sobre a margem</h2>
        <p className="mt-2 max-w-2xl text-sm text-suave">
          O sistema estima o imposto de cada venda aplicando esta alíquota sobre a margem (valor da venda − valor
          de compra). Use a alíquota informada pelo contador da loja. Com 0, nenhum imposto é calculado.
        </p>
        <form onSubmit={salvar} className="mt-5 max-w-md space-y-4">
          <Campo
            rotulo="Alíquota (%)"
            inputMode="decimal"
            required
            placeholder="0"
            value={aliquota}
            onChange={(e) => {
              setSalvo(false);
              setAliquota(e.target.value.replace(/[^\d.,]/g, ""));
            }}
          />
          {invalida && <Aviso>Informe um percentual entre 0 e 100, com até duas casas.</Aviso>}
          {paraApi !== null && Number(paraApi) > 0 && (
            <p className="num rounded-bloco bg-gelo px-5 py-3.5 text-sm">
              Exemplo ilustrativo: venda de {moeda(EXEMPLO.venda)} com compra de {moeda(EXEMPLO.compra)} tem margem
              de {moeda(margem)}; a {percentual(paraApi)} o imposto estimado é{" "}
              <b>{moeda((margem * Number(paraApi)) / 100)}</b>.
            </p>
          )}
          <Aviso>{erro}</Aviso>
          {salvo && <Aviso tom="info">Alíquota salva. Vale para as vendas registradas a partir de agora.</Aviso>}
          <Botao type="submit" ocupado={ocupado} disabled={paraApi === null}>
            Salvar alíquota
          </Botao>
        </form>
        <ul className="divisor mt-6 list-disc space-y-1 pl-5 pt-5 text-xs text-suave">
          <li>É uma estimativa para o lucro líquido; o valor a pagar é o apurado pelo contador.</li>
          <li>Cada venda guarda a alíquota do dia em que foi registrada; mudar aqui não altera vendas antigas.</li>
          <li>Os custos do veículo não entram na base do imposto, e venda com margem negativa não gera imposto.</li>
          <li>A comissão dos vendedores continua calculada sobre o lucro antes do imposto.</li>
        </ul>
      </Cartao>
    </>
  );
}

export default function Pagina() {
  return (
    <Exigir permissao="configuracoes.editar">
      <Conteudo />
    </Exigir>
  );
}
