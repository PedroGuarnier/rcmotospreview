"use client";
/*
 * "Trazer para o sistema" (08/12/2026): os carnês que estão só no Asaas (de antes do sistema ou
 * feitos direto lá) viram vendas importadas, com cliente e parcelas, e entram na cobrança.
 * Quem vê o histórico vê a prévia; só o dono traz (`asaas.importar`).
 */
import Link from "next/link";
import { useState } from "react";
import useSWR, { useSWRConfig } from "swr";
import {
  Aviso,
  BOTOES_RODAPE,
  Botao,
  Carregando,
  Cartao,
  Etiqueta,
  Modal,
  useAcao,
} from "@/components/ui";
import { TITULO_SECAO } from "@/components/gestao/visual";
import { api, buscar, mensagemDe } from "@/lib/api";
import { cpfCnpj, data, moeda, numero } from "@/lib/formato";
import type { ImportacaoItem, ImportacaoPrevia, ImportacaoResultado } from "@/lib/tipos";

const MOSTRAR = 12;

function quantas(n: number, uma: string, varias: string) {
  return `${numero(n)} ${n === 1 ? uma : varias}`;
}

function veiculoTexto(i: ImportacaoItem): string {
  const v = i.veiculo;
  if (!v.identificado) return i.descricao ? `Veículo não identificado (“${i.descricao}”)` : "Sem descrição no Asaas";
  return [v.marca, v.modelo, v.ano, v.placa && `placa ${v.placa}`].filter(Boolean).join(" ");
}

function Item({ i }: { i: ImportacaoItem }) {
  return (
    <div className="grid gap-1.5 py-3.5 sm:grid-cols-[1fr_auto] sm:gap-4">
      <div className="min-w-0">
        <p className="flex flex-wrap items-center gap-x-2 gap-y-1">
          <span className="min-w-0 max-w-full truncate font-semibold">{i.cliente_nome}</span>
          {i.acrescenta_venda_id ? (
            <Etiqueta cor="azul">Parcelas novas da venda nº {i.acrescenta_venda_id}</Etiqueta>
          ) : (
            i.cliente_sistema_id && <Etiqueta cor="cinza">Cliente já no sistema</Etiqueta>
          )}
          {i.avulsas && <Etiqueta cor="cinza">Cobranças avulsas</Etiqueta>}
        </p>
        <p className="mt-0.5 line-clamp-2 break-words text-sm">{veiculoTexto(i)}</p>
        <p className="mt-0.5 text-xs text-suave">
          {i.cpf_cnpj ? cpfCnpj(i.cpf_cnpj.replace(/\D/g, "")) : "Sem CPF/CNPJ"} · {quantas(i.parcelas, "parcela", "parcelas")}
          {i.primeiro_vencimento && (
            <>
              {" "}
              · {data(i.primeiro_vencimento)}
              {i.ultimo_vencimento !== i.primeiro_vencimento && <> a {data(i.ultimo_vencimento)}</>}
            </>
          )}
        </p>
      </div>
      <div className="num flex flex-wrap items-baseline gap-x-3 text-sm sm:block sm:text-right">
        {Number(i.vencido) > 0 && <b className="block font-semibold text-vermelho">{moeda(i.vencido)} vencido</b>}
        {Number(i.em_aberto) > Number(i.vencido) && (
          <span className="block">{moeda(Number(i.em_aberto) - Number(i.vencido))} a vencer</span>
        )}
        <span className="block text-suave">{moeda(i.recebido)} recebido</span>
      </div>
    </div>
  );
}

