"use client";

import Link from "next/link";
import { useMemo, useState } from "react";
import useSWR from "swr";
import { LINHA_CLICAVEL, Numero } from "@/components/gestao/visual";
import { BotaoWhats } from "@/components/interessados/Retornos";
import { Exigir } from "@/components/Sessao";
import {
  Aviso,
  Campo,
  Carregando,
  Cartao,
  Etiqueta,
  Selecao,
  Titulo,
  Vazio,
} from "@/components/ui";
import { buscar, mensagemDe } from "@/lib/api";
import { data, moeda, telefone } from "@/lib/formato";
import { linkConversa, saudacaoDaLoja } from "@/lib/relacionamento";
import type { CarneQuitado, Quitados } from "@/lib/tipos";

function semAcento(texto: string): string {
  return texto
    .normalize("NFD")
    .replace(/[\u0300-\u036f]/g, "")
    .toLowerCase();
}

function Linha({ q }: { q: CarneQuitado }) {
  return (
    <div className="flex flex-col gap-2 py-4 sm:flex-row sm:items-center sm:gap-4">
      <Link
        href={`/estoque/${q.veiculo_id}#parcelas`}
        className={`flex min-w-0 flex-1 flex-col gap-2 sm:flex-row sm:items-center sm:justify-between sm:gap-4 ${LINHA_CLICAVEL}`}
      >
        <span className="min-w-0">
          <span className="flex flex-wrap items-center gap-2">
            <span className="truncate font-semibold">{q.cliente.nome}</span>
            {q.ilustrativa && <Etiqueta cor="amarelo">Ilustrativo</Etiqueta>}
            {q.importada && <Etiqueta cor="azul">Do Asaas</Etiqueta>}
          </span>
          <span className="mt-0.5 block truncate text-sm text-suave">
            {q.veiculo} · venda nº {q.venda_id} de {data(q.data_venda)}
            {q.cliente.telefone && <> · {telefone(q.cliente.telefone)}</>}
          </span>
        </span>
        <span className="flex items-baseline justify-between gap-3 sm:block sm:shrink-0 sm:text-right">
          <b className="num block text-lg font-semibold text-verde">
            {moeda(q.valor_pago)}
          </b>
          <span className="num block text-sm sm:whitespace-nowrap">
            Quitado em {data(q.quitado_em)} · {q.parcelas_pagas}{" "}
            {q.parcelas_pagas === 1 ? "parcela" : "parcelas"}
          </span>
        </span>
      </Link>
      {q.cliente.telefone && (
        <BotaoWhats
          leve
          href={linkConversa(
            q.cliente.telefone,
            saudacaoDaLoja(q.cliente.nome),
          )}
          rotulo={`WhatsApp de ${q.cliente.nome}`}
          className="self-start sm:self-center"
        >
          WhatsApp
        </BotaoWhats>
      )}
    </div>
  );
}

function Conteudo() {
  const anoAtual = String(new Date().getFullYear());
  const [ano, setAno] = useState(anoAtual);
  const [busca, setBusca] = useState("");
  const url =
    ano === "todos"
      ? "/cobranca/quitados?todos=true"
      : `/cobranca/quitados?ano=${ano}`;
  const { data: q, error } = useSWR<Quitados>(url, buscar, {
    keepPreviousData: true,
  });

  const opcoes = useMemo(() => {
    const anos = new Set([anoAtual, ...(q?.anos ?? []).map(String)]);
    return [
      ...[...anos]
        .sort()
        .reverse()
        .map((a) => ({
          valor: a,
          rotulo: a === anoAtual ? `${a} (este ano)` : a,
        })),
      { valor: "todos", rotulo: "Todos os anos" },
    ];
  }, [q, anoAtual]);

  const termo = semAcento(busca.trim());
  const lista = (q?.itens ?? []).filter(
    (i) =>
      !termo ||
      semAcento(`${i.cliente.nome} ${i.veiculo} ${i.venda_id}`).includes(
        termo,
      ) ||
      (i.cliente.telefone ?? "").includes(termo.replace(/\D/g, "") || "—"),
  );
  const periodo = ano === "todos" ? "em todos os anos" : `em ${ano}`;

  return (
    <>
      <Titulo sobre="Parcelado na loja">Quitados</Titulo>
      <p className="-mt-3 mb-6 max-w-2xl text-sm text-suave sm:-mt-5 lg:-mt-7 lg:mb-8">
        Quem terminou de pagar o carnê da loja: todas as parcelas pagas,
        conforme o Asaas. A data é a do pagamento da última parcela.
      </p>
      {error ? (
        <Aviso>{mensagemDe(error)}</Aviso>
      ) : !q ? (
        <Carregando />
      ) : (
        <>
          {q.ilustrativo && (
            <p className="mb-4 rounded-bloco bg-amarelo/30 px-5 py-3.5 text-sm lg:mb-6">
              Inclui carnês ilustrativos (dados de demonstração), que não
              existem no Asaas.
            </p>
          )}
          <div className="grid grid-cols-2 gap-3 sm:gap-4">
            <Numero
              destaque
              rotulo="Carnês quitados"
              valor={String(q.quantidade)}
              detalhe={periodo}
            />
            <Numero
              rotulo="Pago nesses carnês"
              valor={moeda(q.total_pago)}
              detalhe="parcelas pagas"
            />
          </div>
          <Cartao className="pad-cartao mt-4 lg:mt-6">
            <div className="grid grid-cols-2 gap-3 pb-5 sm:grid-cols-3 sm:gap-4">
              <Campo
                className="col-span-2"
                rotulo="Buscar"
                placeholder="Nome, veículo ou telefone"
                value={busca}
                onChange={(e) => setBusca(e.target.value)}
              />
              <Selecao
                rotulo="Quitados em"
                valor={ano}
                aoMudar={setAno}
                opcoes={opcoes}
                className="col-span-2 sm:col-span-1"
              />
            </div>
            {lista.length === 0 ? (
              <Vazio>
                {q.itens.length === 0
                  ? `Nenhum carnê quitado ${periodo}.`
                  : "Ninguém com essa busca."}
              </Vazio>
            ) : (
              <div className="lista-pontilhada divisor">
                {lista.map((i) => (
                  <Linha key={i.venda_id} q={i} />
                ))}
              </div>
            )}
          </Cartao>
        </>
      )}
    </>
  );
}

export default function Pagina() {
  return (
    <Exigir permissao="cobranca.ver">
      <Conteudo />
    </Exigir>
  );
}
