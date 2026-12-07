"use client";

import Link from "next/link";
import { useState } from "react";
import useSWR from "swr";
import { TIPO_VEICULO_PESSOAL } from "@/components/minha-area/comum";
import { FormVeiculoPessoal } from "@/components/minha-area/Formularios";
import { Aviso, Botao, Carregando, Etiqueta, Vazio } from "@/components/ui";
import { buscar, mensagemDe } from "@/lib/api";
import { moeda, placa } from "@/lib/formato";
import type { VeiculoPessoal } from "@/lib/tipos";

export default function VeiculosPessoais() {
  const { data: lista, error, mutate } = useSWR<VeiculoPessoal[]>("/minha-area/veiculos", buscar);
  const [novo, setNovo] = useState(false);
  const ano = new Date().getFullYear();

  return (
    <>
      <div className="mb-4 flex flex-wrap items-end justify-between gap-3 lg:mb-6">
        <p className="max-w-xl text-sm text-suave">
          Seus veículos, fora do estoque da loja. Guarde IPVA, licenciamento, seguro, revisão e o que mais gastar com cada
          um, com aviso 15 dias antes, 7 dias antes e no dia do vencimento.
        </p>
        <Botao onClick={() => setNovo(true)}>+ Cadastrar veículo</Botao>
      </div>
      {error && <Aviso>{mensagemDe(error)}</Aviso>}
      {!lista && !error && <Carregando />}
      {lista && lista.length === 0 && <Vazio>Nenhum veículo cadastrado.</Vazio>}
      {lista && lista.length > 0 && (
        <ul className="grid gap-3 sm:grid-cols-2 sm:gap-4 lg:grid-cols-3">
          {lista.map((v) => (
            <li key={v.id}>
              <Link
                href={`/minha-area/veiculos/${v.id}`}
                className={`superficie pad-cartao block h-full transition-colors hover:bg-gelo ${v.ativo ? "" : "opacity-70"}`}
              >
                <span className="flex flex-wrap items-center gap-2">
                  <Etiqueta cor="cinza">{TIPO_VEICULO_PESSOAL[v.tipo]}</Etiqueta>
                  {!v.ativo && <Etiqueta cor="cinza">Guardado</Etiqueta>}
                  {v.ativo && v.pendentes > 0 && (
                    <Etiqueta cor="amarelo">
                      {v.pendentes} {v.pendentes === 1 ? "pendente" : "pendentes"}
                    </Etiqueta>
                  )}
                </span>
                <span className="titulo-display mt-3 block text-[26px] leading-tight">{v.descricao}</span>
                <span className="mt-1 block text-sm text-suave">
                  {[v.placa ? placa(v.placa) : null, v.ano, v.cor].filter(Boolean).join(" · ") || "Sem placa"}
                </span>
                <span className="divisor mt-4 flex items-baseline justify-between gap-3 pt-3 text-sm">
                  <span className="text-suave">Gasto em {ano}</span>
                  <b className="num">{moeda(v.gasto_no_ano)}</b>
                </span>
              </Link>
            </li>
          ))}
        </ul>
      )}
      {novo && <FormVeiculoPessoal aoFechar={() => setNovo(false)} aoSalvar={() => mutate()} />}
    </>
  );
}