export function TrazerParaOSistema() {
  const { mutate: atualizarTudo } = useSWRConfig();
  const { data: previa, error, mutate } = useSWR<ImportacaoPrevia>("/asaas-historico/importacao", buscar);
  const [todos, setTodos] = useState(false);
  const [confirmando, setConfirmando] = useState(false);
  const [resultado, setResultado] = useState<ImportacaoResultado | null>(null);
  const acao = useAcao();

  if (error) return <Aviso>{mensagemDe(error)}</Aviso>;
  if (!previa) return <Carregando />;

  const feito = resultado && (
    <Aviso tom="info">
      {resultado.vendas > 0 && <>{quantas(resultado.vendas, "venda importada", "vendas importadas")}. </>}
      {resultado.acrescentadas > 0 && (
        <>{quantas(resultado.acrescentadas, "carnê ganhou parcelas novas", "carnês ganharam parcelas novas")}. </>
      )}
      {quantas(resultado.parcelas, "parcela entrou", "parcelas entraram")} na cobrança. Veja em{" "}
      <Link href="/cobranca" className="font-semibold underline">
        Cobrança
      </Link>
      .
      {resultado.erros.length > 0 && (
        <>
          {" "}
          {quantas(resultado.erros.length, "carnê não entrou", "carnês não entraram")} (os outros entraram
          normalmente): {resultado.erros.join("; ")}
        </>
      )}
    </Aviso>
  );

  if (previa.carnes === 0) {
    if (!previa.ja_importadas && !resultado) return null;
    return (
      <div className="space-y-3">
        {feito}
        <p className="text-sm text-suave">
          Tudo o que está no Asaas já está no sistema ({quantas(previa.ja_importadas, "venda importada", "vendas importadas")}
          , na{" "}
          <Link href="/cobranca" className="font-semibold text-azul hover:underline">
            Cobrança
          </Link>
          ). O que aparecer de novo no Asaas entra sozinho, uma vez por dia.
        </p>
      </div>
    );
  }

  const itens = todos ? previa.itens : previa.itens.slice(0, MOSTRAR);

  function importar() {
    acao.executar(async () => {
      const r = await api<ImportacaoResultado>("/asaas-historico/importacao", { corpo: {} });
      setResultado(r);
      setConfirmando(false);
      await mutate();
      // resumo, clientes e cobranças do histórico passam a mostrar o que está no sistema
      await atualizarTudo((chave) => typeof chave === "string" && chave.startsWith("/asaas-historico"));
    });
  }

  return (
    <Cartao className="pad-cartao space-y-4">
      <div>
        <h2 className={TITULO_SECAO}>Trazer para o sistema</h2>
        <p className="mt-2 text-sm">
          <b>{quantas(previa.carnes, "carnê", "carnês")}</b> ({quantas(previa.parcelas, "parcela", "parcelas")}) ainda{" "}
          {previa.carnes === 1 ? "está" : "estão"} só no Asaas: <b className="num">{moeda(previa.em_aberto)}</b> em
          aberto, dos quais <b className="num text-vermelho">{moeda(previa.vencido)}</b> vencidos.
        </p>
        <p className="mt-2 text-sm text-suave">
          Ao trazer, cada carnê vira uma <b>venda importada</b>, com o cliente e as parcelas, e entra na Cobrança
          (inadimplência, régua, acordos), no A receber e na ficha do cliente. As parcelas vencidas entram na régua
          como as das vendas novas. Não entra no faturamento, no lucro, nas comissões nem no estoque. Nada muda no
          Asaas.
        </p>
        <p className="mt-2 text-sm text-suave">
          O veículo sai da descrição da cobrança: {numero(previa.veiculos_identificados)} de {numero(previa.carnes)}{" "}
          identificados. O resto entra como “não informado”, e dá para corrigir depois na ficha do veículo.
        </p>
      </div>
      {feito}
      <Aviso>{acao.erro}</Aviso>
      <div className="lista-pontilhada divisor">
        {itens.map((i) => (
          <Item key={i.chave} i={i} />
        ))}
      </div>
      {previa.itens.length > MOSTRAR && (
        <button type="button" onClick={() => setTodos(!todos)} className="text-sm font-semibold text-azul hover:underline">
          {todos ? "Mostrar menos" : `Ver os ${numero(previa.itens.length)} carnês`}
        </button>
      )}
      <div className="divisor flex flex-wrap items-center justify-between gap-3 pt-4">
        {previa.pode_importar ? (
          <Botao onClick={() => setConfirmando(true)}>Trazer tudo para o sistema</Botao>
        ) : (
          <p className="text-sm text-suave">Só o dono traz para o sistema.</p>
        )}
      </div>
      {confirmando && (
        <Modal titulo="Trazer para o sistema?" aoFechar={() => !acao.ocupado && setConfirmando(false)}>
          <div className="space-y-3 text-sm">
            <p>
              Entram <b>{quantas(previa.carnes, "venda importada", "vendas importadas")}</b> com{" "}
              {quantas(previa.parcelas, "parcela", "parcelas")}. Você fica como responsável por elas, e cada uma vai
              para o Histórico de ações.
            </p>
            <p>
              A régua passa a valer para as parcelas vencidas (por enquanto só registra: o WhatsApp ainda não está
              ligado). Nada é criado, alterado ou cobrado no Asaas.
            </p>
            <p className="text-suave">
              Depois disso, o que aparecer de novo no Asaas entra sozinho, uma vez por dia.
            </p>
            <Aviso>{acao.erro}</Aviso>
          </div>
          <div className={`mt-6 ${BOTOES_RODAPE}`}>
            <Botao tom="secundario" onClick={() => setConfirmando(false)} disabled={acao.ocupado}>
              Agora não
            </Botao>
            <Botao ocupado={acao.ocupado} onClick={importar}>
              Trazer {quantas(previa.carnes, "carnê", "carnês")}
            </Botao>
          </div>
        </Modal>
      )}
    </Cartao>
  );
}
