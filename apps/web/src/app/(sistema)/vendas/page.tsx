"use client";

import Link from "next/link";
import { useEffect, useState } from "react";
import useSWR from "swr";
import { Exigir, usePode } from "@/components/Sessao";
import { DocumentosDaVenda, PartesDaVenda } from "@/components/venda/Documentos";
import {
  CamposDevolucao,
  DEVOLUCAO_VAZIA,
  DevolucaoDaVenda,
  EntregaDaVenda,
  contaDevolucao,
  devolucaoParaApi,
  temDevolucao,
} from "@/components/venda/EntregaDevolucao";
import {
  Aviso,
  BOTOES_RODAPE,
  Botao,
  Campo,
  Carregando,
  Cartao,
  Etiqueta,
  Modal,
  RODAPE_MODAL,
  Resumo,
  SeletorMes,
  Titulo,
  Vazio,
  useAcao,
} from "@/components/ui";
import { api, buscar, mensagemDe } from "@/lib/api";
import {
  FORMA,
  STATUS_COBRANCA,
  cpfCnpj,
  data,
  mesAtual,
  mesLongo,
  mesVizinho,
  moeda,
  percentual,
  regraDescrita,
  telefone,
} from "@/lib/formato";
import type { Venda } from "@/lib/tipos";

function Linha({ rotulo, children }: { rotulo: string; children: React.ReactNode }) {
  return (
    <div className="flex justify-between gap-4 py-2.5">
      <dt className="text-suave">{rotulo}</dt>
      <dd className="num text-right font-medium">{children}</dd>
    </div>
  );
}

/** Número do mês (vendido, lucro…): o primeiro em destaque navy, os outros em cartão branco. */
function Numero({
  rotulo,
  destaque,
  cor = "",
  children,
}: {
  rotulo: string;
  destaque?: boolean;
  cor?: string;
  children: React.ReactNode;
}) {
  return (
    <Cartao destaque={destaque} className="px-6 py-5 sm:px-7 sm:py-6">
      <dt className={`sobre ${destaque ? "text-amarelo" : "text-suave"}`}>{rotulo}</dt>
      <dd className={`titulo-display num mt-1.5 whitespace-nowrap text-[28px] sm:text-[32px] ${cor}`}>{children}</dd>
    </Cartao>
  );
}

