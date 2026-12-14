"use client";

import Link from "next/link";
import { useMemo, useState } from "react";
import useSWR from "swr";
import { ListaAcordos, PendentesDoDono } from "@/components/cobranca/Acordos";
import { AvisosDoDia } from "@/components/cobranca/AvisosDoDia";
import { LINHA_CLICAVEL } from "@/components/gestao/visual";
import { BotaoWhats } from "@/components/interessados/Retornos";
import { Exigir, usePode } from "@/components/Sessao";
import { Aviso, Botao, Campo, Carregando, Cartao, Etiqueta, Selecao, Titulo, Vazio, useAcao } from "@/components/ui";
import { api, buscar, mensagemDe } from "@/lib/api";
import { COR_ACORDO, STATUS_ACORDO, STATUS_DISPARO_CURTO, data, moeda, telefone } from "@/lib/formato";
import { linkConversa, saudacaoDaLoja } from "@/lib/relacionamento";
import type { Conciliacao, Devedor, Inadimplencia } from "@/lib/tipos";

type Faixa = "todas" | "ate7" | "8a30" | "mais30";
type Filtro = "todos" | "promessa" | "acordo" | "pausada" | "contestada" | "ligacao" | "sem_mensagem";

const FAIXAS: { valor: Faixa; rotulo: string }[] = [
  { valor: "todas", rotulo: "Qualquer atraso" },
  { valor: "ate7", rotulo: "Até 7 dias" },
  { valor: "8a30", rotulo: "De 8 a 30 dias" },
  { valor: "mais30", rotulo: "Mais de 30 dias" },
];
const FILTROS: { valor: Filtro; rotulo: string }[] = [
  { valor: "todos", rotulo: "Todos" },
  { valor: "promessa", rotulo: "Com promessa ativa" },
  { valor: "acordo", rotulo: "Em acordo ou negociação" },
  { valor: "pausada", rotulo: "Régua pausada" },
  { valor: "contestada", rotulo: "Contestada" },
  { valor: "ligacao", rotulo: "Ligação pendente" },
  { valor: "sem_mensagem", rotulo: "Sem mensagem ainda" },
];

function naFaixa(d: Devedor, faixa: Faixa) {
  if (faixa === "ate7") return d.dias_atraso <= 7;
  if (faixa === "8a30") return d.dias_atraso >= 8 && d.dias_atraso <= 30;
  if (faixa === "mais30") return d.dias_atraso > 30;
  return true;
}

function noFiltro(d: Devedor, filtro: Filtro) {
  if (filtro === "promessa") return d.promessa_ate !== null;
  if (filtro === "acordo") return d.acordo_status !== null;
  if (filtro === "pausada") return d.regua_pausada || d.cliente.cobranca_optout;
  if (filtro === "contestada") return d.contestada;
  if (filtro === "ligacao") return d.ligacao_pendente;
  if (filtro === "sem_mensagem") return d.ultima_mensagem === null;
  return true;
}

function LinhaDevedor({ d }: { d: Devedor }) {
  return (
    <div className="flex flex-col gap-2 py-4 sm:flex-row sm:items-center sm:gap-4">
      <Link
        href={`/estoque/${d.veiculo_id}#parcelas`}
        className={`grid min-w-0 flex-1 gap-2 sm:grid-cols-[1fr_auto] sm:gap-4 ${LINHA_CLICAVEL}`}
      >
        <span className="min-w-0">
          <span className="flex flex-wrap items-center gap-2">
            <span className="truncate font-semibold">{d.cliente.nome}</span>
            {d.ilustrativa && <Etiqueta cor="amarelo">Ilustrativo</Etiqueta>}
            {d.importada && <Etiqueta cor="azul">Do Asaas</Etiqueta>}
            {d.promessa_ate && <Etiqueta cor="amarelo">Promessa até {data(d.promessa_ate)}</Etiqueta>}
            {d.acordo_status && (
              <Etiqueta cor={COR_ACORDO[d.acordo_status]}>
                Acordo nº {d.acordo_id}: {STATUS_ACORDO[d.acordo_status].toLowerCase()}
              </Etiqueta>
            )}
            {d.regua_pausada && <Etiqueta cor="cinza">Régua pausada</Etiqueta>}
            {d.cliente.cobranca_optout && <Etiqueta cor="cinza">Sem cobrança automática</Etiqueta>}
            {d.contestada && <Etiqueta cor="laranja">Contestada</Etiqueta>}
            {d.ligacao_pendente && <Etiqueta cor="laranja">Ligar</Etiqueta>}
          </span>
          <span className="mt-0.5 block truncate text-sm text-suave">
            {d.veiculo} · venda nº {d.venda_id}
            {d.cliente.telefone && <> · {telefone(d.cliente.telefone)}</>}
          </span>
          <span className="mt-0.5 block text-xs text-suave">
            {d.ultima_mensagem
              ? `Última mensagem: ${data(d.ultima_mensagem.dia)} — ${d.ultima_mensagem.etapa} · ${
                  STATUS_DISPARO_CURTO[d.ultima_mensagem.status] ?? d.ultima_mensagem.status
                }`
              : "Nenhuma mensagem da régua ainda."}
          </span>
        </span>
        <span className="flex items-baseline justify-between gap-3 sm:block sm:text-right">
          <b className="num block text-lg font-semibold text-vermelho">{moeda(d.valor_atrasado)}</b>
          <span className="num block text-sm">
            {d.dias_atraso} {d.dias_atraso === 1 ? "dia" : "dias"} ·{" "}
            {d.parcelas_atrasadas} {d.parcelas_atrasadas === 1 ? "parcela" : "parcelas"}
          </span>
        </span>
      </Link>
      {d.cliente.telefone && (
        <BotaoWhats
          leve
          href={linkConversa(d.cliente.telefone, saudacaoDaLoja(d.cliente.nome))}
          rotulo={`WhatsApp de ${d.cliente.nome}`}
          className="self-start sm:self-center"
        >
          WhatsApp
        </BotaoWhats>
      )}
    </div>
  );
}

