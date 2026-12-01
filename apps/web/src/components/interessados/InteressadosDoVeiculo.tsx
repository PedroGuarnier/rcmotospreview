"use client";

import Link from "next/link";
import { useState } from "react";
import useSWR from "swr";
import { FormInteressado } from "@/components/interessados/FormInteressado";
import { Aviso, Botao, Cartao, Etiqueta, Modal } from "@/components/ui";
import { buscar, mensagemDe } from "@/lib/api";
import { COR_SITUACAO_INTERESSADO, SITUACAO_INTERESSADO, STATUS_AVISO } from "@/lib/relacionamento";
import type { InteressadoDoVeiculo, VeiculoDetalhe } from "@/lib/tipos";

/** Na página do veículo: quem marcou o veículo ou procura algo assim (antes mesmo de anunciar). */
export function InteressadosDoVeiculo({ v }: { v: VeiculoDetalhe }) {
  const { data, error, mutate } = useSWR<InteressadoDoVeiculo[]>(`/veiculos/${v.id}/interessados`, buscar);
  const [novo, setNovo] = useState(false);
  const vendido = v.venda !== null;
  return (
    <Cartao className="pad-cartao">
      <div className="mb-2 flex flex-wrap items-center justify-between gap-x-4 gap-y-3">
        <h2 className="titulo-display text-[26px] sm:text-[28px]">
          Interessados{data && data.length > 0 && <span className="text-suave"> ({data.length})</span>}
        </h2>
        {!vendido && (
          <Botao tom="neutro" pequeno onClick={() => setNovo(true)}>
            + Interessado neste veículo
          </Botao>
        )}
      </div>
      <p className="mb-4 text-sm text-suave">
        {v.situacao === "a_venda"
          ? "Quem marcou este veículo ou procura algo assim."
          : "Quem vai querer saber quando ele ficar à venda."}
      </p>
      {error ? (
        <Aviso>{mensagemDe(error)}</Aviso>
      ) : !data ? null : data.length === 0 ? (
        <p className="text-sm text-suave">Nenhum interessado em aberto combina com este veículo.</p>
      ) : (
        <ul className="lista-pontilhada">
          {data.map((i) => (
            <li key={i.id}>
              <Link href={`/interessados/${i.id}`} className="flex flex-wrap items-center gap-x-3 gap-y-1.5 py-3 hover:text-azul">
                <span className="min-w-0 flex-1 basis-48">
                  <b className="block truncate font-semibold">{i.nome}</b>
                  <span className="mt-0.5 block truncate text-sm text-suave">
                    {i.motivo === "marcou" ? "Marcou este veículo" : i.resumo}
                    {i.responsavel ? ` · ${i.responsavel.nome}` : " · sem responsável"}
                  </span>
                </span>
                <span className="flex shrink-0 flex-wrap gap-1.5">
                  <Etiqueta cor={COR_SITUACAO_INTERESSADO[i.situacao]}>{SITUACAO_INTERESSADO[i.situacao]}</Etiqueta>
                  {i.aviso_status && (
                    <Etiqueta cor={i.aviso_status === "pendente" ? "verde" : "cinza"}>
                      {STATUS_AVISO[i.aviso_status]}
                    </Etiqueta>
                  )}
                </span>
              </Link>
            </li>
          ))}
        </ul>
      )}
      {novo && (
        <Modal titulo="Interessado neste veículo" aoFechar={() => setNovo(false)} largo>
          <FormInteressado
            veiculoId={v.id}
            aoCancelar={() => setNovo(false)}
            aoSalvar={() => {
              setNovo(false);
              mutate();
            }}
          />
        </Modal>
      )}
    </Cartao>
  );
}
