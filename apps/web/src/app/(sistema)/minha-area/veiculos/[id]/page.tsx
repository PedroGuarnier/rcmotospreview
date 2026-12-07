"use client";

import Link from "next/link";
import { useParams, useRouter } from "next/navigation";
import { useState } from "react";
import useSWR from "swr";
import { ITEM_VEICULO, LinhaLancamento, TIPO_VEICULO_PESSOAL } from "@/components/minha-area/comum";
import { useBaseMinhaArea } from "@/components/minha-area/dados";
import { FormLancamento, FormVeiculoPessoal } from "@/components/minha-area/Formularios";
import { Numero, TITULO_SECAO } from "@/components/gestao/visual";
import { Aviso, Botao, Carregando, Cartao, Etiqueta, useAcao } from "@/components/ui";
import { api, buscar, mensagemDe } from "@/lib/api";
import { hojeIso, moeda, placa } from "@/lib/formato";
import type { ItemVeiculoPessoal, LancamentoPessoal, VeiculoPessoalDetalhe } from "@/lib/tipos";

const ATALHOS: ItemVeiculoPessoal[] = ["ipva", "licenciamento", "seguro", "revisao", "combustivel", "multa", "outro"];

export default function VeiculoPessoalPagina() {
  const { id } = useParams<{ id: string }>();
  const router = useRouter();
  const { data: v, error, mutate } = useSWR<VeiculoPessoalDetalhe>(`/minha-area/veiculos/${id}`, buscar);
  const { categorias, veiculos, atualizarTudo } = useBaseMinhaArea();
  const [aberto, setAberto] = useState<LancamentoPessoal | ItemVeiculoPessoal | null>(null);
  const [editando, setEditando] = useState(false);
  const { ocupado, erro, executar } = useAcao();
  const ano = new Date().getFullYear();

  const atualizar = () => Promise.all([mutate(), atualizarTudo()]);
  function quitar(l: LancamentoPessoal) {
    executar(async () => {
      await api(`/minha-area/lancamentos/${l.id}`, { metodo: "PATCH", corpo: { data_pagamento: hojeIso() } });
      await atualizar();
    });
  }

  if (error) return <Aviso>{mensagemDe(error)}</Aviso>;
  if (!v) return <Carregando />;
  const historico = v.lancamentos.filter((l) => l.quitado || !l.vencimento);
  return (
    <>
      <Link href="/minha-area/veiculos" className="mb-3 inline-flex min-h-11 items-center text-sm font-medium text-azul lg:min-h-9">
        ‹ Seus veículos
      </Link>
      <Cartao destaque className="pad-cartao">
        <div className="flex flex-wrap items-start justify-between gap-3">
          <div className="min-w-0">
            <p className="sobre mb-2 text-amarelo">
              {TIPO_VEICULO_PESSOAL[v.tipo]}
              {!v.ativo && " · guardado"}
            </p>
            <h2 className="titulo-display break-words text-[34px] leading-none sm:text-[44px]">{v.descricao}</h2>
            <p className="mt-2 text-sm text-nevoa">
              {[v.placa ? placa(v.placa) : null, v.ano, v.cor].filter(Boolean).join(" · ") || "Sem placa"}
            </p>
            {v.observacao && <p className="mt-2 max-w-xl text-sm text-nevoa">{v.observacao}</p>}
          </div>
          <div className="flex flex-wrap gap-2">
            <Botao tom="neutro" pequeno onClick={() => setEditando(true)}>
              Editar
            </Botao>
            <Botao
              tom="neutro"
              pequeno
              disabled={ocupado}
              onClick={() =>
                executar(async () => {
                  await api(`/minha-area/veiculos/${v.id}`, { metodo: "PATCH", corpo: { ativo: !v.ativo } });
                  await atualizar();
                })
              }
            >
              {v.ativo ? "Guardar (vendi)" : "Voltar a usar"}
            </Botao>
            <Botao
              tom="perigo"
              pequeno
              disabled={ocupado}
              onClick={() => {
                if (!confirm(`Excluir "${v.descricao}"? Os lançamentos continuam, sem o veículo. Para só tirar dos avisos, use "Guardar".`))
                  return;
                executar(async () => {
                  await api(`/minha-area/veiculos/${v.id}`, { metodo: "DELETE" });
                  await atualizarTudo();
                  router.replace("/minha-area/veiculos");
                });
              }}
            >
              Excluir
            </Botao>
          </div>
        </div>
      </Cartao>
      <div className="mt-3 empty:hidden">
        <Aviso>{erro}</Aviso>
      </div>

      <div className="mt-4 grid grid-cols-2 gap-3 sm:gap-4 lg:mt-6">
        <Numero rotulo={`Gasto em ${ano}`} valor={moeda(v.gasto_no_ano)} />
        <Numero rotulo="Gasto desde o cadastro" valor={moeda(v.gasto_total)} />
      </div>

      <Cartao className="pad-cartao mt-4 lg:mt-6">
        <h2 className={TITULO_SECAO}>Lançar</h2>
        <div className="mt-3 flex flex-wrap gap-2">
          {ATALHOS.map((item) => (
            <Botao key={item} tom="neutro" pequeno disabled={!categorias || !veiculos} onClick={() => setAberto(item)}>
              + {ITEM_VEICULO[item]}
            </Botao>
          ))}
        </div>
      </Cartao>

      <div className="mt-4 grid gap-4 lg:mt-6 lg:grid-cols-3 lg:gap-6">
        <div className="min-w-0 space-y-4 lg:col-span-2 lg:space-y-6">
          <Cartao className="pad-cartao">
            <h2 className={TITULO_SECAO}>A vencer</h2>
            {v.proximos.length === 0 ? (
              <p className="mt-3 text-sm text-suave">Nada pendente. Lance o IPVA, o licenciamento e o seguro com a data para receber os avisos.</p>
            ) : (
              <ul className="lista-pontilhada mt-2">
                {v.proximos.map((l) => (
                  <LinhaLancamento key={l.id} l={l} semVeiculo ocupado={ocupado} aoAbrir={() => setAberto(l)} aoQuitar={() => quitar(l)} />
                ))}
              </ul>
            )}
          </Cartao>
          <Cartao className="pad-cartao">
            <h2 className={TITULO_SECAO}>Histórico de gastos</h2>
            {historico.length === 0 ? (
              <p className="mt-3 text-sm text-suave">Nenhum gasto pago ainda.</p>
            ) : (
              <ul className="lista-pontilhada mt-2">
                {historico.map((l) => (
                  <LinhaLancamento key={l.id} l={l} semVeiculo aoAbrir={() => setAberto(l)} />
                ))}
              </ul>
            )}
          </Cartao>
        </div>
        <Cartao className="pad-cartao h-fit">
          <h2 className={`mb-4 ${TITULO_SECAO}`}>{ano} por item</h2>
          {v.por_item_no_ano.length === 0 ? (
            <p className="text-sm text-suave">Nada em {ano}.</p>
          ) : (
            <ul className="space-y-2 text-sm">
              {v.por_item_no_ano.map((t) => (
                <li key={t.item ?? "sem"} className="flex justify-between gap-3">
                  <span>{t.item ? ITEM_VEICULO[t.item] : "Sem item"}</span>
                  <b className="num">{moeda(t.total)}</b>
                </li>
              ))}
            </ul>
          )}
          {!v.ativo && (
            <p className="mt-4">
              <Etiqueta cor="cinza">Guardado: não gera avisos</Etiqueta>
            </p>
          )}
        </Cartao>
      </div>

      {aberto && categorias && veiculos && (
        <FormLancamento
          lancamento={typeof aberto === "string" ? undefined : aberto}
          veiculoInicial={v.id}
          itemInicial={typeof aberto === "string" ? aberto : undefined}
          categorias={categorias}
          veiculos={veiculos}
          aoFechar={() => setAberto(null)}
          aoSalvar={atualizar}
        />
      )}
      {editando && <FormVeiculoPessoal veiculo={v} aoFechar={() => setEditando(false)} aoSalvar={atualizar} />}
    </>
  );
}