function DetalheVenda({
  venda,
  aoFechar,
  aoAtualizar,
}: {
  venda: Venda;
  aoFechar: () => void;
  /** a venda mudou (entrega, cancelamento, devolução): atualiza a janela e a lista */
  aoAtualizar: (v: Venda) => void;
}) {
  const pode = usePode();
  const [cancelando, setCancelando] = useState(false);
  const [motivo, setMotivo] = useState("");
  const [devolucao, setDevolucao] = useState(DEVOLUCAO_VAZIA);
  const [aviso, setAviso] = useState("");
  const { ocupado, erro, executar } = useAcao();

  function cancelar(e: React.FormEvent) {
    e.preventDefault();
    // dados da devolução: opcionais no ato (dá para informar depois, na venda cancelada)
    const dadosDevolucao = temDevolucao(devolucao) ? devolucaoParaApi(devolucao) : null;
    executar(async () => {
      if (typeof dadosDevolucao === "string") throw new Error(dadosDevolucao);
      if (dadosDevolucao && contaDevolucao(devolucao, venda.valor_pago) && !devolucao.confirmar)
        throw new Error("A conta da devolução não fecha com o que o comprador pagou: confira ou confirme a diferença.");
      const cancelada = await api<Venda>(`/vendas/${venda.id}/cancelar`, {
        corpo: { motivo, devolucao: dadosDevolucao },
      });
      setAviso(cancelada.aviso ?? "");
      setCancelando(false);
      aoAtualizar(cancelada);
    });
  }

  return (
    <Modal titulo={`Venda nº ${venda.id}`} aoFechar={aoFechar}>
      {venda.importada && (
        <div className="mb-4 space-y-2">
          <Etiqueta cor="azul">Importada do Asaas</Etiqueta>
          <p className="text-sm text-suave">
            Carnê de antes do sistema, trazido do Asaas: só a cobrança é acompanhada aqui (parcelas, régua, acordos).
            Não entra no faturamento, no lucro nem nas comissões, e não tem documentos, entrega ou cancelamento por
            aqui. Mudanças no carnê, direto no Asaas.
          </p>
        </div>
      )}
      <dl className="lista-pontilhada text-sm">
        <Linha rotulo="Veículo">
          <Link href={`/estoque/${venda.veiculo.id}`} className="text-azul hover:underline">
            {venda.veiculo.descricao}
          </Link>
        </Linha>
        <Linha rotulo="Data">{data(venda.data_venda)}</Linha>
        <Linha rotulo="Comprador">{venda.cliente.nome}</Linha>
        {venda.cliente.telefone && <Linha rotulo="WhatsApp">{telefone(venda.cliente.telefone)}</Linha>}
        {venda.cliente.cpf_cnpj && <Linha rotulo="CPF/CNPJ">{cpfCnpj(venda.cliente.cpf_cnpj)}</Linha>}
        <Linha rotulo={venda.importada ? "Importada por" : "Vendedor"}>{venda.vendedor.nome}</Linha>
        <Linha rotulo="Valor">{moeda(venda.valor)}</Linha>
        {venda.preco_anunciado && Number(venda.preco_anunciado) !== Number(venda.valor) && (
          <Linha rotulo="Anunciado por">{moeda(venda.preco_anunciado)}</Linha>
        )}
        <Linha rotulo="Forma">
          {FORMA[venda.forma]}
          {venda.banco && ` · ${venda.banco}`}
        </Linha>
        {venda.pagamentos && venda.pagamentos.length > 0 ? (
          <div className="py-2.5">
            <dt className="mb-1.5 text-suave">Pagamento</dt>
            <dd>
              <PartesDaVenda pagamentos={venda.pagamentos} />
            </dd>
          </div>
        ) : (
          <>
            {venda.entrada && <Linha rotulo="Entrada">{moeda(venda.entrada)}</Linha>}
            {venda.numero_parcelas && (
              <Linha rotulo="Parcelas">
                {venda.numero_parcelas}× {moeda(venda.valor_parcela)} · 1º venc. {data(venda.primeiro_vencimento)}
              </Linha>
            )}
          </>
        )}
        {venda.cobranca && (
          <Linha rotulo="Carnê">
            <Link href={`/estoque/${venda.veiculo.id}#parcelas`} className="text-azul hover:underline">
              {venda.cobranca.ilustrativa ? "Ilustrativo" : STATUS_COBRANCA[venda.cobranca.status]} ·{" "}
              {venda.cobranca.pagas}/{venda.cobranca.parcelas} pagas
              {venda.cobranca.em_atraso > 0 && ` · ${venda.cobranca.em_atraso} em atraso`}
            </Link>
          </Linha>
        )}
        {venda.lucro !== null && (
          <>
            <Linha rotulo="Compra + custos">
              {moeda(Number(venda.valor_compra) + Number(venda.total_custos))}
            </Linha>
            <Linha rotulo="Lucro">
              <span className={Number(venda.lucro) < 0 ? "text-vermelho" : "text-verde"}>{moeda(venda.lucro)}</span>
            </Linha>
            {Number(venda.imposto) > 0 && (
              <>
                <Linha rotulo={`Imposto estimado (${percentual(venda.imposto_aliquota ?? 0)} da margem)`}>
                  {moeda(venda.imposto)}
                </Linha>
                <Linha rotulo="Lucro líquido">
                  <span className={Number(venda.lucro_liquido) < 0 ? "text-vermelho" : "text-verde"}>
                    {moeda(venda.lucro_liquido)}
                  </span>
                </Linha>
              </>
            )}
          </>
        )}
        {venda.comissao && (
          <Linha rotulo="Comissão">
            {moeda(venda.comissao.valor)}{" "}
            <span className="font-normal text-suave">
              ({regraDescrita(venda.comissao.regra, venda.comissao.regra_valor)})
            </span>
          </Linha>
        )}
        {venda.observacoes && <Linha rotulo="Observações">{venda.observacoes}</Linha>}
        {venda.status === "cancelada" && (
          <Linha rotulo="Cancelada">{venda.motivo_cancelamento ?? "—"}</Linha>
        )}
      </dl>

      {!venda.importada && (
        <div className="divisor mt-3 pt-4">
          <EntregaDaVenda venda={venda} aoAtualizar={aoAtualizar} />
        </div>
      )}
      {venda.status === "cancelada" && (
        <div className="divisor mt-4 pt-4">
          <DevolucaoDaVenda venda={venda} aoAtualizar={aoAtualizar} />
        </div>
      )}

      {!venda.importada && (
      <div className="divisor mt-5 pt-5">
        <p className="mb-3 text-base font-semibold">Documentos</p>
        {aviso && (
          <div className="mb-3">
            <Aviso tom="info">{aviso}</Aviso>
          </div>
        )}
        <DocumentosDaVenda
          vendaId={venda.id}
          pagamentos={venda.pagamentos}
          cancelada={venda.status === "cancelada"}
          temGarantia={venda.tem_garantia}
        />
      </div>
      )}

      {venda.status === "ativa" && !venda.importada && pode("vendas.cancelar") && (
        <div className="divisor mt-5 pt-5">
          {cancelando ? (
            <form onSubmit={cancelar} className="space-y-4">
              <Campo
                rotulo="Motivo do cancelamento"
                required
                autoFocus
                maxLength={300}
                value={motivo}
                onChange={(e) => setMotivo(e.target.value)}
                dica={
                  venda.pagamentos?.some((p) => p.tipo === "troca" && p.veiculo_troca_id)
                    ? "O veículo volta para “à venda”, a comissão é cancelada e o veículo da troca sai do estoque (se ninguém mexeu nele)."
                    : "O veículo volta para “à venda” e a comissão é cancelada."
                }
              />
              <details className="group rounded-bloco bg-gelo px-4 py-1 sm:px-5">
                <Resumo>Dados da devolução (opcional)</Resumo>
                <div className="space-y-4 pb-4 pt-2">
                  <p className="text-sm text-suave">
                    Para o termo de devolução. Dá para preencher agora ou depois, na venda cancelada. Nada é estornado no
                    Asaas: o termo só registra o que a loja devolveu.
                  </p>
                  <CamposDevolucao valor={devolucao} aoMudar={setDevolucao} venda={venda} />
                </div>
              </details>
              <div className={`${RODAPE_MODAL} space-y-3`}>
                <Aviso>{erro}</Aviso>
                <div className={BOTOES_RODAPE}>
                  <Botao tom="neutro" onClick={() => setCancelando(false)}>
                    Voltar
                  </Botao>
                  <Botao tom="perigo" type="submit" ocupado={ocupado}>
                    Cancelar a venda
                  </Botao>
                </div>
              </div>
            </form>
          ) : (
            <Botao tom="perigo" pequeno onClick={() => setCancelando(true)}>
              Cancelar venda…
            </Botao>
          )}
        </div>
      )}
    </Modal>
  );
}