function Conteudo() {
  const pode = usePode();
  const { data: inad, error, mutate } = useSWR<Inadimplencia>("/cobranca/inadimplencia", buscar);
  const [busca, setBusca] = useState("");
  const [faixa, setFaixa] = useState<Faixa>("todas");
  const [filtro, setFiltro] = useState<Filtro>("todos");
  const [resultado, setResultado] = useState("");
  const conciliar = useAcao();

  const lista = useMemo(() => {
    const termo = busca.trim().toLowerCase();
    return (inad?.devedores ?? []).filter(
      (d) =>
        naFaixa(d, faixa) &&
        noFiltro(d, filtro) &&
        (!termo ||
          d.cliente.nome.toLowerCase().includes(termo) ||
          d.veiculo.toLowerCase().includes(termo) ||
          (d.cliente.telefone ?? "").includes(termo.replace(/\D/g, "") || "—")),
    );
  }, [inad, busca, faixa, filtro]);
  const totalFiltrado = lista.reduce((soma, d) => soma + Number(d.valor_atrasado), 0);

  return (
    <>
      <Titulo
        sobre="Cobrança"
        acoes={
          pode("cobranca.gerir") && (
            <Botao
              tom="neutro"
              ocupado={conciliar.ocupado}
              onClick={() =>
                conciliar.executar(async () => {
                  const r = await api<Conciliacao>("/cobranca/conciliar", { metodo: "POST" });
                  setResultado(
                    r.erros.length
                      ? r.erros.join(" ")
                      : `${r.carnes} ${r.carnes === 1 ? "carnê conferido" : "carnês conferidos"} com o Asaas; ${r.corrigidas} ${r.corrigidas === 1 ? "parcela atualizada" : "parcelas atualizadas"}.`,
                  );
                  await mutate();
                })
              }
            >
              Conferir com o Asaas
            </Botao>
          )
        }
      >
        Inadimplência
      </Titulo>
      <div className="mb-4 space-y-3 empty:hidden lg:mb-6">
        <Aviso>{conciliar.erro}</Aviso>
        {resultado && <Aviso tom="info">{resultado}</Aviso>}
      </div>

      <div className="space-y-4 empty:hidden lg:space-y-6">
        <PendentesDoDono />
        <AvisosDoDia comLink={false} />
      </div>

      <Cartao className="pad-cartao mt-4 lg:mt-6">
        {/* celular: busca numa linha, os dois filtros lado a lado embaixo */}
        <div className="grid grid-cols-2 gap-3 pb-5 sm:grid-cols-3 sm:gap-4">
          <Campo
            className="col-span-2 sm:col-span-1"
            rotulo="Buscar"
            placeholder="Nome, veículo ou telefone"
            value={busca}
            onChange={(e) => setBusca(e.target.value)}
          />
          <Selecao rotulo="Atraso" valor={faixa} aoMudar={setFaixa} opcoes={FAIXAS} />
          <Selecao rotulo="Situação" valor={filtro} aoMudar={setFiltro} opcoes={FILTROS} />
        </div>
        {error ? (
          <Aviso>{mensagemDe(error)}</Aviso>
        ) : !inad ? (
          <Carregando />
        ) : (
          <>
            <p className="num divisor flex flex-wrap items-baseline justify-between gap-2 py-4 text-sm">
              <span>
                <b>{lista.length}</b> {lista.length === 1 ? "venda em atraso" : "vendas em atraso"} ·{" "}
                <b className="text-vermelho">{moeda(totalFiltrado)}</b>
              </span>
              {inad.ilustrativo && <span className="text-xs text-suave">Inclui dados ilustrativos (demonstração).</span>}
            </p>
            {lista.length === 0 ? (
              <Vazio>
                {inad.devedores.length === 0 ? "Ninguém em atraso." : "Ninguém em atraso com esses filtros."}
              </Vazio>
            ) : (
              <div className="lista-pontilhada divisor">
                {lista.map((d) => (
                  <LinhaDevedor key={d.venda_id} d={d} />
                ))}
              </div>
            )}
          </>
        )}
      </Cartao>

      <div className="mt-4 lg:mt-6">
        <ListaAcordos />
      </div>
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