export default function Vendas() {
  return (
    <Exigir permissao={["vendas.ver_todas", "vendas.acompanhar"]}>
      <ListaDeVendas />
    </Exigir>
  );
}

function ListaDeVendas() {
  const pode = usePode();
  const [mes, setMes] = useState(mesAtual());
  const [canceladas, setCanceladas] = useState(false);
  const [aberta, setAberta] = useState<Venda | null>(null);
  const { data: vendas, error, mutate } = useSWR<Venda[]>(
    `/vendas?mes=${mes}${canceladas ? "&incluir_canceladas=true" : ""}`,
    buscar,
    { keepPreviousData: true },
  );

  // ?venda=ID (link dos documentos: "informar a entrega/devolução na venda") abre a venda direto
  useEffect(() => {
    const id = new URLSearchParams(window.location.search).get("venda");
    if (!id || !/^\d+$/.test(id)) return;
    api<Venda>(`/vendas/${id}`)
      .then(setAberta)
      .catch(() => null);
  }, []);

  function fechar() {
    setAberta(null);
    if (window.location.search.includes("venda=")) window.history.replaceState(null, "", "/vendas");
  }

  const ativas = vendas?.filter((v) => v.status === "ativa") ?? [];
  const total = ativas.reduce((soma, v) => soma + Number(v.valor), 0);
  const verLucro = pode("custos.ver");
  const lucro = ativas.reduce((soma, v) => soma + Number(v.lucro ?? 0), 0);
  const imposto = ativas.reduce((soma, v) => soma + Number(v.imposto ?? 0), 0);

  return (
    <>
      <Titulo
        sobre={pode("vendas.ver_todas") ? "Todas as vendas" : "Suas vendas"}
        acoes={
          <SeletorMes
            rotulo={mesLongo(mes)}
            aoAnterior={() => setMes(mesVizinho(mes, -1))}
            aoProximo={() => setMes(mesVizinho(mes, 1))}
            podeAvancar={mes < mesAtual()}
          />
        }
      >
        Vendas
      </Titulo>

      {error && <Aviso>{mensagemDe(error)}</Aviso>}
      {!vendas && !error && <Carregando />}
      {vendas && (
        <>
          <dl
            className={`grid grid-cols-1 gap-3 ${
              !verLucro ? "sm:max-w-sm" : imposto > 0 ? "min-[480px]:grid-cols-2 xl:grid-cols-4" : "min-[480px]:grid-cols-2 lg:max-w-3xl"
            }`}
          >
            <Numero rotulo={ativas.length === 1 ? "1 venda" : `${ativas.length} vendas`} destaque>
              {moeda(total)}
            </Numero>
            {verLucro && (
              <Numero rotulo="Lucro" cor={lucro < 0 ? "text-vermelho" : "text-verde"}>
                {moeda(lucro)}
              </Numero>
            )}
            {verLucro && imposto > 0 && (
              <>
                <Numero rotulo="Imposto estimado">{moeda(imposto)}</Numero>
                <Numero rotulo="Líquido" cor={lucro - imposto < 0 ? "text-vermelho" : "text-verde"}>
                  {moeda(lucro - imposto)}
                </Numero>
              </>
            )}
          </dl>
          {pode("vendas.cancelar") ? (
            <div className="mb-3 mt-4 flex justify-end">
              <label className="flex min-h-11 cursor-pointer items-center gap-2.5 rounded-full px-2 text-sm text-suave">
                <input
                  type="checkbox"
                  checked={canceladas}
                  onChange={(e) => setCanceladas(e.target.checked)}
                  className="size-5 accent-azul"
                />
                Mostrar canceladas
              </label>
            </div>
          ) : (
            <div className="h-8" />
          )}

          {vendas.length === 0 ? (
            <Vazio>
              Nenhuma venda em {mesLongo(mes)}.{" "}
              {pode("vendas.registrar") && (
                <>
                  Para dar baixa, abra o{" "}
                  <Link href="/estoque" className="text-azul underline underline-offset-4">
                    estoque
                  </Link>{" "}
                  e toque em “Vender”.
                </>
              )}
            </Vazio>
          ) : (
            <Cartao className="lista-pontilhada px-2 py-2 sm:px-4 sm:py-3 lg:px-6">
              {vendas.map((v) => (
                <div key={v.id} className="py-1">
                  <button
                    type="button"
                    onClick={() => setAberta(v)}
                    className="flex w-full items-center justify-between gap-4 rounded-bloco px-3 py-4 text-left transition-colors hover:bg-gelo sm:px-4"
                  >
                    <span className="min-w-0">
                      <span className="block truncate font-semibold">{v.veiculo.descricao}</span>
                      <span className="mt-0.5 block truncate text-sm text-suave">
                        {data(v.data_venda)} · {v.cliente.nome} · {v.vendedor.nome}
                      </span>
                    </span>
                    <span className="shrink-0 text-right">
                      <span className={`num block font-semibold ${v.status === "cancelada" ? "text-suave line-through" : ""}`}>
                        {moeda(v.valor)}
                      </span>
                      {v.status === "cancelada" ? (
                        <Etiqueta cor="vermelho">Cancelada</Etiqueta>
                      ) : (
                        <span className="text-xs text-suave">{FORMA[v.forma]}</span>
                      )}
                    </span>
                  </button>
                </div>
              ))}
            </Cartao>
          )}
        </>
      )}

      {aberta && (
        <DetalheVenda
          venda={aberta}
          aoFechar={fechar}
          aoAtualizar={(v) => {
            setAberta(v);
            mutate();
          }}
        />
      )}
    </>
  );
}
